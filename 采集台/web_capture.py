
# -*- coding: utf-8 -*-
"""
网页端采集台 —— 浏览器里看两路画面、点按钮拍一对、当场看元数据

定位：pair_capture_v8.py 的另一个入口，不是另写一套采集。
      同步链路、写盘、元数据、会话结构全部复用 v8（import 进来直接用），
      本文件只做三件事：把相机跑在一个后台线程里、把画面推成 MJPEG、把按钮事件转成命令。

为什么不让浏览器直接调相机：
      相机是独占资源，多标签页同时抓会互相抢帧；所有 grab 必须串行，所以只有一个采集线程，
      网页只发命令、只收结果。锁只有一把，就在 hub 里。

与命令行版的行为差异（只有这两处）：
  1. 左右确认从「控制台按键」改成「网页上看画面 + 点一次确认/对调」，确认结果写进 session.json
  2. 拍照的触发时刻是「浏览器按下按钮后那一轮 grab」，不是按键那一刻，误差 <= 一个帧周期（约 45 ms）

依赖：Flask（本机 3.11 环境已有 3.1.3）+ v8 同目录
用法：
    py -3.11 web_capture.py --auto                 浏览器开 http://127.0.0.1:8321
    py -3.11 web_capture.py --selftest             无相机自测（假帧跑通全部接口）
"""
from __future__ import annotations

import argparse
import json
import queue
import shutil
import sys
import tempfile
import threading
import time
import webbrowser
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

try:                                    # 写日志文件时按控制台编码（936）落盘，不强行改 UTF-8；
    sys.stdout.reconfigure(errors="replace")   # 只兜住打不出来的字符，免得一条报错带崩整段输出
except Exception:
    pass

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rt_paths import DATA_RUNS as _DATA_RUNS, profile_json as _profile_json  # noqa: E402

import cv2  # noqa: E402
import pair_capture_v8 as core  # noqa: E402
from flask import Flask, Response, jsonify, request  # noqa: E402
import session_purpose as _purpose  # noqa: E402  会话用途选项与校验（唯一出处）

PROFILE = core.PROFILE
SIDES_DEFAULT = list(PROFILE.sides)
PREVIEW_W = 640          # 网页预览宽度：2592 缩到 640，再大浏览器解码也吃 CPU
JPEG_QUALITY = 70
STATE_HINT = "只读预览，不落盘"
SHOT_MODES = ("both", "L", "R")     # 拍照模式取值，别处不许再写死一份


def _session_sides(d: Path) -> List[str]:
    """这次会话实际要拍的侧。优先读 session.json 的 capture.sides（单侧模式下只有一项），
    读不到再退回相机拓扑 PROFILE.sides。"""
    try:
        sj = json.loads((Path(d) / "session.json").read_text(encoding="utf-8"))
        sides = list((sj.get("capture") or {}).get("sides") or [])
    except Exception:
        sides = []
    return sides or list(PROFILE.sides)


def _summary_with_sides(d: Path, summary: Optional[dict]) -> Optional[dict]:
    """把 core.summarize 的"完整对"判定改到这次会话实际拍的侧上。

    core.summarize 拿 PROFILE.sides（恒为两侧）当基准，单侧会话的每一对都只有一帧，
    于是被报成 pairs_complete=0、pairs_incomplete=[1]，format_summary 还会打印
    「不完整的对：[1]」——数据其实是完整的。这里按 capture.sides 重算这两个字段。
    为什么不直接改 core.summarize：它在 pair_capture_v8.py（相机层），冻结不许碰。
    """
    if not summary:
        return summary
    sides = _session_sides(d)
    if len(sides) >= len(PROFILE.sides):
        return summary                      # 两侧会话：core 的算法本来就是对的
    try:
        metas = core.load_manifest(Path(d))
    except Exception:
        return summary                      # 读不了就保留原判定，不编造
    need = set(sides)
    by_pair: Dict[int, set] = {}
    for m in metas:
        by_pair.setdefault(m.pair_seq, set()).add(m.side)
    full = [p for p, ss in by_pair.items() if ss >= need]
    summary["pairs_complete"] = len(full)
    summary["pairs_incomplete"] = sorted(p for p in by_pair if p not in full)
    return summary


def _board_copy(board: Optional[dict]) -> Optional[dict]:
    """深拷贝一份 board：snapshot / session.json 拿到的都不能是同一只 dict，
    否则调用方一改，Hub 手里那份跟着变。"""
    if not board:
        return None
    return {"cols": board["cols"], "rows": board["rows"], "square_mm": board["square_mm"],
            "given": dict(board.get("given") or {})}


def fast_luma(frame, step: int = 4):
    """抽样亮度：每 4 像素取 1，mean 基本无偏。全图 meanStdDev 在 2592×1944 上要 10ms，
    每轮两路就是 20ms，直接把采集循环从 20 fps 拖到 9 fps。
    落盘时仍然用 core.luma_stats 算全图，写进 manifest 的值不受这里影响。"""
    sub = frame[::step, ::step]
    g = cv2.cvtColor(sub, cv2.COLOR_BGR2GRAY) if sub.ndim == 3 else sub
    m, s = cv2.meanStdDev(g)
    return float(m[0][0]), float(s[0][0])


# ============================================================ 采集线程

