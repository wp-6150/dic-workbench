# -*- coding: utf-8 -*-
"""
成对同步采集 v8（单文件版）—— 同时拍下来 + 把拍摄事实记全，不做标靶识别

为什么是一个文件：上一版拆成 device_profile / meta_schema / pair_capture 三份，
好处是职责清楚，坏处是拷给别人时经常漏拷一份就 import 失败。本文件把三份合进来，
除了可选的 safe_io（有就用，没有就内联同款实现）不依赖本目录任何模块。

同步链路照搬已验证做法，一个字不改：
  先分辨率 → 再 FOURCC(MJPG) → 多线程 grab → grab/retrieve 分离
  反了会退回 YUY2，满分辨率实测 1.6 fps（正确 25.9 fps），而 cap.set 永远返回 True。

用法：
  python pair_capture_v8.py --help
  python pair_capture_v8.py --selftest                不需要相机，跑完整写盘链路
  python pair_capture_v8.py --selftest --keep         同上，但保留假会话目录给你检查
  python pair_capture_v8.py --probe                   只做启动校验
  python pair_capture_v8.py --left 1 --right 2        手动按空格拍
  python pair_capture_v8.py --auto --pairs 20 --interval 1.0
  python pair_capture_v8.py --summary data/runs/<会话id>

退出码：0 正常 / 2 打开 / 3 分辨率 / 4 FOURCC / 5 回读 / 6 帧率 / 7 亮度 / 8 左右确认
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:                                    # 写日志文件时按控制台编码（936）落盘，不强行改 UTF-8；
    sys.stdout.reconfigure(errors="replace")   # 只兜住打不出来的字符，免得一条报错带崩整段输出
except Exception:
    pass

try:
    import cv2
    import numpy as np
except Exception as e:
    print("缺少库：", e)
    print("请先运行：  pip install opencv-python numpy")
    sys.exit(1)

try:
    from safe_io import imwrite_checked
except Exception:
    # safe_io 不在同一目录时的内联同款：cv2.imwrite 在中文路径下静默返回 False 且不抛异常，
    # 所以必须走 imencode → 普通文件写入这条不受路径编码影响的路径。
    def imwrite_checked(path, img, params=None):
        try:
            ext = os.path.splitext(path)[1].lower() or ".png"
            ok, buf = cv2.imencode(ext, img, params or [])
            if not ok:
                return False
            d = os.path.dirname(os.path.abspath(path))
            if d:
                os.makedirs(d, exist_ok=True)
            with open(path, "wb") as f:
                f.write(buf.tobytes())
            return os.path.exists(path) and os.path.getsize(path) > 0
        except Exception:
            return False


# ============================================================ 唯一配置块
# 换相机只改这里。设备相关的数值（分辨率、格式、后端、预期帧率、同步差上限、像元、焦距）
# 全部是字段，函数体里不允许再出现字面量。来源四档：实测 / 配置 / 厂方 / 推算。
@dataclass(frozen=True)
class Profile:
    model: str = "RER-USBGS5MP01XCQ8"
    backend: str = "DSHOW"                     # 实测：MSMF 在多相机场景会长时间挂死
    width: int = 2592                          # 实测
    height: int = 1944                         # 实测
    fourcc: str = "MJPG"                       # 实测（请求值，必须后设才生效）
    fourcc_aliases: Tuple[str, ...] = ("MJPG", "MJPEG")   # 配置：回读判定接受哪些写法
    sides: Tuple[str, ...] = ("L", "R")        # 配置：拓扑假设，换构型要一起改
    side_folders: Tuple[str, ...] = ("left", "right")     # 配置：与 sides 一一对应
    png_ext: str = ".png"                      # 配置：无损容器，不接受有损

    fps_expected_hz: float = 22.0              # 实测：两台同时跑的下沿（23.7 / 22.0）
    fps_floor_hz: float = 8.0                  # 配置：YUY2 回退的实测值是 1.6 fps
    fps_measure_secs: float = 1.5              # 配置
    sync_measured_mean_ms: float = 0.3         # 实测
    sync_measured_peak_ms: float = 0.6         # 实测
    sync_budget_ms: float = 2.0                # 配置：实测峰值的 3 倍余量；异常值在数十 ms 量级

    luma_floor: float = 20.0                   # 配置
    luma_ripple_pct_max: float = 1.0           # 配置
    luma_diff_max: float = 15.0                # 配置
    ripple_frames: int = 15                    # 配置：与方案 v7 同法，便于和历史数据对比

    pixel_size_um: Optional[float] = 2.2       # 厂方 datasheet，未独立复核
    focal_mm: Optional[float] = 25.0           # 厂方铭牌标称，不是标定后等效焦距
    wd_mm: Optional[float] = None              # 未测：1000-1200mm 是设计约束不是实测值
    baseline_mm: Optional[float] = None        # 未测：70mm 是推荐值
    gsd_um_per_px: Optional[float] = None      # 未测：因子缺一个就不推算

    def folder_of(self, side: str) -> str:
        return self.side_folders[self.sides.index(side)]

    def gsd(self, wd_mm: Optional[float] = None,
            focal_mm: Optional[float] = None) -> Optional[float]:
        f = self.focal_mm if focal_mm is None else focal_mm
        z = self.wd_mm if wd_mm is None else wd_mm
        if self.pixel_size_um is None or f is None or z is None or f <= 0:
            return None
        return float(self.pixel_size_um) * float(z) / float(f)


PROFILE = Profile()

_BACKEND_ATTR = {"DSHOW": "CAP_DSHOW", "MSMF": "CAP_MSMF", "ANY": "CAP_ANY"}

# 环节名 + 独立退出码：报错时要能一眼看出死在哪一步
STAGE_OPEN = "打开相机"
STAGE_RESOLUTION = "设置分辨率"
STAGE_FOURCC = "设置 FOURCC"
STAGE_READBACK = "回读比对"
STAGE_FPS = "实测帧率"
STAGE_LUMA = "亮度与波动"
STAGE_IDENTITY = "左右确认"
EXIT_CODES = {STAGE_OPEN: 2, STAGE_RESOLUTION: 3, STAGE_FOURCC: 4,
              STAGE_READBACK: 5, STAGE_FPS: 6, STAGE_LUMA: 7, STAGE_IDENTITY: 8}

# 流程参数：这些是"程序怎么跑"，不是设备数值
SETTLE_S = 0.4
WARMUP_GRABS = 5
GRAB_TIMEOUT_S = 3.0
INDEX_SCAN = 6
PREVIEW = (640, 480)
IDENT_ROUNDS = 3
IDENT_MOTION_MIN = 1.5
IDENT_WINDOW_S = 0.6

RAW_DIR = "raw"
QC_DIR = "qc"
SCHEMA_VERSION = "1.1"


class DeviceCheckError(RuntimeError):
    def __init__(self, stage: str, detail: str, measured=None, expected=None, hint: str = ""):
        self.stage, self.detail, self.measured, self.expected, self.hint = stage, detail, measured, expected, hint
        super().__init__(self.render())

    @property
    def exit_code(self) -> int:
        return EXIT_CODES.get(self.stage, 1)

    def render(self) -> str:
        out = ["[启动校验失败] 环节：%s" % self.stage, "  现象：%s" % self.detail]
        if self.expected is not None:
            out.append("  预期：%s" % (self.expected,))
        if self.measured is not None:
            out.append("  实测：%s" % (self.measured,))
        if self.hint:
            out.append("  处置：%s" % self.hint)
        return "\n".join(out)


# ============================================================ 相机与校验

def resolve_backend():
    attr = _BACKEND_ATTR.get(PROFILE.backend.upper(), "CAP_ANY")
    return getattr(cv2, attr, cv2.CAP_ANY), attr


def fcc_name(cap) -> str:
    # 读不到返回空串而不是"未知"：中文串在下游很容易被当成合法值
    try:
        v = int(cap.get(cv2.CAP_PROP_FOURCC))
    except Exception:
        return ""
    if v == 0:
        return ""
    s = "".join(chr((v >> (8 * i)) & 0xFF) for i in range(4))
    return "".join(c if 32 <= ord(c) < 127 else "?" for c in s).strip()


def fourcc_ok(code: str) -> bool:
    return bool(code) and code.upper() in PROFILE.fourcc_aliases


def read_param(cap, prop_name: str):
    # -1 和 NaN 都当读不到：CAP_PROP_GAIN 的 0 是合法值，填 0 等于伪造事实
    prop = getattr(cv2, prop_name, None)
    if prop is None:
        return None
    try:
        v = float(cap.get(prop))
    except Exception:
        return None
    return None if (v != v or v < 0) else v


def open_and_configure(idx: int):
    """环节 1-3。顺序：打开 → 设分辨率 → 设 FOURCC，顺序反了格式会被相机重置。"""
    flag, attr = resolve_backend()
    try:
        cap = cv2.VideoCapture(idx, flag)
    except Exception as e:
        raise DeviceCheckError(STAGE_OPEN, "VideoCapture 抛异常：%s" % e,
                               hint="确认相机没被其它程序占用")
    if not cap.isOpened():
        cap.release()
        raise DeviceCheckError(STAGE_OPEN, "编号 %d 打不开" % idx,
                               expected="后端 %s（%s）" % (PROFILE.backend, attr),
                               hint="换 USB 口；关掉占用相机的程序；跑 find_cameras.py 看编号")
    try:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, PROFILE.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, PROFILE.height)
    except Exception as e:
        cap.release()
        raise DeviceCheckError(STAGE_RESOLUTION, str(e),
                               expected="%dx%d" % (PROFILE.width, PROFILE.height))
    try:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*PROFILE.fourcc))
    except Exception as e:
        cap.release()
        raise DeviceCheckError(STAGE_FOURCC, str(e), expected=PROFILE.fourcc,
                               hint="确认相机支持 UVC 格式切换")
    time.sleep(SETTLE_S)
    for _ in range(WARMUP_GRABS):
        cap.grab()
    return cap


def luma_stats(frame):
    g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    g = g.astype(np.float64)
    return float(g.mean()), float(g.std())


def measure_fps(cap, secs: float):
    stamps = []
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < secs:
        ok, f = cap.read()
        if ok and f is not None:
            stamps.append(time.perf_counter())
    if len(stamps) < 3:
        return None, None
    d = np.diff(stamps) * 1000.0
    return 1000.0 / float(d.mean()), float(d.mean())


def ripple(cap, n: int):
    vals = []
    for _ in range(n):
        ok, f = cap.read()
        if ok and f is not None:
            vals.append(luma_stats(f)[0])
    if not vals:
        return None
    m = max(1e-6, float(np.mean(vals)))
    return (max(vals) - min(vals)) / m * 100.0


def verify_camera(cap, side: str, idx: int) -> Dict[str, Any]:
    """环节 4-6。cap.set 永远返回 True，所以每一项都以回读/实际解码结果为准。"""
    ok, f = cap.read()
    if not ok or f is None:
        raise DeviceCheckError(STAGE_READBACK, "%s（编号 %d）设完参数后读不出画面" % (side, idx),
                               hint="驱动切格式后没恢复出流；拔插重试")

    w, h = int(f.shape[1]), int(f.shape[0])
    if (w, h) != (PROFILE.width, PROFILE.height):
        raise DeviceCheckError(STAGE_RESOLUTION, "%s（编号 %d）解码出来是 %dx%d" % (side, idx, w, h),
                               measured="%dx%d" % (w, h),
                               expected="%dx%d" % (PROFILE.width, PROFILE.height),
                               hint="重开相机再设一次；确认这台支持该分辨率")
    # 位深假设写在代码里就必须在这里判掉，否则 luma_floor 的适用范围会悄悄失效
    if f.dtype != np.uint8:
        raise DeviceCheckError(STAGE_READBACK, "%s 画面位深是 %s，不是 uint8" % (side, f.dtype),
                               expected="uint8（8 位）",
                               hint="亮度阈值只对 8 位成立，换相机要整体重定标判据")

    code = fcc_name(cap)
    if not fourcc_ok(code):
        raise DeviceCheckError(STAGE_FOURCC, "%s（编号 %d）回读编码是 %r" % (side, idx, code or "空"),
                               measured=code or None, expected=PROFILE.fourcc,
                               hint="多半回退成 YUY2：确认先分辨率后 FOURCC；两台别挤同一个控制器")

    fps, period = measure_fps(cap, PROFILE.fps_measure_secs)
    if fps is None:
        raise DeviceCheckError(STAGE_FPS, "%s 在 %.1f 秒内读到不足 3 帧"
                               % (side, PROFILE.fps_measure_secs), hint="看亮灯/换线")
    if fps < PROFILE.fps_floor_hz:
        raise DeviceCheckError(STAGE_FPS, "%s（编号 %d）实测只有 %.1f fps" % (side, idx, fps),
                               measured="%.2f fps（周期 %.1f ms）" % (fps, period),
                               expected=">= %.1f fps（预期 %.1f）"
                                        % (PROFILE.fps_floor_hz, PROFILE.fps_expected_hz),
                               hint="1.6 fps 是 YUY2 回退的典型值：先查格式，再查 USB 带宽")

    rip = ripple(cap, PROFILE.ripple_frames)
    if rip is None:
        raise DeviceCheckError(STAGE_LUMA, "%s 测波动时一帧都没读到" % side)
    bri = luma_stats(f)[0]
    if rip >= PROFILE.luma_ripple_pct_max:
        raise DeviceCheckError(STAGE_LUMA, "%s（编号 %d）亮度波动 %.2f%%" % (side, idx, rip),
                               measured="%.2f%%（%d 帧）" % (rip, PROFILE.ripple_frames),
                               expected="< %.2f%%" % PROFILE.luma_ripple_pct_max,
                               hint="自动曝光/增益没锁；光圈环没拧紧；光源频闪")
    if bri < PROFILE.luma_floor:
        raise DeviceCheckError(STAGE_LUMA, "%s（编号 %d）画面过暗，平均亮度 %.1f" % (side, idx, bri),
                               measured="%.2f" % bri, expected=">= %.2f" % PROFILE.luma_floor,
                               hint="开光圈/加光/延长曝光；确认镜头盖取下")

    return {"side": side, "index": idx, "width": w, "height": h, "fourcc_readback": code,
            "fps_measured": round(fps, 2), "frame_period_ms": round(period, 1),
            "brightness": round(bri, 2), "brightness_ripple_pct": round(rip, 3),
            "exposure_raw": read_param(cap, "CAP_PROP_EXPOSURE"),
            "gain_raw": read_param(cap, "CAP_PROP_GAIN"),
            "wb_raw": read_param(cap, "CAP_PROP_WB_TEMPERATURE")}


def check_pair_balance(infos: List[Dict[str, Any]]):
    if len(infos) < 2:
        return
    dl = abs(infos[0]["brightness"] - infos[1]["brightness"])
    if dl > PROFILE.luma_diff_max:
        raise DeviceCheckError(STAGE_LUMA, "左右平均亮度差 %.1f" % dl,
                               measured="%.1f" % dl, expected="<= %.1f" % PROFILE.luma_diff_max,
                               hint="两路进光/曝光不一致，角点质量会不同")


# ============================================================ 触发与抓取
# 并发边界：一台 VideoCapture 同一时刻只允许一个线程碰它。
# 线程各自只碰自己那台，且 grab() 与 retrieve() 之间被 join 隔开，所以天然串行；
# 这里仍加每台一把锁，是为了以后有人从两个地方调 trigger_once 时不会踩坏 DShow 的缓冲队列。

_CAP_LOCKS: Dict[int, threading.Lock] = {}


def _lock_of(cap) -> threading.Lock:
    k = id(cap)
    lk = _CAP_LOCKS.get(k)
    if lk is None:
        lk = _CAP_LOCKS[k] = threading.Lock()
    return lk


def grab_all(caps, sides):
    """N 线程同时 grab。返回 {side: grab返回时刻ns}, 错误列表。

    同步差就是这里 done 的极差。不开 Barrier：实测无改进，只多一个失败点。
    """
    done: Dict[str, int] = {}
    errs: List[str] = []

    def worker(cap, side):
        try:
            with _lock_of(cap):
                got = cap.grab()
            if got:
                done[side] = time.perf_counter_ns()
            else:
                errs.append("%s grab 返回 False" % side)
        except Exception as e:
            errs.append("%s grab 异常：%s" % (side, e))

    ts = [threading.Thread(target=worker, args=(c, s), daemon=True) for c, s in zip(caps, sides)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=GRAB_TIMEOUT_S)
    if len(done) != len(caps) and not errs:
        errs.append("%d 个线程里 %d 个超时未返回" % (len(caps), len(caps) - len(done)))
    return done, errs


def retrieve_all(caps, sides):
    frames, stamps, errs = {}, {}, []
    for cap, side in zip(caps, sides):
        try:
            with _lock_of(cap):
                ok, f = cap.retrieve()
        except Exception as e:
            errs.append("%s retrieve 异常：%s" % (side, e))
            continue
        if ok and f is not None:
            frames[side] = f
            stamps[side] = time.perf_counter_ns()
        else:
            errs.append("%s retrieve 返回空" % side)
    return frames, stamps, errs


def trigger_once(caps, sides):
    t_trigger = time.perf_counter_ns()
    grabbed, errs = grab_all(caps, sides)
    if errs:
        return {}, t_trigger, grabbed, {}, errs
    frames, t_ret, rerr = retrieve_all(caps, sides)
    return frames, t_trigger, grabbed, t_ret, rerr


def sync_delta_ms(grabbed: Dict[str, int]) -> float:
    return (max(grabbed.values()) - min(grabbed.values())) / 1e6


# ============================================================ 写盘与显示

def save_png_atomic(path: Path, img) -> Path:
    """先写 .tmp.png 再 os.replace：半截图永远不会顶掉完整图。"""
    path = Path(path)
    if path.suffix.lower() != PROFILE.png_ext:
        raise ValueError("只接受 %s：%s" % (PROFILE.png_ext, path.name))
    tmp = path.with_name(path.name + ".tmp" + PROFILE.png_ext)
    if not imwrite_checked(str(tmp), img):
        raise IOError("写入失败：%s" % tmp)
    os.replace(tmp, path)
    return path


def _require_main_thread(what: str):
    # imshow/waitKey 依赖窗口消息泵，只能在主线程；工作线程碰它必炸或静默无响应
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("%s 只能在主线程调用" % what)


def display_copy(frame, side: str, idx: int, sid: str, seq=None):
    """只在预览/质检上用。raw 里的图永远是零处理的。"""
    _require_main_thread("display_copy")
    out = cv2.resize(frame, PREVIEW, interpolation=cv2.INTER_AREA).copy()
    cv2.rectangle(out, (0, 0), (PREVIEW[0] - 1, 44), (0, 0, 0), -1)
    cv2.putText(out, "%s  idx=%d" % (side, idx), (10, 32),
                cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 255, 0), 2, cv2.LINE_AA)
    cv2.putText(out, sid if seq is None else "%s P%04d" % (sid, seq), (250, 32),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 200, 200), 1, cv2.LINE_AA)
    return out


def _mean_abs_diff(a, b) -> float:
    ga = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY) if a.ndim == 3 else a
    gb = cv2.cvtColor(b, cv2.COLOR_BGR2GRAY) if b.ndim == 3 else b
    return float(np.abs(ga.astype(np.int16) - gb.astype(np.int16)).mean())


def confirm_sides(caps, sides, idxs, session_dir: Path, sid: str) -> Dict[str, Any]:
    """左右防接反：两台同型号无序列号回读通道，编号随插拔变，所以只能靠物理位置实测。

    流程：亮出程序认为的 L/R → 操作员只在机械左侧挥手 → 程序判定动作落在哪一路
         → 操作员回答"我刚动的是不是左侧" → 两边对不上就自动交换标签重来。
    """
    rec = {"method": "单侧动作 + 变化量判定 + 操作员确认", "rounds": [],
           "swaps": 0, "confirmed": False, "at": None}
    order = list(sides)
    for rnd in range(1, IDENT_ROUNDS + 1):
        for _ in range(3):
            for cap in caps:
                cap.grab()
        base = {}
        for cap, s in zip(caps, order):
            ok, f = cap.retrieve()
            if not ok or f is None:
                raise DeviceCheckError(STAGE_IDENTITY, "%s 取基线画面失败" % s)
            base[s] = f.copy()
        for k, s in enumerate(order):
            cv2.imshow("SIDE-" + s, display_copy(base[s], s, idxs[k], sid))
        cv2.waitKey(1)

        print()
        print("  [第 %d 轮左右确认] 窗口 SIDE-L 是程序当前认为的左侧。" % rnd)
        print("    请站到机械结构【左侧】那台相机前挥一次手，然后点任意 SIDE 窗口按空格。")
        got = None
        t_end = time.perf_counter() + 30.0
        while time.perf_counter() < t_end:
            for cap in caps:
                cap.grab()
            frames = {}
            for k, (cap, s) in enumerate(zip(caps, order)):
                ok, f = cap.retrieve()
                if ok and f is not None:
                    frames[s] = f
                    cv2.imshow("SIDE-" + s, display_copy(f, s, idxs[k], sid))
            if cv2.waitKey(1) & 0xFF == ord(" "):
                got = frames
                break
        if got is None:
            raise DeviceCheckError(STAGE_IDENTITY, "30 秒内没收到确认按键",
                                   hint="先点一下 SIDE 窗口给它焦点")

        t0 = time.perf_counter()
        acc = {s: [] for s in order}
        while time.perf_counter() - t0 < IDENT_WINDOW_S:
            for cap in caps:
                cap.grab()
            for cap, s in zip(caps, order):
                ok, f = cap.retrieve()
                if ok and f is not None:
                    acc[s].append(_mean_abs_diff(f, base[s]))
        scores = {s: (float(np.mean(v)) if v else 0.0) for s, v in acc.items()}
        detected = max(scores, key=scores.get)

        print("    变化量：%s" % "  ".join("%s=%.2f" % (s, scores[s]) for s in order))
        if scores[detected] < IDENT_MOTION_MIN:
            print("    两路都没动起来（阈值 %.1f），本轮作废。" % IDENT_MOTION_MIN)
            rec["rounds"].append({"round": rnd, "scores": scores, "detected": None})
            continue

        print("    程序判定：你动的是标为 %s 的那一路。" % detected)
        print("    请回答：你刚才动的那台，在机械上是不是【左侧】？   y=是   n=否")
        said_left = False
        t_end = time.perf_counter() + 30.0
        while time.perf_counter() < t_end:
            k = cv2.waitKey(30) & 0xFF
            if k == ord("y"):
                said_left = True
                break
            if k == ord("n"):
                break

        ident_dir = Path(session_dir) / QC_DIR / "identity"
        ident_dir.mkdir(parents=True, exist_ok=True)
        for s in order:
            if s in got:
                save_png_atomic(ident_dir / ("round%d_%s%s" % (rnd, s, PROFILE.png_ext)),
                                display_copy(got[s], s, idxs[order.index(s)], sid))
        rec["rounds"].append({"round": rnd, "scores": scores, "detected": detected,
                              "operator_says_moved_left": said_left})

        if said_left and detected == "L":
            rec["confirmed"] = True
            rec["at"] = datetime.now().astimezone().isoformat(timespec="seconds")
            print("    OK 左右确认通过。")
            break
        if said_left and detected != "L":
            print("    XX 标为 %s 的那路其实是机械左侧 —— 交换标签重来。" % detected)
            order = list(reversed(order))
            rec["swaps"] += 1
            continue
        print("    XX 你说动的不是左侧，本轮无效，重来。")

    if not rec["confirmed"]:
        raise DeviceCheckError(STAGE_IDENTITY, "%d 轮内没确认左右归属" % IDENT_ROUNDS,
                               hint="在机身上和线材上做物理标记，别靠猜")
    rec["final_order"] = order
    return rec


# ============================================================ 元数据

FIELD_GROUPS: Dict[str, List[str]] = {
    "标识": ["schema_version", "session_id", "pair_seq", "side", "file", "peer_file"],
    "时间": ["t_wall_ns", "t_trigger_mono_ns", "t_grab_done_mono_ns",
             "t_retrieve_done_mono_ns", "t_write_done_mono_ns",
             "t_pair_ready_mono_ns", "sync_delta_ms"],
    "设备回读": ["camera_index", "width", "height", "fourcc",
                 "exposure_raw", "gain_raw", "wb_raw",
                 "pixel_size_um", "focal_mm", "wd_mm", "baseline_mm", "gsd_um_per_px"],
    "文件与质检": ["file_size", "sha256", "mean_luma", "std_luma", "dropped", "note"],
}
ALL_FIELDS: List[str] = [f for g in FIELD_GROUPS.values() for f in g]
REQUIRED = ["schema_version", "session_id", "pair_seq", "side", "file", "t_wall_ns"]


@dataclass
class FrameMeta:
    schema_version: str
    session_id: str
    pair_seq: int
    side: str
    file: str
    t_wall_ns: int
    t_grab_done_mono_ns: int
    t_retrieve_done_mono_ns: int
    t_write_done_mono_ns: int
    camera_index: int
    width: int
    height: int
    fourcc: str
    file_size: int
    sha256: str
    peer_file: Optional[str] = None
    t_trigger_mono_ns: Optional[int] = None
    t_pair_ready_mono_ns: Optional[int] = None
    sync_delta_ms: Optional[float] = None
    exposure_raw: Optional[float] = None
    gain_raw: Optional[float] = None
    wb_raw: Optional[float] = None
    pixel_size_um: Optional[float] = None
    focal_mm: Optional[float] = None
    wd_mm: Optional[float] = None
    baseline_mm: Optional[float] = None
    gsd_um_per_px: Optional[float] = None
    mean_luma: Optional[float] = None
    std_luma: Optional[float] = None
    dropped: bool = False
    note: str = ""

    def validate(self) -> List[str]:
        bad: List[str] = []
        for k in REQUIRED:
            v = getattr(self, k, None)
            if v is None or (isinstance(v, str) and not v):
                bad.append("缺少必需字段 %s" % k)
        if self.side not in PROFILE.sides:
            bad.append("side 只能是 %s，当前 %r" % ("/".join(PROFILE.sides), self.side))
        if self.pair_seq < 1:
            bad.append("pair_seq 必须 >= 1，当前 %d" % self.pair_seq)
        if self.width <= 0 or self.height <= 0:
            bad.append("宽高非法：%dx%d" % (self.width, self.height))
        if self.sha256 and len(self.sha256) != 64:
            bad.append("sha256 长度应为 64，当前 %d" % len(self.sha256))
        seq = [("t_grab_done_mono_ns", self.t_grab_done_mono_ns),
               ("t_retrieve_done_mono_ns", self.t_retrieve_done_mono_ns),
               ("t_write_done_mono_ns", self.t_write_done_mono_ns)]
        for i in range(1, len(seq)):
            if seq[i][1] < seq[i - 1][1]:
                bad.append("时间倒序：%s < %s" % (seq[i][0], seq[i - 1][0]))
        return bad

    def to_row(self) -> Dict[str, Any]:
        d = asdict(self)
        return {k: d.get(k) for k in ALL_FIELDS}


def sha256_of(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


class ManifestWriter:
    """append-only + 每行 fsync：坏一行只坏一行，前面全部可读。"""

    def __init__(self, session_dir: Path):
        self.path = Path(session_dir) / "manifest.jsonl"
        self._fh = open(self.path, "a", encoding="utf-8", newline="\n")
        self._count = 0

    def append(self, meta: FrameMeta) -> None:
        bad = meta.validate()
        if bad:
            raise ValueError("元数据不合法：\n  - " + "\n  - ".join(bad))
        self._fh.write(json.dumps(meta.to_row(), ensure_ascii=False,
                                  separators=(",", ":")) + "\n")
        self._fh.flush()
        os.fsync(self._fh.fileno())
        self._count += 1

    @property
    def count(self) -> int:
        return self._count

    def close(self) -> None:
        if not self._fh.closed:
            try:
                self._fh.flush()
                os.fsync(self._fh.fileno())
            finally:
                self._fh.close()


def load_manifest(session_dir: Path) -> List[FrameMeta]:
    path = Path(session_dir) / "manifest.jsonl"
    known = {f.name for f in fields(FrameMeta)}
    out: List[FrameMeta] = []
    with open(path, "r", encoding="utf-8") as f:
        for ln, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError("%s 第 %d 行不是合法 JSON：%s" % (path.name, ln, e))
            miss = [k for k in REQUIRED if k not in raw]
            if miss:
                raise ValueError("%s 第 %d 行缺少字段：%s" % (path.name, ln, ", ".join(miss)))
            out.append(FrameMeta(**{k: v for k, v in raw.items() if k in known}))
    return out


def write_session(session_dir: Path, payload: Dict[str, Any]) -> Path:
    session_dir = Path(session_dir)
    session_dir.mkdir(parents=True, exist_ok=True)
    payload = dict(payload)
    payload.setdefault("schema_version", SCHEMA_VERSION)
    dst = session_dir / "session.json"
    fd, tmp = tempfile.mkstemp(dir=str(session_dir), prefix=".session-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dst)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return dst


def export_csv(session_dir: Path) -> Path:
    """CSV 是单向派生：给人眼看、给 Excel 画图，永远不回写。"""
    session_dir = Path(session_dir)
    metas = load_manifest(session_dir)
    dst = session_dir / "manifest.csv"
    with open(dst, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(ALL_FIELDS)
        for m in metas:
            row = m.to_row()
            w.writerow(["" if row[k] is None else row[k] for k in ALL_FIELDS])
    return dst


def verify_files(session_dir: Path, metas: Optional[List[FrameMeta]] = None) -> List[str]:
    session_dir = Path(session_dir)
    metas = list(metas) if metas is not None else load_manifest(session_dir)
    bad: List[str] = []
    for m in metas:
        p = session_dir / m.file
        if not p.exists():
            bad.append("缺文件：%s（P%04d %s）" % (m.file, m.pair_seq, m.side))
            continue
        if p.stat().st_size != m.file_size:
            bad.append("大小不符：%s" % m.file)
        if m.sha256 and sha256_of(p) != m.sha256:
            bad.append("哈希不符：%s" % m.file)
    return bad


def summarize(session_dir: Path) -> Dict[str, Any]:
    metas = load_manifest(Path(session_dir))
    by_pair: Dict[int, Dict[str, FrameMeta]] = {}
    for m in metas:
        by_pair.setdefault(m.pair_seq, {})[m.side] = m
    deltas = [m.sync_delta_ms for m in metas if m.sync_delta_ms is not None]
    luma = [m.mean_luma for m in metas if m.mean_luma is not None]
    cycles = [m.t_pair_ready_mono_ns - m.t_trigger_mono_ns for m in metas
              if m.t_pair_ready_mono_ns is not None and m.t_trigger_mono_ns is not None]

    def q(vals, p):
        s = sorted(vals)
        if len(s) == 1:
            return s[0]
        k = (len(s) - 1) * p
        lo, hi = int(k), min(int(k) + 1, len(s) - 1)
        return s[lo] + (s[hi] - s[lo]) * (k - lo)

    return {
        "pairs_total": len(by_pair),
        "pairs_complete": sum(1 for d in by_pair.values() if len(d) >= len(PROFILE.sides)),
        "pairs_incomplete": sorted(s for s, d in by_pair.items() if len(d) < len(PROFILE.sides)),
        "frames": len(metas),
        "sync_delta_ms": {"n": len(deltas), "min": min(deltas) if deltas else None,
                          "median": (sorted(deltas)[len(deltas) // 2] if deltas else None),
                          "p95": q(deltas, 0.95) if deltas else None,
                          "max": max(deltas) if deltas else None},
        "mean_luma": {"min": min(luma) if luma else None, "max": max(luma) if luma else None},
        "pair_cycle_ms": {"n": len(cycles), "median": q(cycles, 0.5) / 1e6 if cycles else None,
                          "max": max(cycles) / 1e6 if cycles else None},
    }


def format_summary(s: Dict[str, Any]) -> str:
    d = s["sync_delta_ms"]
    c = s["pair_cycle_ms"]
    out = ["对数：%d（完整 %d）" % (s["pairs_total"], s["pairs_complete"]),
           "帧数：%d" % s["frames"]]
    out.append("同步差 ms：中位 %.2f / P95 %.2f / 最大 %.2f（n=%d）"
               % (d["median"], d["p95"], d["max"], d["n"]) if d["n"] else "同步差：无有效记录")
    if c["n"]:
        out.append("单对从触发到 fsync 完成：中位 %.0f ms / 最大 %.0f ms（含写盘与刷盘）"
                   % (c["median"], c["max"]))
    if s["mean_luma"]["min"] is not None:
        out.append("亮度范围：%.1f – %.1f" % (s["mean_luma"]["min"], s["mean_luma"]["max"]))
    if s["pairs_incomplete"]:
        out.append("不完整的对：%s" % s["pairs_incomplete"])
    return "\n".join(out)


# ============================================================ 会话目录

def make_session_dir(out_root: Path, sides, idxs) -> Path:
    """mkdir(exist_ok=False)：历史上一条会话永远不可能被这一条覆盖。"""
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    tag = "".join("%s%d" % (s, i) for s, i in zip(sides, idxs))
    base = "%s_%s" % (stamp, tag)
    out_root.mkdir(parents=True, exist_ok=True)
    for k in range(10):
        sid = base if k == 0 else "%s_%d" % (base, k)
        root = out_root / sid
        try:
            root.mkdir(parents=False, exist_ok=False)
        except FileExistsError:
            continue
        for s in sides:
            (root / RAW_DIR / PROFILE.folder_of(s)).mkdir(parents=True)
        (root / QC_DIR).mkdir()
        return root
    raise RuntimeError("同一秒内已存在 10 个会话目录，检查系统时间：%s" % out_root)


# ============================================================ 主流程

def probe_only(caps, sides, idxs) -> List[Dict[str, Any]]:
    print("=" * 72)
    print("启动校验：打开 → 设分辨率 → 设 FOURCC → 回读 → 实测帧率 → 亮度波动")
    print("=" * 72)
    infos = []
    for cap, side, idx in zip(caps, sides, idxs):
        info = verify_camera(cap, side, idx)
        infos.append(info)
        print()
        print("--- %s（编号 %d）---" % (side, idx))
        print("  分辨率 %dx%d   预期 %dx%d   OK"
              % (info["width"], info["height"], PROFILE.width, PROFILE.height))
        print("  FOURCC %s       预期 %s     OK" % (info["fourcc_readback"], PROFILE.fourcc))
        print("  帧率 %.1f fps（周期 %.0f ms）  下沿 %.1f   OK"
              % (info["fps_measured"], info["frame_period_ms"], PROFILE.fps_expected_hz))
        print("  亮度 %.1f   波动 %.2f%%   上限 %.2f%%   OK"
              % (info["brightness"], info["brightness_ripple_pct"],
                 PROFILE.luma_ripple_pct_max))
        print("  曝光回读：%s" % ("%.1f" % info["exposure_raw"] if info["exposure_raw"] is not None
                                 else "读不到（UVC 常见，需在厂商工具里锁）"))
    check_pair_balance(infos)
    print()
    print("=" * 72)
    print("启动校验全部通过。")
    print("=" * 72)
    return infos


def scan_cameras() -> List[int]:
    print("自动搜索相机……")
    found = []
    for i in range(INDEX_SCAN):
        try:
            cap = open_and_configure(i)
        except DeviceCheckError:
            continue
        try:
            ok, f = cap.read()
            if ok and f is not None and (f.shape[1], f.shape[0]) == (PROFILE.width, PROFILE.height):
                found.append(i)
        finally:
            cap.release()
    return found


def main() -> int:
    ap = argparse.ArgumentParser(
        description="双目成对同步采集（单文件版）。只采集与记账，不做标靶识别与标定。")
    ap.add_argument("--left", type=int, default=None, help="左相机编号")
    ap.add_argument("--right", type=int, default=None, help="右相机编号")
    ap.add_argument("--probe", action="store_true", help="只做启动校验，不采集")
    ap.add_argument("--auto", action="store_true", help="自动搜索两台满分辨率相机")
    ap.add_argument("--pairs", type=int, default=0, help="自动连拍对数，0=手动按键")
    ap.add_argument("--interval", type=float, default=1.0, help="自动连拍间隔秒")
    ap.add_argument("--out", default=None, help="输出根目录，默认 <本目录>/../data/runs")
    ap.add_argument("--note", default="", help="写进每帧 note")
    ap.add_argument("--summary", default=None, help="打印某个会话的摘要后退出")
    ap.add_argument("--no-confirm-sides", action="store_true", help="跳过左右确认")
    ap.add_argument("--selftest", action="store_true", help="不需要相机的离线自测")
    ap.add_argument("--keep", action="store_true", help="自测时保留假会话目录")
    args = ap.parse_args()

    if args.selftest:
        return offline_selftest(args.keep)
    if args.summary:
        print(format_summary(summarize(Path(args.summary))))
        return 0

    here = Path(__file__).resolve().parent
    out_root = Path(args.out) if args.out else (here.parent / "data" / "runs")
    sides = list(PROFILE.sides)
    idxs = [args.left, args.right]

    if args.auto or None in idxs:
        found = scan_cameras()
        if len(found) < 2:
            print("[启动校验失败] 环节：%s" % STAGE_READBACK)
            print("  现象：只找到 %d 台能出 %dx%d 的相机：%s"
                  % (len(found), PROFILE.width, PROFILE.height, found))
            print("  处置：编号随插拔变化，先跑 find_cameras.py 看编号")
            return EXIT_CODES[STAGE_READBACK]
        idxs = found[:2]
        print("使用编号 %d（L）和 %d（R），左右下面实测确认" % (idxs[0], idxs[1]))

    caps = []
    try:
        try:
            for i in idxs:
                caps.append(open_and_configure(i))
        except DeviceCheckError as e:
            print(e.render())
            return e.exit_code

        try:
            infos = probe_only(caps, sides, idxs)
        except DeviceCheckError as e:
            print()
            print(e.render())
            print()
            print("校验不通过，不进入采集。不降级：只有这两台，降级只会掩盖接线或带宽问题。")
            return e.exit_code

        if args.probe:
            return 0

        session_dir = make_session_dir(out_root, sides, idxs)
        sid = session_dir.name

        identity = {"confirmed": False, "method": "skipped", "at": None}
        if not args.no_confirm_sides:
            try:
                identity = confirm_sides(caps, sides, idxs, session_dir, sid)
            except DeviceCheckError as e:
                print()
                print(e.render())
                return e.exit_code
            if identity["final_order"] != sides:
                sides = identity["final_order"]     # 只换标签，caps/idxs 保持位置不动
                print("已按确认结果重贴标签：%s"
                      % "  ".join("%s=编号%d" % (s, i) for s, i in zip(sides, idxs)))

        wall0 = time.time_ns()
        mono0 = time.perf_counter_ns()
        session = {
            "session_id": sid,
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "ended_at": None,
            "host": {"platform": platform.platform(), "python": platform.python_version(),
                     "opencv": cv2.__version__, "numpy": np.__version__,
                     "script": "pair_capture_v8", "schema": SCHEMA_VERSION},
            "device_profile": {k: (list(v) if isinstance(v, tuple) else v)
                               for k, v in asdict(PROFILE).items()},
            "capture": {
                "requested": {"width": PROFILE.width, "height": PROFILE.height,
                              "fourcc": PROFILE.fourcc, "backend": PROFILE.backend},
                "sides": sides, "index_map": dict(zip(sides, idxs)),
                "mode": "auto" if args.pairs else "manual",
            },
            "clock": {"wall_ns_at_start": wall0, "mono_ns_at_start": mono0,
                      "wall_ns_at_end": None, "mono_ns_at_end": None, "drift_ns": None,
                      "note": "差分只用单调钟；墙上钟靠这里的锚点换算，断网无 NTP 会漂"},
            "identity_confirm": identity,
            "cameras": infos,
            "board": None,          # 本轮不做标靶识别，后处理阶段填
            "failed_triggers": 0,
            "notes": args.note,
        }
        write_session(session_dir, session)
        writer = ManifestWriter(session_dir)

        print()
        print("会话目录：%s" % session_dir)
        if args.pairs:
            print("自动模式：连拍 %d 对，间隔 %.1f s，Ctrl+C 提前结束。" % (args.pairs, args.interval))
        else:
            print("手动模式：空格拍一对，q 结束。每拍完一对把手拿开、停 1 秒。")
        print()

        # seq 只数成功的对（序号连续才方便下游按 P0001..P00NN 迭代）；
        # tries 数触发次数，负责给 --pairs 收口，否则一台相机掉线会死循环
        seq, fails, tries = 0, 0, 0
        slot = {s: k for k, s in enumerate(sides)}
        try:
            while True:
                if not args.pairs:
                    frames, t_trig, grabbed, t_ret, errs = trigger_once(caps, sides)
                    if not frames or len(frames) != len(caps):
                        for e in errs:
                            print("抓帧失败：" + e)
                        time.sleep(0.05)
                        continue
                    for k, s in enumerate(sides):
                        cv2.imshow("SIDE-" + s,
                                   display_copy(frames[s], s, idxs[k], sid, seq + 1))
                    key = cv2.waitKey(1) & 0xFF
                    if key in (ord("q"), 27):
                        break
                    if key != ord(" "):
                        continue
                else:
                    if tries >= args.pairs:
                        break
                    tries += 1
                    time.sleep(args.interval)
                    frames, t_trig, grabbed, t_ret, errs = trigger_once(caps, sides)
                    if errs or len(frames) != len(caps):
                        fails += 1
                        print("第 %d 次触发失败（不计入序号）：%s"
                              % (tries, "; ".join(errs) or "取帧不全"))
                        continue

                seq += 1
                delta = sync_delta_ms(grabbed)
                t_wall = wall0 + (t_trig - mono0)      # 墙上钟只做换算，不进任何差分
                ok_all = True
                for s in sides:
                    other = sides[1] if sides[0] == s else sides[0]
                    rel = "%s/%s/P%04d_%s%s" % (RAW_DIR, PROFILE.folder_of(s), seq, s, PROFILE.png_ext)
                    dst = session_dir / rel
                    try:
                        save_png_atomic(dst, frames[s])
                    except Exception as e:
                        print("第 %d 对 %s 保存失败：%s" % (seq, s, e))
                        fails += 1
                        ok_all = False
                        break
                    t_write = time.perf_counter_ns()
                    mean_l, std_l = luma_stats(frames[s])
                    info = infos[slot[s]]
                    writer.append(FrameMeta(
                        schema_version=SCHEMA_VERSION, session_id=sid, pair_seq=seq, side=s,
                        file=rel,
                        peer_file="%s/%s/P%04d_%s%s"
                                  % (RAW_DIR, PROFILE.folder_of(other), seq, other, PROFILE.png_ext),
                        t_wall_ns=t_wall,
                        t_trigger_mono_ns=t_trig - mono0,
                        t_grab_done_mono_ns=grabbed[s] - mono0,
                        t_retrieve_done_mono_ns=t_ret[s] - mono0,
                        t_write_done_mono_ns=t_write - mono0,
                        # 这一对彻底落盘的时刻：fsync 的代价从这里直接读得出来，
                        # 它拖的是下一对的触发，不是本对的 grab
                        t_pair_ready_mono_ns=time.perf_counter_ns() - mono0,
                        sync_delta_ms=round(delta, 3),
                        camera_index=idxs[slot[s]],
                        width=int(frames[s].shape[1]), height=int(frames[s].shape[0]),
                        fourcc=info["fourcc_readback"],
                        exposure_raw=info["exposure_raw"], gain_raw=info["gain_raw"],
                        wb_raw=info["wb_raw"],
                        pixel_size_um=PROFILE.pixel_size_um, focal_mm=PROFILE.focal_mm,
                        wd_mm=PROFILE.wd_mm, baseline_mm=PROFILE.baseline_mm,
                        gsd_um_per_px=PROFILE.gsd(),
                        file_size=dst.stat().st_size, sha256=sha256_of(dst),
                        mean_luma=round(mean_l, 2), std_luma=round(std_l, 2),
                        dropped=False, note=args.note))
                if not ok_all:
                    continue
                cycle_ms = (time.perf_counter_ns() - t_trig) / 1e6
                tip = ""
                if delta > PROFILE.sync_budget_ms:
                    tip += "  ! 同步差超判废线 %.2f ms" % PROFILE.sync_budget_ms
                print("[%d] 已保存  同步差 %.2f ms  本对落盘耗时 %.0f ms%s"
                      % (seq, delta, cycle_ms, tip))

        except KeyboardInterrupt:
            print("\n收到 Ctrl+C，正在收尾……")
        finally:
            # 收尾必须覆盖异常与中断两条路径：关记录、放相机、关窗口、补 ended_at
            writer.close()
            for c in caps:
                try:
                    c.release()
                except Exception:
                    pass
            try:
                cv2.destroyAllWindows()
            except Exception:
                pass
            mono1, wall1 = time.perf_counter_ns(), time.time_ns()
            session["ended_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
            session["failed_triggers"] = fails
            session["clock"]["wall_ns_at_end"] = wall1
            session["clock"]["mono_ns_at_end"] = mono1
            session["clock"]["drift_ns"] = (wall1 - wall0) - (mono1 - mono0)
            write_session(session_dir, session)
            if writer.count:
                export_csv(session_dir)
            print()
            print("=" * 72)
            print("会话：%s" % session_dir)
            if writer.count:
                print(format_summary(summarize(session_dir)))
                print("文件：manifest.jsonl 权威 / manifest.csv 派生 / raw 原图 / qc 质检")
            else:
                print("没有保存任何帧。")
            print("=" * 72)
        return 0
    finally:
        for c in caps:
            try:
                c.release()
            except Exception:
                pass


# ============================================================ 离线自测

def offline_selftest(keep: bool = False) -> int:
    """造 3 对假数据走完 写 → 读 → 校验 → 导出 CSV，验的是拍下来之后那一段。"""
    root = Path(tempfile.mkdtemp(prefix="pair_capture_v8_"))
    try:
        sides, idxs = list(PROFILE.sides), [11, 12]
        session_dir = make_session_dir(root, sides, idxs)
        sid = session_dir.name
        for s in sides:
            assert (session_dir / RAW_DIR / PROFILE.folder_of(s)).is_dir()
        assert (session_dir / QC_DIR).is_dir()
        assert make_session_dir(root, sides, idxs) != session_dir, "同名会话必须换名字而不是复用"

        # 第一天对用随机噪声：任何有损重编码都会改变像素，能抓出来
        rng = np.random.default_rng(20261124)
        noise = {"L": rng.integers(0, 256, (PROFILE.height, PROFILE.width, 3), dtype=np.uint8),
                 "R": rng.integers(0, 256, (PROFILE.height, PROFILE.width, 3), dtype=np.uint8)}

        def fake_frame(side, seq):
            if seq == 1:
                return noise[side]
            g = np.linspace(40 + 20 * seq, 200, PROFILE.width, dtype=np.uint8)
            img = np.repeat(g[None, :, None], PROFILE.height, axis=0)
            img = np.repeat(img, 3, axis=2)
            return np.ascontiguousarray(img + (7 if side == "R" else 0))

        wall0 = 1_764_000_000_000_000_000
        mono0 = 5_000_000_000
        write_session(session_dir, {
            "session_id": sid, "device_profile": {k: (list(v) if isinstance(v, tuple) else v)
                                                  for k, v in asdict(PROFILE).items()},
            "capture": {"sides": sides, "index_map": dict(zip(sides, idxs))},
            "clock": {"wall_ns_at_start": wall0, "mono_ns_at_start": mono0},
            "identity_confirm": {"confirmed": False, "method": "selftest"},
            "board": None, "failed_triggers": 0,
        })
        writer = ManifestWriter(session_dir)
        for seq in range(1, 4):
            grabbed = {s: mono0 + 42_000_000_000 + seq * 1_000_000 + k * 140_000
                       for k, s in enumerate(sides)}
            delta = sync_delta_ms(grabbed)
            t_trig = min(grabbed.values()) - 120_000
            for s in sides:
                other = sides[1] if sides[0] == s else sides[0]
                rel = "%s/%s/P%04d_%s%s" % (RAW_DIR, PROFILE.folder_of(s), seq, s, PROFILE.png_ext)
                dst = session_dir / rel
                img = fake_frame(s, seq)
                save_png_atomic(dst, img)
                back = cv2.imdecode(np.fromfile(str(dst), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
                assert back is not None and back.shape == img.shape, "读回形状不一致"
                assert np.array_equal(back, img), "PNG 必须无损：读回像素必须逐字节相同"
                mean_l, std_l = luma_stats(img)
                writer.append(FrameMeta(
                    schema_version=SCHEMA_VERSION, session_id=sid, pair_seq=seq, side=s, file=rel,
                    peer_file="%s/%s/P%04d_%s%s"
                              % (RAW_DIR, PROFILE.folder_of(other), seq, other, PROFILE.png_ext),
                    t_wall_ns=wall0 + (t_trig - mono0),
                    t_trigger_mono_ns=t_trig - mono0,
                    t_grab_done_mono_ns=grabbed[s] - mono0,
                    t_retrieve_done_mono_ns=grabbed[s] - mono0 + 6_000_000,
                    t_write_done_mono_ns=grabbed[s] - mono0 + 9_000_000,
                    t_pair_ready_mono_ns=grabbed[s] - mono0 + 12_000_000,
                    sync_delta_ms=round(delta, 3), camera_index=idxs[sides.index(s)],
                    width=PROFILE.width, height=PROFILE.height, fourcc=PROFILE.fourcc,
                    exposure_raw=None, gain_raw=None, wb_raw=None,
                    pixel_size_um=PROFILE.pixel_size_um, focal_mm=PROFILE.focal_mm,
                    wd_mm=PROFILE.wd_mm, baseline_mm=PROFILE.baseline_mm,
                    gsd_um_per_px=PROFILE.gsd(),
                    file_size=dst.stat().st_size, sha256=sha256_of(dst),
                    mean_luma=round(mean_l, 2), std_luma=round(std_l, 2),
                    dropped=False, note="selftest P%04d" % seq))
        writer.close()

        metas = load_manifest(session_dir)
        assert len(metas) == 6, "应有 6 行，实得 %d" % len(metas)
        assert verify_files(session_dir, metas) == [], "文件与哈希必须全部对得上"
        assert all(not m.validate() for m in metas), "读回的行不应有校验问题"
        assert all(m.wd_mm is None and m.gsd_um_per_px is None for m in metas), "未测值不许被填成数"
        assert all(m.pixel_size_um == PROFILE.pixel_size_um for m in metas)
        for m in metas:
            name = Path(m.file).name
            assert name == "P%04d_%s%s" % (m.pair_seq, m.side, PROFILE.png_ext), name
            assert m.session_id not in name, "时间戳不许进文件名"

        victim = session_dir / metas[0].file
        victim.write_bytes(victim.read_bytes() + b"x")
        assert any("大小不符" in b or "哈希不符" in b for b in verify_files(session_dir, metas)), \
            "篡改必须被检出"
        save_png_atomic(victim, fake_frame(metas[0].side, 1))     # 复原，供 --keep 检查

        broken = FrameMeta(**{**metas[1].to_row(),
                              "t_grab_done_mono_ns": metas[1].t_write_done_mono_ns + 10})
        assert any("时间倒序" in b for b in broken.validate()), "时间倒序必须被拒"

        csv_path = export_csv(session_dir)
        rows = list(csv.DictReader(open(csv_path, encoding="utf-8-sig")))
        assert len(rows) == 6, "CSV 行数应为 6"
        assert list(rows[0].keys()) == ALL_FIELDS, "CSV 列顺序应与 ALL_FIELDS 一致"
        assert len(ALL_FIELDS) == 31, "字段数变了就同步改验收清单：%d" % len(ALL_FIELDS)

        raw_files = sorted((session_dir / RAW_DIR).rglob("*.*"))
        assert len(raw_files) == 6, "raw 里应只有 6 张图"
        assert all(p.suffix == PROFILE.png_ext for p in raw_files), "raw 里不许有非 PNG"

        print(format_summary(summarize(session_dir)))
        print()
        print("会话目录：%s" % session_dir)
        print("字段数：%d" % len(ALL_FIELDS))
        print()
        print("自测通过：目录不重名 / raw-qc 分离 / PNG 逐字节无损 / 哈希可校验 /")
        print("          篡改可检出 / 时间倒序被拒 / 未测值保持 None / 文件名只含序号与侧别 /")
        print("          CSV 行与列正确")
        if keep:
            print()
            print("已保留（--keep）：%s" % root)
        return 0
    finally:
        if not keep:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