class Hub:
    """唯一持有相机的地方。采集线程连续 grab，网页只读快照。"""

    def __init__(self, caps, sides, idxs, infos, out_root: Path, note: str = "",
                 problems: Optional[List[str]] = None):
        self.caps = caps
        self.sides = list(sides)
        self.idxs = list(idxs)
        self.infos = infos
        self.out_root = Path(out_root)
        self.note = note
        # 体检没过的原因。保留相机是为了让用户先看到画面、看清波动长什么样，
        # 再由人决定要不要采；能不能采由 override 控制，不在这里直接放行。
        self.problems = list(problems or [])
        self.override = {"accepted": False, "at": None}
        self.luma_hist: Dict[str, "deque[float]"] = {s: deque(maxlen=150) for s in self.sides}

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._cmd: "queue.Queue[dict]" = queue.Queue()

        self.frames: Dict[str, Any] = {}
        self.jpeg: Dict[str, bytes] = {}
        self.luma_now: Dict[str, float] = {}
        self.delta_ms: Optional[float] = None
        self.fps: Optional[float] = None
        self.last_error: Optional[str] = None
        self.cycle_ms: Optional[float] = None

        self.wall0 = time.time_ns()
        self.mono0 = time.perf_counter_ns()
        self._last_t = None
        self.frames_token = 0
        self._pthread: Optional[threading.Thread] = None

        # 会话状态
        self.session_dir: Optional[Path] = None
        self.sid: Optional[str] = None
        self.seq = 0
        self.fails = 0
        self.writer: Optional[core.ManifestWriter] = None
        self.session_payload: Optional[dict] = None
        self.recent: List[dict] = []
        self.identity = {"confirmed": True, "method": "web-visual", "swapped": False, "at": None}
        # 拍摄模式：both = 两台同时拍；L / R = 只拍那一侧（单目快速采集用）
        self.shot_mode = "both"
        # 拍照页手填的棋盘格参数：None = 没填全，session.json 里就写 null，不许瞎猜
        self.board: Optional[dict] = None
        # 这组照片用于什么实验：拍照页选完才开拍，{key,label,note}；没有就是 None
        self.purpose: Optional[dict] = None

    # -------------------------------------------------- 线程
    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="capture", daemon=True)
        self._pthread = threading.Thread(target=self._preview, name="preview", daemon=True)
        self._thread.start()
        self._pthread.start()

    def stop(self) -> None:
        self._stop.set()
        for t in (self._thread, self._pthread):
            if t is not None:
                t.join(timeout=3.0)
        self.close_session(silent=True)

    def _loop(self) -> None:
        """只管 grab → retrieve → 记账。编码不在这里做。
        任何异常都不能让线程退出：线程一死，网页每次点拍照都只能白等超时。
        """
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception as e:
                with self._lock:
                    self.last_error = "采集循环异常：%s" % e
                self._drain("采集循环异常：%s" % e)
                time.sleep(0.2)

    def _tick(self) -> None:
        t0 = time.perf_counter()
        frames, t_trig, grabbed, t_ret, errs = core.trigger_once(self.caps, self.sides)
        if errs or len(frames) != len(self.caps):
            with self._lock:
                self.last_error = "; ".join(errs) or "取帧不全"
            self._drain("取帧失败：%s" % self.last_error)
            time.sleep(0.03)
            return
        # 每帧只统计一次亮度：预览要、判断波动性质也要，别在 snapshot 里重复算全图
        lum = {}
        for s, f in frames.items():
            m, _ = fast_luma(f)
            lum[s] = round(m, 1)
        with self._lock:
            self.frames = frames
            self.frames_token += 1
            self.luma_now = lum
            for s, v in lum.items():
                self.luma_hist[s].append(v)
            self.delta_ms = core.sync_delta_ms(grabbed)
            self.last_error = None
            now = time.perf_counter()
            if self._last_t is not None:
                dt = now - self._last_t
                if dt > 0:
                    inst = 1.0 / dt
                    self.fps = inst if self.fps is None else 0.8 * self.fps + 0.2 * inst
            self._last_t = now
            self.cycle_ms = (time.perf_counter() - t0) * 1000.0

        # 命令在这一轮抓完之后处理：存下来的就是"按下按钮那一刻"的画面
        while True:
            try:
                cmd = self._cmd.get_nowait()
            except queue.Empty:
                return
            if cmd.get("op") == "capture":
                try:
                    cmd["result"] = self._save_pair(frames, t_trig, grabbed, t_ret)
                except Exception as e:
                    cmd["result"] = {"ok": False, "error": "保存失败：%s" % e}
                cmd["event"].set()

    def _drain(self, error: str) -> None:
        """把排队的命令全部回一个失败结果，别让调用方干等到超时。"""
        while True:
            try:
                cmd = self._cmd.get_nowait()
            except queue.Empty:
                return
            cmd["result"] = {"ok": False, "error": error}
            cmd["event"].set()

    def _preview(self) -> None:
        """独立线程做缩放与 JPEG 编码。2592→800 的 resize 很重，放在采集线程里
        会把循环从 20 fps 拖到 9 fps，而预览根本不需要那么快。"""
        last = -1
        while not self._stop.is_set():
            with self._lock:
                token, frames = self.frames_token, self.frames
            if token != last and frames:
                try:
                    jpeg = self._encode(frames)
                    with self._lock:
                        self.jpeg = jpeg
                    last = token
                except Exception:
                    pass
            time.sleep(0.06)

    def _encode(self, frames) -> Dict[str, bytes]:
        out = {}
        for s, f in frames.items():
            h, w = f.shape[:2]
            scale = PREVIEW_W / float(w) if w > PREVIEW_W else 1.0
            # 预览用 INTER_LINEAR：缩小 4 倍时 INTER_AREA 更细腻但慢 3~5 倍，
            # 而这里只是让人眼判断有没有过曝、板子有没有挪
            small = cv2.resize(f, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_LINEAR)
            # 角标只是给人眼看，raw 里的原图零处理
            cv2.rectangle(small, (0, 0), (86, 34), (0, 0, 0), -1)
            cv2.putText(small, s, (10, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2, cv2.LINE_AA)
            ok, buf = cv2.imencode(".jpg", small, [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY])
            if ok:
                out[s] = buf.tobytes()
        return out

    # -------------------------------------------------- 会话
    def start_session(self, purpose=None, calib=None) -> dict:
        pur = _purpose.normalize(purpose)
        ch = None
        if isinstance(calib, dict):
            ch = {"left_intr": str(calib.get("left_intr") or "").strip(),
                  "right_intr": str(calib.get("right_intr") or "").strip(),
                  "extr_from": str(calib.get("extr_from") or "").strip()}
        with self._lock:
            if self.session_dir is not None:
                return {"ok": False, "error": "已有进行中的会话：%s" % self.sid}
        if not self.frames:
            return {"ok": False, "error": "还没有画面，等相机出帧后再开"}
        if self.problems and not self.override.get("accepted"):
            # 不静默放行：把决定权交给用户，但必须显式接受，并写进 session.json 留痕
            return {"ok": False, "need_override": True,
                    "error": "启动体检未通过，先点「接受风险并继续」再开始会话",
                    "problems": list(self.problems)}
        d = core.make_session_dir(self.out_root, self.sides, self.idxs)
        payload = {
            "session_id": d.name,
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "ended_at": None,
            "host": {
                "platform": sys.platform,
                "python": sys.version.split()[0],
                "opencv": cv2.__version__,
                "numpy": np.__version__,
                "script": "web_capture",
                "schema": core.SCHEMA_VERSION,
            },
            "device_profile": {k: (list(v) if isinstance(v, tuple) else v)
                               for k, v in core.asdict(PROFILE).items()},
            "capture": {
                "requested": {"width": PROFILE.width, "height": PROFILE.height,
                              "fourcc": PROFILE.fourcc, "backend": PROFILE.backend},
                "sides": self.shot_sides(), "index_map": dict(zip(self.sides, self.idxs)),
                "mode": "web",
                # topology 是相机拓扑（恒为两侧）；sides 是这次真正拍的那几侧，单侧模式下两者不同
                "topology": list(self.sides),
                "shot_mode": self.shot_mode,
            },
            "clock": {"wall_ns_at_start": self.wall0, "mono_ns_at_start": self.mono0,
                      "wall_ns_at_end": None, "mono_ns_at_end": None, "drift_ns": None},
            "identity_confirm": dict(self.identity),
            "cameras": self.infos,
            "probe_problems": list(self.problems),
            "probe_override": dict(self.override),
            "board": _board_copy(self.board),
            "failed_triggers": 0,
            "purpose": pur,
            "calib_choice": ch,
            "note": self.note,
        }
        core.write_session(d, payload)
        writer = core.ManifestWriter(d)
        with self._lock:
            self.session_dir = d
            self.sid = d.name
            self.seq = 0
            self.fails = 0
            self.writer = writer
            self.session_payload = payload
            self.purpose = pur
            self.recent = []
        return {"ok": True, "session_id": d.name, "dir": str(d), "purpose": pur, "calib": ch}

    def capture(self, timeout: float = 3.0) -> dict:
        if self.session_dir is None:
            return {"ok": False, "error": "先开始会话"}
        ev = threading.Event()
        item = {"op": "capture", "event": ev}
        self._cmd.put(item)
        if not ev.wait(timeout):
            return {"ok": False, "error": "相机没有响应（%.0f 秒）" % timeout}
        return item.get("result", {"ok": False, "error": "未知"})

    def _info_of(self, slot: int) -> dict:
        """体检没过时 infos 是空的，但元数据不能因此缺字段：
        FourCC 与曝光直接向设备要，要不到就 None —— 不编一个默认值。"""
        if slot < len(self.infos):
            return self.infos[slot]
        side = self.sides[slot] if slot < len(self.sides) else "?"
        idx = self.idxs[slot] if slot < len(self.idxs) else -1
        cap = self.caps[slot] if slot < len(self.caps) else None
        code = ""
        if cap is not None:
            try:
                code = core.fcc_name(cap)
            except Exception:
                code = ""
        if not code or code == "未知":
            code = PROFILE.fourcc
        return {
            "side": side, "index": idx, "fourcc_readback": code,
            "exposure_raw": core.read_param(cap, "CAP_PROP_EXPOSURE") if cap is not None else None,
            "gain_raw": core.read_param(cap, "CAP_PROP_GAIN") if cap is not None else None,
            "wb_raw": core.read_param(cap, "CAP_PROP_WB_TEMPERATURE") if cap is not None else None,
        }

    def _save_pair(self, frames, t_trig, grabbed, t_ret) -> dict:
        with self._lock:
            if self.writer is None or self.session_dir is None:
                return {"ok": False, "error": "会话已结束"}
            self.seq += 1
            seq = self.seq
            d = self.session_dir
            sid = self.sid
            writer = self.writer
            sides = self.shot_sides()          # 只写这次要拍的侧
            topo = list(self.sides)            # 相机拓扑恒为两侧：相机编号要按它取，不能按 sides
            idxs = list(self.idxs)

        delta = core.sync_delta_ms(grabbed)
        t_wall = self.wall0 + (t_trig - self.mono0)
        rows = []
        for s in sides:
            # 单侧拍摄没有"另一侧"：只在两侧都拍时才推对面文件路径
            other = (sides[1] if sides[0] == s else sides[0]) if len(sides) > 1 else None
            # 单侧模式下 sides 只有一项，用它的下标会永远拿到 0 号相机；
            # 编号必须从拓扑里查，否则"只拍右相机"会把左相机的编号写进 manifest
            slot = topo.index(s)
            rel = "%s/%s/P%04d_%s%s" % (core.RAW_DIR, PROFILE.folder_of(s), seq, s, PROFILE.png_ext)
            dst = d / rel
            try:
                core.save_png_atomic(dst, frames[s])
            except Exception as e:
                with self._lock:
                    self.fails += 1
                return {"ok": False, "error": "写盘失败：%s" % e}
            t_write = time.perf_counter_ns()
            mean_l, std_l = core.luma_stats(frames[s])
            info = self._info_of(slot)
            meta = core.FrameMeta(
                schema_version=core.SCHEMA_VERSION, session_id=sid, pair_seq=seq, side=s,
                file=rel,
                # 单侧拍摄时没有对家：FrameMeta.peer_file 本来就是 Optional，写 None 而不是编一个不存在的文件名
                peer_file=("%s/%s/P%04d_%s%s" % (core.RAW_DIR, PROFILE.folder_of(other), seq,
                                                 other, PROFILE.png_ext)) if len(sides) > 1 else None,
                t_wall_ns=t_wall,
                t_trigger_mono_ns=t_trig - self.mono0,
                t_grab_done_mono_ns=grabbed[s] - self.mono0,
                t_retrieve_done_mono_ns=t_ret[s] - self.mono0,
                t_write_done_mono_ns=t_write - self.mono0,
                t_pair_ready_mono_ns=time.perf_counter_ns() - self.mono0,
                sync_delta_ms=round(delta, 3),
                camera_index=idxs[slot],
                width=int(frames[s].shape[1]), height=int(frames[s].shape[0]),
                fourcc=info.get("fourcc_readback") or PROFILE.fourcc,
                exposure_raw=info["exposure_raw"], gain_raw=info["gain_raw"], wb_raw=info["wb_raw"],
                pixel_size_um=PROFILE.pixel_size_um, focal_mm=PROFILE.focal_mm,
                wd_mm=PROFILE.wd_mm, baseline_mm=PROFILE.baseline_mm,
                gsd_um_per_px=PROFILE.gsd(),
                file_size=dst.stat().st_size, sha256=core.sha256_of(dst),
                mean_luma=round(mean_l, 2), std_luma=round(std_l, 2),
                dropped=False, note=self.note)
            writer.append(meta)
            rows.append({"side": s, "file": rel, "size": meta.file_size,
                         "luma": meta.mean_luma, "std": meta.std_luma,
                         "sha256": meta.sha256[:12]})
        warn = []
        if delta > PROFILE.sync_budget_ms:
            warn.append("同步差 %.2f ms 超判废线 %.1f ms" % (delta, PROFILE.sync_budget_ms))
        rec = {"seq": seq, "sync_delta_ms": round(delta, 3), "frames": rows,
               "at": datetime.now().strftime("%H:%M:%S"), "warn": warn}
        with self._lock:
            self.recent.insert(0, rec)
            self.recent = self.recent[:20]
        return {"ok": True, **rec}

    def end_session(self) -> dict:
        return self.close_session(silent=False)

    def close_session(self, silent: bool = False) -> dict:
        with self._lock:
            d, sid, writer, payload = self.session_dir, self.sid, self.writer, self.session_payload
            self.session_dir, self.sid, self.writer, self.session_payload = None, None, None, None
            self.purpose = None
        if writer is None or d is None:
            return {"ok": False, "error": "没有进行中的会话"} if not silent else {"ok": True}
        writer.close()
        mono1, wall1 = time.perf_counter_ns(), time.time_ns()
        payload["ended_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        payload["failed_triggers"] = self.fails
        payload["clock"].update({"wall_ns_at_end": wall1, "mono_ns_at_end": mono1,
                                 "drift_ns": (wall1 - self.wall0) - (mono1 - self.mono0)})
        core.write_session(d, payload)
        summary = None
        if writer.count:
            core.export_csv(d)
            try:
                summary = _summary_with_sides(d, core.summarize(d))
            except Exception:
                summary = None
        if silent:
            return {"ok": True}
        # writer.count 是帧数，报给用户的对数必须按"这次实际拍了几侧"除回去；
        # 单侧会话除数必须是 1，用 len(PROFILE.sides)=2 会把 1 张报成 0 对
        pairs = ((summary or {}).get("pairs_total") if summary
                 else writer.count // max(1, len(_session_sides(d))))
        return {"ok": True, "session_id": sid, "dir": str(d), "pairs": pairs,
                "summary": summary}

    # -------------------------------------------------- 只读快照
    def accept_risk(self) -> dict:
        """体检不过时由人显式放行。记录时间与原因，写进 session.json，事后可追。"""
        if self.session_dir is not None:
            return {"ok": False, "error": "会话进行中不能改这个"}
        if not self.problems:
            return {"ok": True, "override": dict(self.override)}
        with self._lock:
            self.override = {
                "accepted": True,
                "at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "reasons": list(self.problems),
            }
            return {"ok": True, "override": dict(self.override)}

    def swap_sides(self) -> dict:
        if self.session_dir is not None:
            return {"ok": False, "error": "会话进行中不能改左右，先结束会话"}
        with self._lock:
            self.sides = list(reversed(self.sides))
            self.identity = {"confirmed": True, "method": "web-visual",
                             "swapped": not self.identity.get("swapped", False),
                             "at": datetime.now().astimezone().isoformat(timespec="seconds")}
            return {"ok": True, "sides": list(self.sides),
                    "index_map": dict(zip(self.sides, self.idxs))}

    def set_shot_mode(self, mode: str) -> dict:
        """切换拍照模式。会话进行中拒绝：一次会话里 manifest 的侧别必须一致，
        否则同一份数据里混着"一对两张"和"一张"，后续标定没法按对读取。"""
        if mode not in SHOT_MODES:
            return {"ok": False, "error": "拍摄模式只能是 %s，收到：%r" % ("/".join(SHOT_MODES), mode)}
        if self.session_dir is not None:
            return {"ok": False, "error": "会话进行中不能改拍摄模式，先结束会话"}
        with self._lock:
            self.shot_mode = mode
            return {"ok": True, "shot_mode": mode, "sides": self.shot_sides()}

    def set_board(self, cols, rows, square_mm) -> dict:
        """记下拍照页手填的棋盘格参数，开始会话时写进 session.json。
        三个都填全才算数：缺一个就整体作废，免得写进一个半截的 board。"""
        if self.session_dir is not None:
            return {"ok": False, "error": "会话进行中不能改棋盘格参数，先结束会话"}
        try:
            c, r_, sq = int(cols), int(rows), float(square_mm)
        except (TypeError, ValueError):
            return {"ok": False, "error": "棋盘格参数要三个数：列内角点、行内角点、方格边长"}
        if c < 2 or r_ < 2:
            return {"ok": False, "error": "内角点数至少是 2（内角点是黑白格交叉的点，不是方格个数）"}
        if sq <= 0:
            return {"ok": False, "error": "方格边长要大于 0 mm"}
        with self._lock:
            self.board = {"cols": c, "rows": r_, "square_mm": sq,
                          "given": {"how": "拍照页手填",
                                    "at": datetime.now().astimezone().isoformat(timespec="seconds")}}
            return {"ok": True, "board": _board_copy(self.board)}

    def shot_sides(self) -> List[str]:
        """这一次实际拍到的是哪几侧（both → 两侧，L/R → 单侧）。"""
        return list(self.sides) if self.shot_mode == "both" else [self.shot_mode]

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "ok": True,
                "sides": list(self.sides),
                "index_map": dict(zip(self.sides, self.idxs)),
                "fps": round(self.fps, 1) if self.fps else None,
                "sync_delta_ms": round(self.delta_ms, 3) if self.delta_ms is not None else None,
                "cycle_ms": round(self.cycle_ms, 1) if self.cycle_ms else None,
                "luma": dict(self.luma_now),
                "luma_hist": {s: list(v)[-90:] for s, v in self.luma_hist.items()},
                "error": self.last_error,
                "problems": list(self.problems),
                "override": dict(self.override),
                "degraded": bool(self.problems),
                "session": ({"id": self.sid, "seq": self.seq, "dir": str(self.session_dir),
                             "purpose": self.purpose} if self.sid else None),
                "recent": list(self.recent),
                "sync_budget_ms": PROFILE.sync_budget_ms,
                "probe": self.infos,
                "identity": dict(self.identity),
                "shot_mode": self.shot_mode,
                "board": _board_copy(self.board),
            }


# ============================================================ Web

PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>双目采集台</title>
<style>
:root{--bg:#f3f5f2;--card:#fff;--line:#e2e6e0;--ink:#14181c;--dim:#667085;--accent:#4a7300;--warn:#9a5b00;--bad:#b3261e;}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
     font-family:-apple-system,"Segoe UI","Microsoft YaHei",system-ui,sans-serif;font-size:14px;}
header{background:rgba(255,255,255,.94);backdrop-filter:blur(8px);border-bottom:1px solid var(--line);padding:10px 20px;
       display:flex;align-items:center;gap:10px;position:sticky;top:0;z-index:9;}
h1{font-size:17px;margin:0;font-weight:700;letter-spacing:-.01em}
.tag{display:inline-flex;align-items:center;height:26px;font-size:12px;color:var(--dim);border:1px solid var(--line);border-radius:999px;padding:0 10px;background:#f7f9f6}
.tag:empty{display:none}
.dot{width:7px;height:7px;border-radius:50%;background:#b0b8ae;display:inline-block;margin-right:6px}
.dot.live{background:#1f7a4d}.dot.rec{background:#d92d20;animation:pulse 1.2s infinite}
@keyframes pulse{50%{opacity:.35}}
.hlink{display:inline-flex;align-items:center;height:30px;padding:0 10px;border-radius:8px;font-size:13px;font-weight:600;color:var(--accent);text-decoration:none}
.hlink:hover{background:#eef4e4}
.hspace{flex:1}
main{padding:16px 20px 40px;max-width:1280px;margin:0 auto}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;box-shadow:0 1px 2px rgba(16,24,20,.05),0 1px 3px rgba(16,24,20,.04)}
.view{position:relative;overflow:hidden}
.view img{display:block;width:100%;aspect-ratio:4/3;object-fit:contain;background:#0b0d10}
.view .cap{position:absolute;left:10px;bottom:8px;font-size:12px;color:#e9edf2;
           background:rgba(0,0,0,.55);border-radius:6px;padding:2px 8px}
.bar{padding:10px 14px;display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:12px}
button{font:inherit;height:36px;padding:0 14px;border:1px solid #cfd5cd;background:#fff;color:var(--ink);
       border-radius:8px;font-weight:500;cursor:pointer;white-space:nowrap;transition:.12s}
button:hover{border-color:#667085;background:#eef1ed}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:700}
button.primary:hover{background:#3f6300;border-color:#3f6300}
button.danger{color:var(--bad);border-color:#e8b4af;background:#fff}
button:disabled{opacity:.45;cursor:not-allowed}
.kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin-top:12px}
.kpi{padding:12px 14px}
.kpi .k{font-size:12px;color:var(--dim)}
.kpi .v{font-size:20px;font-weight:700;margin-top:4px;font-variant-numeric:tabular-nums;letter-spacing:-.01em}
.kpi .v small{font-size:12px;font-weight:400;color:var(--dim);margin-left:3px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:8px 12px;border-bottom:1px solid var(--line);white-space:nowrap}
th{color:var(--dim);font-weight:600;font-size:12px;background:#f7f9f6}
tr:last-child td{border-bottom:0}
td.num{font-variant-numeric:tabular-nums}
h2{font-size:14px;color:var(--ink);font-weight:700;margin:22px 0 8px}
.msg{font-size:13px;padding:8px 12px;border-radius:8px;display:none;margin-top:12px}
.msg.show{display:block}
.msg.err{background:#fdf2f1;color:var(--bad);border:1px solid #f0c2bd}
.msg.ok{background:#f0f7f3;color:#1f6b47;border:1px solid #c5e2d4}
.mono{font-family:ui-monospace,Consolas,monospace;font-size:12px}
.swap{font-size:12px;color:var(--dim)}
.k2{font-size:12px;color:var(--dim);font-weight:600}
.fld{font-size:12px;color:var(--dim);display:flex;align-items:center;gap:6px}
.fld input{width:88px;height:36px;font:inherit;font-size:13px;color:var(--ink);
           border:1px solid #cfd5cd;border-radius:8px;padding:0 10px;background:#fff}
.fld input:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px rgba(74,115,0,.12)}
button.mode.on{background:var(--accent);border-color:var(--accent);color:#fff}
button.mode.on:hover{background:#3f6300;border-color:#3f6300}
.warnbox{display:none;margin-top:12px;padding:12px 16px;border-radius:10px;
         background:#fdf8ee;border:1px solid #f0d9a8;color:#7a4800;flex-wrap:wrap;gap:12px;align-items:center}
.warnbox.show{display:flex}
.warnbox .wt{font-weight:600;font-size:13px}
.warnbox ul{margin:0;padding-left:18px;font-size:13px;flex:1 1 100%;line-height:1.6}
.sparkwrap{margin-top:12px;padding:10px 14px 6px}
.sparkwrap .k{font-size:12px;color:var(--dim);margin-bottom:4px}
.pmask{position:fixed;inset:0;background:rgba(15,20,16,.42);display:flex;align-items:center;justify-content:center;z-index:20;padding:16px}
.pmask[hidden]{display:none}
.pdialog{background:#fff;border:1px solid var(--line);border-radius:12px;box-shadow:0 12px 40px rgba(0,0,0,.18);max-width:520px;width:100%;padding:18px 20px}
.pdialog h3{margin:0 0 6px;font-size:16px}
.pdialog p{margin:0 0 10px;line-height:1.6}
.pfld{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--dim);margin:0 0 10px}
.pfld input{flex:1;height:36px;border:1px solid #cfd5cd;border-radius:8px;padding:0 10px;font:inherit;font-size:13px;color:var(--ink)}
.pcal{display:flex;flex-direction:column;gap:8px;margin:0 0 10px}
.pcal label{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--dim)}
.pcal select{flex:1;height:32px;border:1px solid #cfd5cd;border-radius:8px;padding:0 8px;font:inherit;font-size:13px;color:var(--ink)}
.picks{display:flex;flex-direction:column;gap:8px}
.pick{display:flex;flex-direction:column;align-items:flex-start;height:auto;padding:9px 12px;text-align:left;white-space:normal;line-height:1.4}
.pick b{font-size:13px}
.pick span{font-size:12px;color:var(--dim);font-weight:400;margin-top:2px}
.pick:hover{border-color:var(--accent);background:#f2f7e9}
.pick.on{border-color:var(--accent);background:#f2f7e9;box-shadow:0 0 0 2px rgba(120,170,40,.18)}
.pfoot{display:flex;align-items:center;gap:10px;margin-top:12px}
@media(max-width:820px){.grid{grid-template-columns:1fr}.kpis{grid-template-columns:repeat(2,1fr)}}
</style>
</head>
<body>
<header>
  <h1>双目采集台</h1>
  <span class="tag"><span id="dot" class="dot"></span><span id="stat">连接中</span></span>
  <span class="tag mono" id="sid">无会话</span>
  <span class="tag" id="map"></span>
  <span class="hspace"></span>
  <a class="hlink" href="/process">数据处理 →</a>
  <a class="hlink" href="/trajectory">轨迹追踪 →</a>
  <a class="hlink" href="http://127.0.0.1:8770/bridge" target="_blank" rel="noopener">挠度对比 ↗</a>
</header>
<main>
  <div class="grid">
    <div class="card view"><img id="imgL" alt="L" data-side="L"><div class="cap" id="capL">L</div></div>
    <div class="card view"><img id="imgR" alt="R" data-side="R"><div class="cap" id="capR">R</div></div>
  </div>

  <div class="warnbox" id="warnbox">
    <div class="wt">启动体检未通过</div>
    <ul id="warnlist"></ul>
    <button id="btnRisk" class="primary">接受风险并继续</button>
    <span class="swap">接受后可以采集，理由与时间会写进 session.json</span>
  </div>

  <div class="card bar">
    <button class="primary" id="btnStart">开始会话</button>
    <button id="btnShot" disabled>拍照（空格）</button>
    <button class="danger" id="btnEnd" disabled>结束会话</button>
    <span style="flex:1"></span>
    <button id="btnRescan" title="相机插晚了、或被别的软件占过之后，点这个重新找一次">重新识别相机</button>
    <button id="btnSwap">左右对调</button>
    <span class="swap" id="idn"></span>
  </div>

  <div class="card bar">
    <span class="k2">拍摄模式</span>
    <button class="mode" id="btnModeBoth">双目采集（左右同时拍）</button>
    <button class="mode" id="btnModeL">只拍左相机</button>
    <button class="mode" id="btnModeR">只拍右相机</button>
    <span class="swap" id="modeHint"></span>
  </div>

  <div class="card bar">
    <span class="k2">棋盘格参数</span>
    <label class="fld">列方向内角点数 <input type="number" id="bdCols" min="2" step="1" placeholder="11"></label>
    <label class="fld">行方向内角点数 <input type="number" id="bdRows" min="2" step="1" placeholder="8"></label>
    <label class="fld">方格边长 mm <input type="number" id="bdSquare" min="0.1" step="0.1" placeholder="8"></label>
    <button id="btnBoard">记下这组参数</button>
    <span class="swap" id="boardHint"></span>
    <div class="swap" style="flex:1 1 100%;line-height:1.8">
      「内角点」＝棋盘上黑白格交叉的那些点，不是方格个数：一块 9×12 格的板子，内角点是 11×8。<br>
      「方格边长」＝相邻两个内角点之间一格的实际毫米数，用尺子量格子边长即可。
    </div>
  </div>

  <div class="kpis">
    <div class="card kpi"><div class="k">已拍对数</div><div class="v" id="kSeq">0</div></div>
    <div class="card kpi"><div class="k">预览帧率</div><div class="v" id="kFps">–<small>fps</small></div></div>
    <div class="card kpi"><div class="k">同步差</div><div class="v" id="kSync">–<small>ms</small></div></div>
    <div class="card kpi"><div class="k">亮度 L / R</div><div class="v" id="kLuma" style="font-size:16px">–</div></div>
    <div class="card kpi"><div class="k">单轮耗时</div><div class="v" id="kCycle">–<small>ms</small></div></div>
  </div>

  <div class="card sparkwrap">
    <div class="k">亮度时序（最近 90 帧）　<span style="color:#4a7300;font-weight:700">L</span>　<span style="color:#1f7a4d;font-weight:700">R</span>
      　<span id="sparkinfo" style="color:var(--dim)"></span></div>
    <svg viewBox="0 0 1200 90" preserveAspectRatio="none" style="width:100%;height:90px;display:block">
      <polyline id="lineL" fill="none" stroke="#4a7300" stroke-width="1.8" points=""></polyline>
      <polyline id="lineR" fill="none" stroke="#1f7a4d" stroke-width="1.8" points=""></polyline>
    </svg>
  </div>

  <div class="msg" id="msg"></div>

  <h2>最近拍下的对</h2>
  <div class="card" style="overflow:auto">
    <table>
      <thead><tr><th>序号</th><th>时间</th><th>同步差 ms</th><th>L 亮度</th><th>R 亮度</th><th>文件</th></tr></thead>
      <tbody id="tbody"><tr><td colspan="6" style="color:var(--dim)">还没有拍照</td></tr></tbody>
    </table>
  </div>

  <h2>启动体检</h2>
  <div class="card" style="overflow:auto">
    <table>
      <thead><tr><th>侧</th><th>编号</th><th>分辨率</th><th>编码</th><th>帧率</th><th>亮度</th><th>波动</th><th>曝光回读</th></tr></thead>
      <tbody id="probe"><tr><td colspan="8" style="color:var(--dim)">–</td></tr></tbody>
    </table>
  </div>
</main>

<div class="pmask" id="purposeMask" hidden>
  <div class="pdialog" role="dialog" aria-modal="true" aria-labelledby="purposeTitle">
    <h3 id="purposeTitle">这组照片用于什么实验？</h3>
    <p class="swap">选好后，这组照片在数据处理、轨迹追踪、挠度对比的会话列表里都会带上这个标签，方便以后找。</p>
    <label class="pfld">备注（可空）<input id="purposeNote" maxlength="60" placeholder="例如：3 mm 靶子 / 4×4 5 mm"></label>
    <div class="picks" id="purposePicks"></div>
    <div class="pcal" id="purposeCalWrap" hidden>
      <label id="purposeInLRow">左相机内参 <select id="purposeInL"></select></label>
      <label id="purposeInRRow">右相机内参 <select id="purposeInR"></select></label>
      <label id="purposeExtrRow">外参（基线与转角） <select id="purposeExtr"></select></label>
    </div>
    <p class="swap" id="purposeCalHint" hidden></p>
    <div class="pfoot"><span class="swap" id="purposeHint">先选一个用途</span><span class="hspace"></span><button id="purposeCancel">取消</button><button class="primary" id="purposeGo" disabled>开始拍摄</button></div>
  </div>
</div>
<script>
const $ = id => document.getElementById(id);
let busy = false;

function msg(text, kind){
  const el = $('msg');
  if(!text){ el.className='msg'; el.textContent=''; return; }
  el.className = 'msg show ' + (kind||'ok');
  el.textContent = text;
}

function fmt(v, digits){
  return (v===null||v===undefined) ? '–' : Number(v).toFixed(digits);
}

async function api(path, opt){
  const r = await fetch(path, opt||{});
  return await r.json();
}

function esc(t){ return String(t).replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c])).replace(/\n/g,'<br>'); }

function drawSpark(hist){
  const L = (hist && hist.L) || [], R = (hist && hist.R) || [];
  const all = L.concat(R);
  if(all.length < 2){
    $('lineL').setAttribute('points',''); $('lineR').setAttribute('points','');
    $('sparkinfo').textContent = all.length ? '样本不足' : '';
    return;
  }
  const lo = Math.min.apply(null, all), hi = Math.max.apply(null, all);
  const pad = (hi - lo) * 0.18 || 1;
  const y0 = lo - pad, y1 = hi + pad, W = 1200, H = 90;
  const pts = arr => arr.map((v,i) => {
    const x = arr.length === 1 ? 0 : (i / (arr.length - 1)) * W;
    const y = H - ((v - y0) / (y1 - y0)) * H;
    return x.toFixed(1) + ',' + y.toFixed(1);
  }).join(' ');
  $('lineL').setAttribute('points', pts(L));
  $('lineR').setAttribute('points', pts(R));
  const rel = (Math.max.apply(null,L.length?L:[0]) - Math.min.apply(null,L.length?L:[0])) /
              (Math.max(1, L.reduce((a,b)=>a+b,0)/Math.max(1,L.length))) * 100;
  $('sparkinfo').textContent = '峰峰值 ' + rel.toFixed(2) + '%　按曲线形状判断：锯齿往复=频闪，随机跳=自动曝光，单向爬=还在收敛';
}

function render(s){
  const live = s.fps !== null;
  const needRisk = !!s.degraded && !(s.override && s.override.accepted);
  $('dot').className = 'dot ' + (s.session ? 'rec' : (live ? 'live' : ''));
  $('stat').textContent = s.session ? '采集中' : (live ? '预览中' : '无画面');
  $('sid').textContent = s.session ? (s.session.id + (s.session.purpose ? ' · ' + s.session.purpose.label : '')) : '无会话';
  $('map').textContent = s.sides.map((x,i)=> x + '=编号' + s.index_map[x]).join('  ');
  $('kSeq').textContent = s.session ? s.session.seq : 0;
  $('kFps').innerHTML = (s.fps===null?'–':s.fps) + '<small>fps</small>';
  $('kSync').innerHTML = fmt(s.sync_delta_ms,2) + '<small>ms</small>';
  $('kCycle').innerHTML = (s.cycle_ms===null?'–':s.cycle_ms) + '<small>ms</small>';
  const ls = s.sides.map(x => s.luma[x]===undefined ? '–' : s.luma[x]);
  $('kLuma').textContent = ls.join(' / ');
  $('btnShot').disabled = !s.session || busy;
  $('btnEnd').disabled = !s.session || busy;
  $('btnStart').disabled = !!s.session || busy || needRisk;
  $('btnSwap').disabled = !!s.session || busy;
  // 会话进行中不许改拍摄模式和棋盘格参数：和上面 $('btnSwap') 同一条规矩
  // （一次会话的侧别与参数必须一致，见 Hub.set_shot_mode / set_board）
  [['btnModeBoth','both'],['btnModeL','L'],['btnModeR','R']].forEach(function(p){
    const b = $(p[0]);
    b.disabled = !!s.session || busy;
    b.className = 'mode' + (s.shot_mode === p[1] ? ' on' : '');
  });
  ['bdCols','bdRows','bdSquare','btnBoard'].forEach(function(k){ $(k).disabled = !!s.session || busy; });
  $('modeHint').textContent = (s.shot_mode === 'both' ? '按一次快门，左右各存一张'
    : '按一次快门只存 ' + (s.shot_mode === 'L' ? '左' : '右') + '相机那一张（单目采集）')
    + (s.session ? '｜会话中不能改' : '');
  const bd = s.board;
  $('boardHint').textContent = bd
    ? ('已记下：' + bd.cols + '×' + bd.rows + ' 个内角点，每格 ' + bd.square_mm + ' mm'
       + '　（开始会话时随照片一起存下，数据处理页会自动带出来，不用再填）')
    : '还没记：三个都填全再点「记下这组参数」';
  $('warnbox').className = 'warnbox' + (needRisk ? ' show' : '');
  if(needRisk){
    $('warnlist').innerHTML = (s.problems || []).map(p => '<li>' + esc(p) + '</li>').join('');
  }
  drawSpark(s.luma_hist || {});
  $('idn').textContent = s.identity && s.identity.at ? ('左右已确认 ' + s.identity.at.slice(11,19) + (s.identity.swapped?'（对调过）':'')) : '';
  if(s.error){ msg('采集错误：' + s.error, 'err'); }

  // 没画面时把"重新识别相机"做成主按钮：程序只在启动那一刻扫相机，
  // 相机插晚了就只能重扫（否则一直停在"无画面"）。
  var noCam = !s.ok;
  $('btnRescan').className = noCam ? 'primary' : '';
  $('btnRescan').textContent = noCam ? '重新识别相机（现在没有相机）' : '重新识别相机';

  const tb = $('tbody');
  if(!s.recent || !s.recent.length){
    tb.innerHTML = '<tr><td colspan="6" style="color:var(--dim)">还没有拍照</td></tr>';
  } else {
    tb.innerHTML = s.recent.map(r => {
      const L = r.frames.find(f=>f.side==='L') || {};
      const R = r.frames.find(f=>f.side==='R') || {};
      const cls = r.warn && r.warn.length ? 'style="color:var(--bad)"' : '';
      return `<tr><td class="num">${r.seq}</td><td class="mono">${r.at}</td>
        <td class="num" ${cls}>${r.sync_delta_ms.toFixed(2)}</td>
        <td class="num">${L.luma===undefined?'–':L.luma}</td>
        <td class="num">${R.luma===undefined?'–':R.luma}</td>
        <td class="mono" style="color:var(--dim)">${(L.file||'').split('/').pop()}</td></tr>`;
    }).join('');
  }

  const pb = $('probe');
  if(s.probe && s.probe.length){
    pb.innerHTML = s.probe.map(p => `<tr>
      <td>${p.side}</td><td class="num">${p.index}</td>
      <td class="num">${p.width}×${p.height}</td><td>${p.fourcc_readback}</td>
      <td class="num">${p.fps_measured===null?'–':p.fps_measured}</td>
      <td class="num">${p.brightness}</td>
      <td class="num">${p.brightness_ripple_pct===null?'–':p.brightness_ripple_pct+'%'}</td>
      <td class="num">${p.exposure_raw===null?'读不到':p.exposure_raw}</td></tr>`).join('');
  }
}

// 棋盘格输入框：Hub 里只存"已记下"的 board，用户还在敲的草稿只留在输入框里。
// 这里只在输入框没人动过时才用已记下的值刷新它，免得 600 ms 一次的轮询把正在输入的东西擦掉。
const BOARD_FIELDS = [['cols','bdCols'],['rows','bdRows'],['square','bdSquare']];
let boardDirty = {cols:false, rows:false, square:false};

function fillBoardInputs(bd){
  const v = bd ? {cols:String(bd.cols), rows:String(bd.rows), square:String(bd.square_mm)}
               : {cols:'', rows:'', square:''};
  BOARD_FIELDS.forEach(function(p){
    if(!boardDirty[p[0]]) $(p[1]).value = v[p[0]];
  });
}

async function tick(){
  try{ const st = await api('/api/state'); render(st); fillBoardInputs(st.board); }
  catch(e){ $('stat').textContent='断连'; $('dot').className='dot'; }
}

async function act(path, body){
  if(busy) return;
  busy = true; msg('');
  try{
    const r = await api(path, {method:'POST', headers:{'Content-Type':'application/json'},
                               body: JSON.stringify(body||{})});
    if(!r.ok){ msg(r.error || '操作失败', 'err'); }
    else if(r.session_id){ msg('已开始：' + r.session_id + (r.purpose ? '　用途：' + r.purpose.label : '') + (r.calib ? '　内参：' + (r.calib.left_intr || '跟随') + ' / ' + (r.calib.right_intr || '跟随') + '　外参：' + (r.calib.extr_from || '按时间自动') : ''), 'ok'); }
    else if(r.seq){ msg(`第 ${r.seq} 对已保存，同步差 ${r.sync_delta_ms.toFixed(2)} ms`
                        + (r.warn && r.warn.length ? '｜' + r.warn.join('；') : ''), 'ok'); }
    else if(r.pairs !== undefined){ msg(`会话结束，共 ${r.pairs} 对`, 'ok'); }
    else if(r.sides){ msg('左右已对调：' + r.sides.join(' / '), 'ok'); }
    else if(r.override){ msg('已接受风险' + (r.override.reasons ? '（' + r.override.reasons.length + ' 条）' : ''), 'ok'); }
    else if(r.shot_mode){ msg('拍摄模式：' + (r.shot_mode === 'both' ? '双目同时拍' : '只拍 ' + r.shot_mode), 'ok'); }
    else if(r.board){
      boardDirty = {cols:false, rows:false, square:false};
      msg('棋盘格参数已记下：' + r.board.cols + '×' + r.board.rows + ' 内角点 @ ' + r.board.square_mm + ' mm', 'ok');
    }
  } catch(e){
    // fetch 本身失败（服务断了、被防火墙掐了）以前会一声不吭地什么都不显示，补上
    msg('请求失败：' + e.message, 'err');
  } finally {
    busy = false;
    tick();
  }
}

let chooses = [];
async function loadChoices(){
  try{ const d = await api('/api/purpose_choices'); chooses = (d && d.choices) || []; }catch(e){ chooses = []; }
}
let calChoices = null;
async function loadCalChoices(){
  try{
    const a = await api('/api/traj/calibrations');
    const b = await api('/api/stereo/assignments');
    calChoices = {cal: (a && a.calibrations) || [], src: (b && b.sources) || []};
  }catch(e){ calChoices = {cal: [], src: []}; }
  const all = calChoices.cal || [];
  const ls = all.filter(c => c.L), rs = all.filter(c => c.R);
  $('purposeInL').innerHTML = ls.map(c => '<option value="' + esc(c.name) + '">' + esc(c.name) + '</option>').join('');
  $('purposeInR').innerHTML = rs.map(c => '<option value="' + esc(c.name) + '">' + esc(c.name) + '</option>').join('');
  if(ls.some(c => c.name === '20261216Tzuo')) $('purposeInL').value = '20261216Tzuo';
  if(rs.some(c => c.name === '20261216Tyou')) $('purposeInR').value = '20261216Tyou';
  const src = calChoices.src || [];
  $('purposeExtr').innerHTML = '<option value="">自动：按时间分配（到下一个双目会话为止）</option>' + src.map(s => '<option value="' + esc(s.session) + '">' + esc(s.session) + '（基线 ' + Number(s.baseline_mm).toFixed(2) + ' mm，转角 ' + Number(s.rel_rotation_deg).toFixed(2) + '°）</option>').join('');
}
let pickedChoice = null;
function applyChoiceCalib(c){
  const isMono = c.label === '单目标定', isStereo = c.label === '双目标定';
  $('purposeCalWrap').hidden = isMono;
  $('purposeInLRow').hidden = false; $('purposeInRRow').hidden = false;
  $('purposeExtrRow').hidden = isStereo;
  const hint = $('purposeCalHint'); hint.hidden = false;
  if(isMono) hint.textContent = '单目标定：这次拍照会用照片直接解出这台相机的内参，不需要再选内参，也不涉及基线与转角。';
  else if(isStereo) hint.textContent = '双目标定：这次拍照会解出两台相机的基线与转角（外参）；这里只选左右相机的内参来源（默认 20261216Tzuo / 20261216Tyou）。';
  else hint.textContent = '用已有的内外参来算：内参默认 左 20261216Tzuo / 右 20261216Tyou；外参默认按时间分配（用到下一个双目会话为止），也可以直接指定用哪个双目会话的基线与转角。';
}
async function openPurpose(){
  await loadCalChoices();
  pickedChoice = null;
  const box = $('purposePicks');
  box.innerHTML = chooses.map((c, i) => '<button type="button" class="pick" data-i="' + i + '"><b>' + esc(c.label) + '</b><span>' + esc(c.desc) + '</span></button>').join('')
    || '<span class="swap">读取用途选项失败，请刷新页面重试</span>';
  $('purposeNote').value = '';
  $('purposeCalWrap').hidden = true; $('purposeCalHint').hidden = true;
  $('purposeGo').disabled = true; $('purposeHint').textContent = '先选一个用途';
  $('purposeMask').hidden = false;
  const first = box.querySelector('.pick'); if(first) first.focus();
}
function closePurpose(){ $('purposeMask').hidden = true; }
$('btnStart').onclick = () => { if(!busy) openPurpose(); };
$('purposeCancel').onclick = closePurpose;
$('purposeMask').onclick = e => { if(e.target === $('purposeMask')) closePurpose(); };
$('purposePicks').onclick = e => {
  const b = e.target.closest ? e.target.closest('.pick') : null;
  if(!b) return;
  const c = chooses[Number(b.dataset.i)]; if(!c) return;
  pickedChoice = c;
  [...$('purposePicks').querySelectorAll('.pick')].forEach(x => x.classList.toggle('on', x === b));
  applyChoiceCalib(c);
  $('purposeGo').disabled = false;
  $('purposeHint').textContent = '点「开始拍摄」开始';
};
$('purposeGo').onclick = () => {
  const c = pickedChoice; if(!c) return;
  let calib = null;
  if(c.label !== '单目标定'){
    calib = {left_intr: $('purposeInL').value || '', right_intr: $('purposeInR').value || '',
             extr_from: c.label === '双目标定' ? '' : ($('purposeExtr').value || '')};
  }
  closePurpose();
  act('/api/session/start', {purpose: {key: c.key, label: c.label, note: ($('purposeNote').value || '').trim()}, calib: calib});
};
document.addEventListener('keydown', e => { if(e.key === 'Escape' && !$('purposeMask').hidden) closePurpose(); });
loadChoices();
$('btnShot').onclick  = () => act('/api/capture');
$('btnEnd').onclick   = () => act('/api/session/end');
$('btnSwap').onclick  = () => act('/api/swap');
$('btnModeBoth').onclick = () => act('/api/shot_mode', {mode:'both'});
$('btnModeL').onclick    = () => act('/api/shot_mode', {mode:'L'});
$('btnModeR').onclick    = () => act('/api/shot_mode', {mode:'R'});
$('btnBoard').onclick = () => act('/api/board', {cols: $('bdCols').value,
                                                 rows: $('bdRows').value,
                                                 square_mm: $('bdSquare').value});
BOARD_FIELDS.forEach(function(p){
  $(p[1]).oninput = function(){ boardDirty[p[0]] = true; };
});
$('btnRisk').onclick  = () => act('/api/override');
$('btnRescan').onclick = async function(){
  this.disabled = true; const old = this.textContent; this.textContent = '扫描中…';
  try{
    const r = await fetch('/api/rescan', {method:'POST'});
    const d = await r.json();
    if(d.ok){ location.reload(); return; }
    alert(d.error || '没找到相机');
  }catch(e){ alert('请求失败：' + e.message); }
  finally{ this.disabled = false; this.textContent = old; }
};

document.addEventListener('keydown', e => {
  if(e.code === 'Space' && !$('btnShot').disabled){ e.preventDefault(); act('/api/capture'); }
});

// MJPEG 长连接一旦断了浏览器不会自己重连，onerror 里补一次重新赋 src
function bindStream(img, side){
  let n = 0;
  const go = () => { img.src = '/stream/' + side + '?t=' + Date.now(); };
  img.onerror = () => { n++; setTimeout(go, Math.min(1000 * n, 5000)); };
  go();
}
bindStream($('imgL'), 'L');
bindStream($('imgR'), 'R');

setInterval(tick, 600);
tick();
</script>
</body>
</html>
"""


def apply_profile_override(path: Path) -> List[str]:
    """用同目录的 profile.json 覆盖设备档案。

    存在的理由：Profile 是 frozen dataclass，同学的相机分辨率/型号不同，
    不能改代码也不能 setattr。这里整体换一个 Profile 实例，并同步本模块的 PROFILE
    引用（pair_capture_v8 内部的函数读的是模块全局，换过之后自然生效）。
    """
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        print("profile.json 读不了（已忽略，用内置参数）：%s" % e)
        return []
    from dataclasses import fields as dc_fields
    known = {f.name for f in dc_fields(core.Profile)}
    clean = {}
    for k, v in data.items():
        if k not in known or v is None:
            continue
        clean[k] = tuple(v) if isinstance(v, list) else v
    if not clean:
        return []
    merged = {k: v for k, v in core.asdict(core.PROFILE).items()}
    merged.update(clean)
    core.PROFILE = core.Profile(**merged)
    globals()["PROFILE"] = core.PROFILE
    return sorted(clean)


def create_app(hub: Optional[Hub], probe_note: str = "", out_root=None) -> Flask:
    app = Flask(__name__)
    app.config["JSON_AS_ASCII"] = False
    if out_root is None:
        out_root = HERE.parent / "数据" / "runs"

    # 数据处理页（拍照之外的第二个页面）。实现全在 process_api.py 里，
    # 这里只负责挂上去；出问题删掉这两行就回到原样。
    try:
        from process_api import bp as _process_bp
        app.register_blueprint(_process_bp)
    except Exception as _e:                      # 处理页坏了也不能拖累拍照页
        print("[警告] 数据处理页没挂上：%s" % _e)

    # 轨迹追踪页（/trajectory）：实现全在 traj_api.py 里，同样坏了不拖累拍照页。
    try:
        from traj_api import bp as _traj_bp
        app.register_blueprint(_traj_bp)
    except Exception as _e:
        print("[警告] 轨迹追踪页没挂上：%s" % _e)

    # 轨迹追踪页内的千分表真值对照（独立蓝图，与平板追踪 truth.json 分开）。
    try:
        from traj_gauge_api import bp as _gauge_bp
        app.register_blueprint(_gauge_bp)
    except Exception as _e:
        print("[警告] 千分表真值对照接口没挂上：%s" % _e)

    # 轨迹追踪页的上次结果查询（独立蓝图：traj_api.py 已贴 20 KB 上限）。
    try:
        from traj_last_api import bp as _last_bp
        app.register_blueprint(_last_bp)
    except Exception as _e:
        print("[警告] 轨迹上次结果接口没挂上：%s" % _e)

    # 轨迹追踪页的「删除这份双目标定」（独立蓝图：删会话标定 / 删产物里的合成双目结果）。
    try:
        from traj_calib_del import bp as _cdel_bp
        app.register_blueprint(_cdel_bp)
    except Exception as _e:
        print("[警告] 删除标定接口没挂上：%s" % _e)

    # ---- 相机"重新识别"（2026-12-01）------------------------------------------
    # 这个程序只在**启动那一刻**扫一次相机。相机插晚了、或者被 QQ/相机应用占用过之后才恢复，
    # 页面就永远停在"无画面"，只能关掉重开 —— 用户已经踩过两次。这里给个按钮直接重扫。
    # 实现要点：hub 是 create_app 的局部变量，下面所有路由都读它（闭包），
    # 所以用 nonlocal 换掉它，各路由立刻看到新 hub，不用重启进程。
    @app.post("/api/rescan")
    def rescan():
        nonlocal hub
        if hub is not None:
            return jsonify({"ok": False,
                            "error": "相机已经在用了（%s）。要换相机编号请关掉程序重新启动。"
                                     % "、".join("%s=编号%d" % (s, i)
                                                for s, i in zip(hub.sides, hub.idx_map.values()))})
        try:
            found = core.scan_cameras()
        except Exception as e:
            return jsonify({"ok": False, "error": "扫描相机出错：%s" % e})
        if len(found) < 2:
            return jsonify({"ok": False,
                            "error": "现在只看到 %d 台 %dx%d 的相机（需要 2 台）。先查：数据线插紧、"
                                     "相机通电、QQ/微信/相机应用有没有占着相机。"
                                     % (len(found), PROFILE.width, PROFILE.height)})
        sides = list(PROFILE.sides)
        idxs = found[:2]
        caps = []
        try:
            for i in idxs:
                caps.append(core.open_and_configure(i))
            infos = core.probe_only(caps, sides, idxs)
        except Exception as e:
            for c in caps:
                try:
                    c.release()
                except Exception:
                    pass
            return jsonify({"ok": False, "error": "看到相机但打不开/体检没过：%s" % e})
        hub = Hub(caps, sides, idxs, infos, out_root, "", [])
        hub.start()
        print("[重新识别] 相机已就绪：%s" % "  ".join("%s=编号%d" % (s, i) for s, i in zip(sides, idxs)))
        return jsonify({"ok": True, "map": {"L": idxs[0], "R": idxs[1]}})

    @app.get("/")
    def index():
        return Response(PAGE, mimetype="text/html; charset=utf-8")

    @app.get("/api/state")
    def state():
        if hub is None:
            # 没有相机时页面仍然要能渲染：shot_mode / board 的键必须在，
            # 否则 render() 里读 s.shot_mode 得到 undefined，按钮状态和提示就全乱了
            return jsonify({"ok": False, "error": probe_note, "sides": [], "index_map": {},
                            "fps": None, "sync_delta_ms": None, "cycle_ms": None, "luma": {},
                            "session": None, "recent": [], "probe": [], "identity": {},
                            "shot_mode": "both", "board": None})
        return jsonify(hub.snapshot())

    @app.get("/stream/<side>")
    def stream(side):
        if hub is None:
            # 没有相机时给一张占位图（200），不给 503：
            # 503 会让浏览器每次刷新都往控制台刷一串红字，而"没有相机"已由页面红条说明。
            import numpy as _np
            _ok, _buf = cv2.imencode(".png", _np.full((8, 8, 3), 40, _np.uint8))
            return Response(_buf.tobytes(), mimetype="image/png",
                            headers={"Cache-Control": "no-store"})

        def gen():
            n = 0
            while True:
                with hub._lock:
                    buf = hub.jpeg.get(side)
                if buf:
                    n += 1
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                           + str(len(buf)).encode() + b"\r\n\r\n" + buf + b"\r\n")
                time.sleep(0.035)

        return Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")

    @app.post("/api/session/start")
    def s_start():
        if hub is None:
            return jsonify({"ok": False, "error": probe_note})
        body = request.get_json(silent=True) or {}
        return jsonify(hub.start_session(body.get("purpose"), body.get("calib")))

    @app.get("/api/purpose_choices")
    def purpose_choices():
        return jsonify({"ok": True, "choices": [
            {"key": k, "label": lab, "desc": desc} for k, lab, desc in _purpose.CHOICES]})

    @app.post("/api/capture")
    def s_capture():
        if hub is None:
            return jsonify({"ok": False, "error": probe_note})
        return jsonify(hub.capture())

    @app.post("/api/session/end")
    def s_end():
        if hub is None:
            return jsonify({"ok": False, "error": probe_note})
        return jsonify(hub.end_session())

    @app.post("/api/swap")
    def s_swap():
        if hub is None:
            return jsonify({"ok": False, "error": probe_note})
        return jsonify(hub.swap_sides())

    @app.post("/api/shot_mode")
    def s_shot_mode():
        if hub is None:
            return jsonify({"ok": False, "error": probe_note})
        body = request.get_json(silent=True) or {}
        return jsonify(hub.set_shot_mode((body.get("mode") or "").strip()))

    @app.post("/api/board")
    def s_board():
        if hub is None:
            return jsonify({"ok": False, "error": probe_note})
        body = request.get_json(silent=True) or {}
        return jsonify(hub.set_board(body.get("cols"), body.get("rows"), body.get("square_mm")))

    @app.post("/api/override")
    def s_override():
        if hub is None:
            return jsonify({"ok": False, "error": probe_note})
        return jsonify(hub.accept_risk())

    return app


# ============================================================ 自测

class FakeCap:
    """假相机：只为在没插线时把整条链路（含 HTTP）跑通。"""

    def __init__(self, idx: int, w: int = 640, h: int = 480):
        self.idx, self.w, self.h = idx, w, h
        self.n = 0
        self.rng = np.random.default_rng(idx)

    def isOpened(self):
        return True

    def grab(self):
        self.n += 1
        time.sleep(0.004)
        return True

    def retrieve(self):
        img = np.full((self.h, self.w, 3), 90 + self.idx * 20, np.uint8)
        yy, xx = np.mgrid[0:self.h, 0:self.w]
        img[:, :, 1] = ((xx * 255 // self.w) // 3 + 60).astype(np.uint8)
        img[:, :, 0] = ((yy * 255 // self.h) // 4 + 40).astype(np.uint8)
        noise = self.rng.integers(-6, 7, (self.h, self.w, 3), dtype=np.int16)
        return True, np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    def get(self, prop):
        return 0

    def set(self, prop, val):
        return True

    def release(self):
        return None


def offline_selftest() -> int:
    import urllib.request

    caps = [FakeCap(0), FakeCap(1)]
    sides = list(PROFILE.sides)
    idxs = [0, 1]
    infos = [{"side": s, "index": i, "width": 640, "height": 480, "fourcc_readback": "MJPG",
              "fps_measured": 23.0, "brightness": 90.0 + i * 20, "brightness_ripple_pct": 0.2,
              "exposure_raw": None, "gain_raw": None, "wb_raw": None}
             for s, i in zip(sides, idxs)]
    tmp = Path(tempfile.mkdtemp(prefix="web_capture_selftest_"))
    hub = Hub(caps, sides, idxs, infos, tmp, note="selftest")
    hub.start()
    app = create_app(hub)
    port = 8399
    th = threading.Thread(target=lambda: app.run(host="127.0.0.1", port=port,
                                                 threaded=True, use_reloader=False),
                          daemon=True)
    th.start()
    time.sleep(1.2)
    base = "http://127.0.0.1:%d" % port

    def get_json(path, method="GET", body=None):
        data = b"{}" if method == "POST" else None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(base + path, method=method, data=data,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8"))

    problems = []
    st = get_json("/api/state")
    if not st.get("fps"):
        problems.append("状态里没有帧率：预览线程没跑起来")
    for k in ("shot_mode", "board"):
        if k not in st:
            problems.append("状态快照里没有 %s 这个键" % k)
    s1 = get_json("/api/session/start", "POST")
    if not s1.get("ok"):
        problems.append("开始会话失败：%s" % s1)
    r1 = get_json("/api/capture", "POST")
    if not r1.get("ok"):
        problems.append("拍照失败：%s" % r1)
    r2 = get_json("/api/capture", "POST")
    if not r2.get("ok") or r2.get("seq") != 2:
        problems.append("第二对序号不是 2：%s" % r2)
    end = get_json("/api/session/end", "POST")
    if not end.get("ok") or end.get("pairs") != 2:
        problems.append("结束会话异常：%s" % end)

    if s1.get("dir"):
        d = Path(s1["dir"])
        lines = (d / "manifest.jsonl").read_text(encoding="utf-8").strip().splitlines()
        if len(lines) != 4:
            problems.append("manifest 行数应为 4（2 对 × 2 侧），实得 %d" % len(lines))
        if not (d / "manifest.csv").exists():
            problems.append("没导出 manifest.csv")
        if not (d / "session.json").exists():
            problems.append("没写 session.json")
        pngs = list(d.glob("raw/*/P*.png"))
        if len(pngs) != 4:
            problems.append("PNG 数量应为 4，实得 %d" % len(pngs))
        bad = core.verify_files(d)
        if bad:
            problems.append("文件校验不通过：%s" % bad[:3])
        sj = json.loads((d / "session.json").read_text(encoding="utf-8"))
        if not sj.get("ended_at"):
            problems.append("session.json 缺 ended_at")
        cap = sj.get("capture") or {}
        if cap.get("shot_mode") != "both" or cap.get("sides") != list(sides):
            problems.append("双目会话的 shot_mode/sides 不对：%s / %s"
                            % (cap.get("shot_mode"), cap.get("sides")))
        if cap.get("topology") != list(sides):
            problems.append("session.json 里的 capture.topology 不对：%s" % cap.get("topology"))
        if sj.get("board") is not None:
            problems.append("没填棋盘格参数时 session.json 的 board 应为 null：%s" % sj.get("board"))

    # 单侧模式：只写那一侧（1 张 PNG / 1 行 manifest / peer_file 为 None / board 落进 session.json）
    bset = hub.set_board(11, 8, 8.0)            # 走 Hub 的同一段逻辑，不做特例
    if not bset.get("ok"):
        problems.append("设棋盘格参数失败：%s" % bset)
    bcur = get_json("/api/state").get("board") or {}
    if (bcur.get("cols"), bcur.get("rows"), bcur.get("square_mm")) != (11, 8, 8.0):
        problems.append("快照里的 board 不是刚设的三个数：%s" % bcur)
    lmode = get_json("/api/shot_mode", "POST", {"mode": "L"})
    if not lmode.get("ok") or lmode.get("shot_mode") != "L":
        problems.append("切到只拍左相机失败：%s" % lmode)
    sL = get_json("/api/session/start", "POST")
    if not sL.get("ok"):
        problems.append("单侧模式开始会话失败：%s" % sL)
    # 会话进行中必须拒绝改模式（接口与 Hub 两层都要拦）
    bad1 = get_json("/api/shot_mode", "POST", {"mode": "R"})
    if bad1.get("ok"):
        problems.append("会话进行中改拍摄模式没有被拒：%s" % bad1)
    if hub.set_shot_mode("both").get("ok"):
        problems.append("会话进行中调 Hub.set_shot_mode 没有被拒")
    rL = get_json("/api/capture", "POST")
    if not rL.get("ok"):
        problems.append("单侧拍照失败：%s" % rL)
    endL = get_json("/api/session/end", "POST")
    if not endL.get("ok") or endL.get("pairs") != 1:
        problems.append("单侧会话结束异常：%s" % endL)
    # 单侧会话的一对只有一帧，按"这次实际拍的侧"算就是完整的：
    # 不能因为 PROFILE.sides 是两侧就报 pairs_complete=0、打出「不完整的对：[1]」
    sumL = (endL.get("summary") or {})
    if sumL.get("pairs_complete") != 1:
        problems.append("单侧会话的 pairs_complete 应为 1，实得 %s（原判定按两侧算）"
                        % sumL.get("pairs_complete"))
    if sumL.get("pairs_incomplete"):
        problems.append("单侧会话不该有「不完整的对」：%s" % sumL.get("pairs_incomplete"))

    if sL.get("dir"):
        dL = Path(sL["dir"])
        pngs = sorted(dL.glob("raw/*/P*.png"))
        if len(pngs) != 1:
            problems.append("单侧模式下 PNG 应为 1 张，实得 %d：%s"
                            % (len(pngs), [p.name for p in pngs]))
        lines = (dL / "manifest.jsonl").read_text(encoding="utf-8").strip().splitlines()
        if len(lines) != 1:
            problems.append("单侧模式下 manifest 应为 1 行，实得 %d" % len(lines))
        else:
            row = json.loads(lines[0])
            if row.get("side") != "L":
                problems.append("单侧模式写下的那一帧不是左相机：%s" % row.get("side"))
            if row.get("peer_file") is not None:
                problems.append("单侧模式下 peer_file 应为 null，实得 %r" % row.get("peer_file"))
        sjL = json.loads((dL / "session.json").read_text(encoding="utf-8"))
        capL = sjL.get("capture") or {}
        if capL.get("shot_mode") != "L" or capL.get("sides") != ["L"]:
            problems.append("单侧会话的 shot_mode/sides 不对：%s / %s"
                            % (capL.get("shot_mode"), capL.get("sides")))
        if capL.get("topology") != list(sides):
            problems.append("单侧会话的 capture.topology 应恒为两侧：%s" % capL.get("topology"))
        bd = sjL.get("board") or {}
        if (bd.get("cols"), bd.get("rows"), bd.get("square_mm")) != (11, 8, 8.0):
            problems.append("session.json 的 board 不是预先设进去的三个数：%s" % bd)
        if (bd.get("given") or {}).get("how") != "拍照页手填":
            problems.append("session.json 的 board.given.how 不对：%s" % bd.get("given"))
    # 只拍右相机：写下的那一帧必须带右相机的编号（1 号机），不能因为单侧就把下标算成 0
    rmode = get_json("/api/shot_mode", "POST", {"mode": "R"})
    if not rmode.get("ok"):
        problems.append("切到只拍右相机失败：%s" % rmode)
    sR = get_json("/api/session/start", "POST")
    if not sR.get("ok"):
        problems.append("只拍右相机时开始会话失败：%s" % sR)
    rR = get_json("/api/capture", "POST")
    if not rR.get("ok"):
        problems.append("只拍右相机时拍照失败：%s" % rR)
    endR = get_json("/api/session/end", "POST")
    if not endR.get("ok") or endR.get("pairs") != 1:
        problems.append("只拍右相机会话结束异常：%s" % endR)
    if sR.get("dir"):
        dR = Path(sR["dir"])
        rowR = json.loads((dR / "manifest.jsonl").read_text(encoding="utf-8").strip())
        if rowR.get("side") != "R" or rowR.get("camera_index") != 1:
            problems.append("只拍右相机写下的帧 side/camera_index 不对：%s / %s"
                            % (rowR.get("side"), rowR.get("camera_index")))
        sjR = json.loads((dR / "session.json").read_text(encoding="utf-8"))
        if (sjR.get("capture") or {}).get("sides") != ["R"]:
            problems.append("只拍右相机的 capture.sides 不对：%s"
                            % (sjR.get("capture") or {}).get("sides"))

    back = get_json("/api/shot_mode", "POST", {"mode": "both"})
    if not back.get("ok"):
        problems.append("会话结束后切不回双目：%s" % back)

    # 体检不过的路径：开始会话必须被拒；接受风险后放行，且理由要落进 session.json
    tmp2 = Path(tempfile.mkdtemp(prefix="web_capture_degraded_"))
    caps2 = [FakeCap(2), FakeCap(3)]
    hub2 = Hub(caps2, sides, idxs, infos, tmp2, "selftest-degraded",
               ["[启动校验失败] 环节：亮度与波动\n  现象：R（编号 2）亮度波动 1.63%\n  预期：< 1.00%"])
    hub2.start()
    time.sleep(0.5)
    r0 = hub2.start_session()
    if r0.get("ok") or not r0.get("need_override"):
        problems.append("体检不过时仍允许开始会话：%s" % r0)
    hub2.accept_risk()
    r1 = hub2.start_session()
    if not r1.get("ok"):
        problems.append("接受风险后仍不能开始会话：%s" % r1)
    else:
        sj2 = json.loads((Path(r1["dir"]) / "session.json").read_text(encoding="utf-8"))
        if not (sj2.get("probe_override") or {}).get("accepted"):
            problems.append("session.json 没记录「接受风险」这件事")
        if not sj2.get("probe_problems"):
            problems.append("session.json 没记录体检未通过的原因")
    hub2.stop()
    shutil.rmtree(tmp2, ignore_errors=True)

    hub.stop()
    print()
    if problems:
        print("自测失败 %d 项（假会话保留在 %s，便于对着看）：" % (len(problems), tmp))
        for p in problems:
            print("  - " + p)
        return 1
    print("自测通过：状态接口 / 开始会话 / 连拍 2 对 / 结束会话 / manifest 4 行 / "
          "CSV 与 session.json 齐备 / PNG 4 张 / 哈希一致 / "
          "只拍左相机 1 张 1 行 / 只拍右相机 1 张且编号正确 / 会话中拒改模式 / "
          "board 三个数写进 session.json")
    shutil.rmtree(tmp, ignore_errors=True)
    return 0


# ============================================================ main

def main() -> int:
    ap = argparse.ArgumentParser(description="双目采集台（网页端）")
    ap.add_argument("--left", type=int, default=None)
    ap.add_argument("--right", type=int, default=None)
    ap.add_argument("--auto", action="store_true", help="自动找两台满分辨率相机")
    ap.add_argument("--out", default=None, help="输出根目录")
    ap.add_argument("--host", default="127.0.0.1",
                    help="此版本只在本机使用（只接受 127.0.0.1 / localhost / ::1）")
    ap.add_argument("--port", type=int, default=8321)
    ap.add_argument("--note", default="")
    ap.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    ap.add_argument("--selftest", action="store_true", help="无相机自测")
    args = ap.parse_args()

    if args.host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("此版本只在本机使用，不接受 --host %s" % args.host)

    if args.selftest:
        return offline_selftest()

    applied = apply_profile_override(_profile_json())
    if applied:
        print("已用 profile.json 覆盖：%s" % ", ".join(applied))

    # 数据一律落到 rt_paths.DATA_RUNS：源码形态是 项目根/数据/runs，
    # 打包形态是 exe 旁边/数据/runs（不能落进临时目录，那样关了程序照片就没了）。
    out_root = Path(args.out) if args.out else _DATA_RUNS
    sides = list(PROFILE.sides)
    idxs = [args.left, args.right]

    if args.auto or None in idxs:
        found = core.scan_cameras()
        if len(found) < 2:
            print("只找到 %d 台 %dx%d 的相机：%s" % (len(found), PROFILE.width, PROFILE.height, found))
            print("页面仍然会启动，但只能看错误提示，不能采集。")
            idxs = (found + [None, None])[:2]
        else:
            idxs = found[:2]

    caps, infos, note, problems = [], [], "", []
    if None not in idxs:
        try:
            for i in idxs:
                caps.append(core.open_and_configure(i))
        except core.DeviceCheckError as e:
            print(e.render())
            note = "%s：%s" % (e.stage, e.detail)
            for c in caps:
                try:
                    c.release()
                except Exception:
                    pass
            caps = []
        except Exception as e:
            note = "打开相机异常：%s" % e
            for c in caps:
                try:
                    c.release()
                except Exception:
                    pass
            caps = []
        # 打开成功但体检不过：保留相机，让用户先在页面里看到画面和亮度曲线，
        # 再由人决定要不要接受风险。命令行版坚持直接退出，网页版有实时读数所以多给一个选择。
        if caps:
            try:
                infos = core.probe_only(caps, sides, idxs)
            except core.DeviceCheckError as e:
                print(e.render())
                problems = [e.render()]
                note = "%s：%s" % (e.stage, e.detail)
            except Exception as e:
                problems = ["体检异常：%s" % e]
                note = str(e)
    else:
        note = "没有找到两台可用相机"

    hub = Hub(caps, sides, idxs, infos, out_root, args.note, problems) if caps else None
    if hub is not None:
        hub.start()
        if problems:
            print("体检未通过，相机仍然打开着：页面会亮红条，点「接受风险并继续」才能开始会话。")
        else:
            print("相机就绪：%s" % "  ".join("%s=编号%d" % (s, i) for s, i in zip(sides, idxs)))
    else:
        print("相机未就绪：%s" % note)

    app = create_app(hub, note, out_root=out_root)
    url = "http://%s:%d" % (args.host, args.port)
    print()
    print("地址：     %s" % url)
    print("数据目录： %s" % out_root)
    print("Ctrl+C 停止服务；停止时会自动收尾当前会话。")
    print()
    # 必须先让服务 listen 再开浏览器，否则浏览器一定先撞上 ERR_CONNECTION_REFUSED
    if not args.no_browser:
        threading.Timer(1.8, lambda: webbrowser.open(url)).start()
    try:
        app.run(host=args.host, port=args.port, threaded=True, use_reloader=False)
    except KeyboardInterrupt:
        print("\n停止服务……")
    finally:
        if hub is not None:
            hub.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
