"""主流程编排：读入 → 检测/跟踪 → 极线校验 → 三角化 → 断段 → 出表/出图/出报告。

这里的每一个判定都对应需求 §2/§4/§5 的条款，状态码含义见 STATUS_ORDER。
"""

import json
import math
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import __version__
from .calib import load_calib
from .detect import build_detector
from .errors import CalibError, ImageError, InputError, OutputError
from .geometry import StereoModel, epipolar_residual
from .imageio import read_bgr, to_gray
from .inputs import enforce_fatal, load_inventory
from .timeline import assign_segments, compute_velocity, median_gap
from .track import Tracker

STATUS_ORDER = ["SYNTHETIC_CALIB", "LOST", "ONE_SIDE", "EDGE", "EPI_BAD",
                "INVALID", "OUT_OF_RANGE", "JUMP", "SYNC_BAD", "ILLUM_MISMATCH"]

CSV_FIELDS = ["pair_seq", "segment_id", "t_rel_s", "t_mono_ns", "t_wall_iso",
              "u_L", "v_L", "u_R", "v_R", "u_L_raw", "v_L_raw", "disp_px",
              "X_m", "Y_m", "Z_m", "X0_m", "Y0_m", "Z0_m",
              "epi_err_px", "reproj_L_px", "reproj_R_px",
              "conf_L", "conf_R", "sync_delta_ms", "status", "note"]


@dataclass
class FrameRecord:
    pair_seq: int = 0
    segment_id: int = 1
    t_rel_s: float = 0.0
    t_mono_ns: int = 0
    t_wall_iso: str = ""
    uv_raw: dict = field(default_factory=dict)      # 按目录：L→raw/left
    raw_cam: dict = field(default_factory=dict)     # 按相机：L→相机1
    uv_rect: dict = field(default_factory=dict)     # 按相机：L→相机1 的校正坐标
    conf: dict = field(default_factory=dict)
    disp_px: float = None
    epi_err_px: float = None
    reproj: dict = field(default_factory=dict)
    X_m: float = None
    Y_m: float = None
    Z_m: float = None
    X0_m: float = None
    Y0_m: float = None
    Z0_m: float = None
    sync_delta_ms: float = 0.0
    status: list = field(default_factory=list)
    note: str = ""
    luma: dict = field(default_factory=dict)
    track: dict = field(default_factory=dict)

    def add_status(self, code):
        if code and code not in self.status:
            self.status.append(code)

    @property
    def status_str(self):
        codes = [c for c in STATUS_ORDER if c in self.status]
        return "+".join(codes) if codes else "OK"


def _iso(ns):
    if not ns:
        return ""
    dt = datetime.fromtimestamp(ns / 1e9, tz=timezone.utc).astimezone()
    return dt.isoformat(timespec="milliseconds")


def _fmt(v, nd):
    if v is None:
        return ""
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return ""
    return f"{v:.{nd}f}"


def _side_map(pair_order):
    """返回 {folder_side: camera_index}。LR 表示 raw/left 就是相机1。"""
    if pair_order == "LR":
        return {"L": 1, "R": 2}
    return {"L": 2, "R": 1}


def run(run_dir, calib_path, out_dir, cfg, pair_order="LR", t_direction=None,
        allow_synthetic=False, write_overlay=False, log=print, progress=None):
    """progress(stage, done, total, rec) —— 供前端显示进度，缺省不调用。"""
    def _emit(stage, done, total, rec=None):
        if progress is not None:
            try:
                progress(stage, done, total, rec)
            except Exception:  # noqa: BLE001 —— 进度回调绝不影响主流程
                pass

    t_start = time.perf_counter()
    out_dir = Path(out_dir)

    # ------------------------------------------------ F1 输入
    inv = load_inventory(run_dir, cfg)
    enforce_fatal(inv)
    _emit("input", 0, len(inv.pairs))
    if not inv.pairs:
        raise InputError("没有可处理的图像对", hint="换一个 run 目录")

    # ------------------------------------------------ 标定
    calib = load_calib(calib_path, inv.width, inv.height,
                       t_direction_cli=t_direction,
                       allow_synthetic=allow_synthetic,
                       unit_threshold=float(cfg["stereo"]["baseline_unit_threshold"]))
    model = StereoModel(calib, float(cfg["stereo"]["rectify_alpha"]))
    detector = build_detector(cfg)
    _emit("calib", 0, len(inv.pairs))
    if calib.kind == "synthetic":
        out_dir = out_dir / "_SYNTHETIC"
        log("提示：该标定标记为 synthetic，输出隔离到 " + str(out_dir) + "，不得用作论文数据")

    cam_of = _side_map(pair_order)
    if cam_of["L"] != 1:
        calib.warnings.append(
            f"pair_order={pair_order}：raw/left 的图像按相机2处理，raw/right 按相机1处理；"
            "输出坐标系是「校正后相机1系」，即 raw/right 对应的那台相机")

    # ------------------------------------------------ 预检：视差符号
    preflight_n = min(int(cfg["track"].get("preflight_frames", 3)), len(inv.pairs))
    cache = {}
    pre = []
    for p in inv.pairs[:max(preflight_n, 1)]:
        rec, dets = _process_frame(p, inv, cfg, detector, model, calib, cam_of,
                                   trackers=None, cache=cache)
        cache[p.pair_seq] = (rec, dets)
        if rec.disp_px is not None:
            pre.append(rec.disp_px)
    if pre:
        med = float(np.median(pre))
        if med <= float(cfg["stereo"]["min_disp_px"]):
            raise CalibError(
                f"预检失败：按 pair_order={pair_order} 算出的中位视差为 {med:.3f} px（应为正）",
                hint="三种可能，按顺序排查：① 两路物理装反 → 改 --pair-order；"
                     "② 标定的 T 方向约定相反 → 加 --t-direction cam2_to_cam1；"
                     "③ 某一路采集做了水平镜像 → 检查采集台设置后重采",
                details=[f"预检帧视差：{', '.join(f'{d:.2f}' for d in pre)} px"],
            )

    # 预检通过后才建目录：失败的中断不留下空壳目录
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise OutputError(f"输出目录不可写：{out_dir}", hint="换一个有写权限的 --out 目录",
                          details=[str(exc)])

    # ------------------------------------------------ 主循环
    trackers = {"L": Tracker(cfg, detector, "L"), "R": Tracker(cfg, detector, "R")}
    rows = []
    jump_state = {"pending": False, "last_good": None}
    prev_seq = None
    for i, p in enumerate(inv.pairs):
        if p.pair_seq in cache:
            rec, dets = cache[p.pair_seq]
        else:
            rec, dets = _process_frame(p, inv, cfg, detector, model, calib, cam_of,
                                       trackers=trackers, cache=None)
        # 缺帧说明
        if prev_seq is not None and p.pair_seq > prev_seq + 1:
            missing = list(range(prev_seq + 1, p.pair_seq))
            tag = f"上段缺 pair_seq={','.join(map(str, missing))}"
            rec.note = (rec.note + "；" + tag) if rec.note else tag
        prev_seq = p.pair_seq

        _apply_jump(rec, jump_state, cfg, trackers)
        rows.append(rec)
        _emit("frame", len(rows), len(inv.pairs), rec)

    # ------------------------------------------------ F6 时间轴与断段
    t0 = rows[0].t_mono_ns if rows else 0
    for r in rows:
        r.t_rel_s = (r.t_mono_ns - t0) / 1e9
    seqs = [r.pair_seq for r in rows]
    times = [r.t_mono_ns for r in rows]
    segs, _ = assign_segments(times, seqs, cfg)
    for r, s in zip(rows, segs):
        r.segment_id = s
    vel = compute_velocity(_as_dict_rows(rows), cfg)

    # ------------------------------------------------ 落盘
    _emit("output", len(rows), len(rows))
    outputs = _write_outputs(rows, vel, inv, calib, model, cfg, out_dir, run_dir,
                             pair_order, cam_of, time.perf_counter() - t_start,
                             write_overlay)
    _emit("done", len(rows), len(rows))

    elapsed = time.perf_counter() - t_start
    log(_summary_line(rows, inv, elapsed))
    return outputs


def _as_dict_rows(rows):
    out = []
    for r in rows:
        out.append({
            "pair_seq": r.pair_seq, "segment_id": r.segment_id, "t_rel_s": r.t_rel_s,
            "X_m": r.X_m, "Y_m": r.Y_m, "Z_m": r.Z_m,
        })
    return out


def _process_frame(pair, inv, cfg, detector, model, calib, cam_of, trackers, cache):
    rec = FrameRecord(
        pair_seq=pair.pair_seq,
        t_rel_s=0.0,
        t_mono_ns=pair.t_mono_ns,
        t_wall_iso=_iso(pair.t_wall_ns),
        sync_delta_ms=float(pair.sync_delta_ms),
    )
    if calib.kind == "synthetic":
        rec.add_status("SYNTHETIC_CALIB")
    if pair.sync_delta_ms > float(cfg["sync"]["budget_ms"]):
        rec.add_status("SYNC_BAD")
        rec.note = f"左右触发差 {pair.sync_delta_ms:.3f} ms 超预算"

    grays = {}
    for side in ("L", "R"):
        srec = pair.side(side)
        if srec is None or not srec.exists:
            rec.note = (rec.note + "；" if rec.note else "") + f"{side} 路文件缺失"
            continue
        img = read_bgr(srec.abs_path)
        if srec.width and (img.shape[1], img.shape[0]) != (srec.width, srec.height):
            raise ImageError(
                f"图像尺寸与 manifest 不符：{srec.abs_path}",
                hint="该文件被替换或截断；从备份恢复后重跑",
                details=[f"manifest={srec.width}x{srec.height} 实际={img.shape[1]}x{img.shape[0]}"])
        gray = to_gray(img)
        grays[side] = (gray, img)
        rec.luma[side] = (float(gray.mean()), float(gray.std()))

    # 照明一致性（独立于采集程序自己算一遍）
    if "L" in rec.luma and "R" in rec.luma:
        dm = abs(rec.luma["L"][0] - rec.luma["R"][0])
        ds = abs(rec.luma["L"][1] - rec.luma["R"][1])
        if dm > float(cfg["illum"]["mean_diff_max"]) or ds > float(cfg["illum"]["std_diff_max"]):
            rec.add_status("ILLUM_MISMATCH")
            rec.note = (rec.note + "；" if rec.note else "") + f"左右亮度/对比度差 mean={dm:.1f} std={ds:.1f}"

    dets = {}
    for side in ("L", "R"):
        if side not in grays:
            dets[side] = None
            continue
        if trackers is None:
            cands = detector.detect_full(grays[side][0])
            det = cands[0] if cands else None
            rec.track[side] = {"mode": "full(cached)", "candidates": len(cands)}
        else:
            det, info = trackers[side].step(grays[side][0])
            rec.track[side] = info
        dets[side] = det
        if det is not None:
            rec.uv_raw[side] = (det.u, det.v)
            rec.conf[side] = det.conf

    if dets.get("L") is None and dets.get("R") is None:
        rec.add_status("LOST")
        return rec, dets
    if dets.get("L") is None or dets.get("R") is None:
        rec.add_status("ONE_SIDE")
        return rec, dets

    # 边缘判定（原始坐标）
    margin = float(cfg["stereo"]["edge_margin_px"])
    for side in ("L", "R"):
        u, v = rec.uv_raw[side]
        if (u < margin or v < margin
                or u > inv.width - margin or v > inv.height - margin):
            rec.add_status("EDGE")
            rec.note = (rec.note + "；" if rec.note else "") + f"{side} 路目标贴近图像边界"

    # 校正 + 三角化
    rect = {}
    for side in ("L", "R"):
        pts = np.array([[rec.uv_raw[side][0], rec.uv_raw[side][1]]], dtype=np.float64)
        if cam_of[side] == 1:
            rect[side] = model.rectify_cam1(pts)[0]
        else:
            rect[side] = model.rectify_cam2(pts)[0]

    side1 = "L" if cam_of["L"] == 1 else "R"
    side2 = "R" if side1 == "L" else "L"
    p1 = rect[side1].reshape(1, 2)
    p2 = rect[side2].reshape(1, 2)
    # CSV 与报告一律按相机口径：L=相机1，R=相机2
    rec.raw_cam = {"L": rec.uv_raw[side1], "R": rec.uv_raw[side2]}
    rec.uv_rect = {"L": (float(p1[0, 0]), float(p1[0, 1])),
                   "R": (float(p2[0, 0]), float(p2[0, 1]))}
    rec.conf = {"L": rec.conf[side1], "R": rec.conf[side2]}

    epi = float(epipolar_residual(p1, p2)[0])
    rec.epi_err_px = epi
    if abs(epi) > float(cfg["stereo"]["max_epi_err_px"]):
        rec.add_status("EPI_BAD")
        rec.note = (rec.note + "；" if rec.note else "") + f"极线残差 {epi:.3f} px 超限"

    disp = float(p1[0, 0] - p2[0, 0])
    rec.disp_px = disp
    if disp <= float(cfg["stereo"]["min_disp_px"]) or disp > float(cfg["stereo"]["max_disp_px"]):
        rec.add_status("INVALID")
        rec.note = (rec.note + "；" if rec.note else "") + f"视差 {disp:.3f} px 不在合理区间"
        return rec, dets

    X = model.triangulate(p1, p2)[0]
    if not np.all(np.isfinite(X)):
        rec.add_status("INVALID")
        rec.note = (rec.note + "；" if rec.note else "") + "三角化得到非有限值"
        return rec, dets

    lo, hi = cfg["stereo"]["z_range_m"]
    rec.X_m, rec.Y_m, rec.Z_m = float(X[0]), float(X[1]), float(X[2])
    if rec.Z_m < float(lo) or rec.Z_m > float(hi):
        rec.add_status("OUT_OF_RANGE")
        rec.note = (rec.note + "；" if rec.note else "") + f"Z={rec.Z_m:.4f} m 越界"

    X0 = model.to_original_cam1(X.reshape(1, 3))[0]
    rec.X0_m, rec.Y0_m, rec.Z0_m = float(X0[0]), float(X0[1]), float(X0[2])

    rp = model.reproject(X.reshape(1, 3), which=1)[0]
    rec.reproj["cam1"] = float(math.hypot(*(rp - p1[0])))
    rp2 = model.reproject(X.reshape(1, 3), which=2)[0]
    rec.reproj["cam2"] = float(math.hypot(*(rp2 - p2[0])))
    rec.reproj["L"] = rec.reproj["cam1"] if side1 == "L" else rec.reproj["cam2"]
    rec.reproj["R"] = rec.reproj["cam2"] if side1 == "L" else rec.reproj["cam1"]

    # 极线超限时置信度打折（点位保留）
    if "EPI_BAD" in rec.status:
        scale = float(cfg["stereo"]["epi_conf_scale_px"])
        for side in ("L", "R"):
            if side in rec.conf:
                rec.conf[side] *= math.exp(-abs(epi) / max(1e-9, scale))

    return rec, dets


def _apply_jump(rec, state, cfg, trackers):
    if rec.X_m is None:
        return
    cur = np.array([rec.X_m, rec.Y_m, rec.Z_m])
    limit = float(cfg["track"]["jump_mm_per_frame"]) / 1000.0
    last = state["last_good"]
    if last is not None:
        dist = float(np.linalg.norm(cur - last))
        if state["pending"] and dist > limit:
            rec.add_status("JUMP")
            rec.note = (rec.note + "；" if rec.note else "") + "跳变未回落，已重置跟踪（点位仍有效）"
            state["pending"] = False
            for t in trackers.values():
                t.reset()
        elif dist > limit:
            rec.add_status("JUMP")
            rec.note = (rec.note + "；" if rec.note else "") + f"帧间位移 {dist*1000:.1f} mm 超上限"
            state["pending"] = True
        else:
            state["pending"] = False
    state["last_good"] = cur


# ---------------------------------------------------------------- 输出

def _write_outputs(rows, vel, inv, calib, model, cfg, out_dir, run_dir, pair_order,
                   cam_of, elapsed, write_overlay):
    from . import report as report_mod
    from . import viz

    qdir = out_dir / "quality"
    qdir.mkdir(parents=True, exist_ok=True)

    cfg_snapshot = dict(cfg)
    cfg_snapshot["_runtime"] = {
        "pair_order": pair_order,
        "camera_of_folder": cam_of,
        "calib_kind": calib.kind,
        "tool_version": __version__,
    }
    with open(out_dir / "config_used.json", "w", encoding="utf-8") as f:
        json.dump(cfg_snapshot, f, ensure_ascii=False, indent=2, sort_keys=True)

    csv_path = out_dir / "trajectory.csv"
    _write_csv(csv_path, rows, cfg)
    vel_path = out_dir / "velocity.csv"
    _write_velocity_csv(vel_path, vel, cfg)

    vrows = _viz_rows(rows)
    viz.plot_trajectory_views(vrows, cfg, qdir / "traj_views.png")
    viz.plot_time_series(vrows, cfg, qdir / "time_series.png")
    viz.plot_quality(vrows, cfg, qdir / "quality.png")

    overlay_paths = []
    if write_overlay:
        odir = out_dir / "overlay"
        odir.mkdir(parents=True, exist_ok=True)
        for rec in rows:
            srec = next((p for p in inv.pairs if p.pair_seq == rec.pair_seq), None)
            if srec is None or "L" not in srec.sides or not srec.sides["L"].exists:
                continue
            img = read_bgr(srec.sides["L"].abs_path)
            overlay_paths.append(viz.draw_overlay(img, _row_dict(rec), cfg,
                                                  odir / f"P{rec.pair_seq:04d}_L_annot.png", side="L"))

    summary = report_mod.build_summary(rows, inv, calib, model, cfg, run_dir,
                                       pair_order, cam_of, elapsed, vel)
    with open(out_dir / "summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2, sort_keys=True)

    report_mod.write_report(out_dir / "report.md", summary, rows, cfg, calib, inv)
    return {
        "out_dir": out_dir,
        "trajectory": csv_path,
        "summary": out_dir / "summary.json",
        "report": out_dir / "report.md",
        "quality": [qdir / "traj_views.png", qdir / "time_series.png", qdir / "quality.png"],
        "overlay": overlay_paths,
        "rows": rows,
    }


def _viz_rows(rows):
    out = []
    for r in rows:
        confs = [v for v in (r.conf or {}).values()]
        out.append({
            "pair_seq": r.pair_seq, "segment_id": r.segment_id, "t_rel_s": r.t_rel_s,
            "X_m": r.X_m, "Y_m": r.Y_m, "Z_m": r.Z_m,
            "disp_px": r.disp_px, "epi_err_px": r.epi_err_px,
            "conf_mean": (float(np.mean(confs)) if confs else None),
        })
    return out


def _row_dict(rec):
    return {
        "pair_seq": rec.pair_seq, "status": rec.status_str, "t_rel_s": rec.t_rel_s,
        "X_m": rec.X_m, "Y_m": rec.Y_m, "Z_m": rec.Z_m,
        "disp_px": rec.disp_px, "uv_raw_L": rec.uv_raw.get("L"),
        "uv_raw_R": rec.uv_raw.get("R"), "o": rec.uv_raw,
    }


def _write_csv(path, rows, cfg):
    o = cfg["output"]
    nd_c, nd_m, nd_t = int(o["coord_decimals"]), int(o["metric_decimals"]), int(o["time_decimals"])
    with open(path, "w", encoding=o["csv_encoding"], newline="") as f:
        f.write(",".join(CSV_FIELDS) + o["csv_newline"])
        for r in rows:
            uL = r.uv_rect.get("L")
            uR = r.uv_rect.get("R")
            raw = r.raw_cam.get("L")
            vals = [
                str(r.pair_seq), str(r.segment_id),
                _fmt(r.t_rel_s, nd_t), str(r.t_mono_ns), r.t_wall_iso,
                _fmt(uL[0] if uL else None, nd_c), _fmt(uL[1] if uL else None, nd_c),
                _fmt(uR[0] if uR else None, nd_c), _fmt(uR[1] if uR else None, nd_c),
                _fmt(raw[0] if raw else None, nd_c), _fmt(raw[1] if raw else None, nd_c),
                _fmt(r.disp_px, nd_c),
                _fmt(r.X_m, nd_m), _fmt(r.Y_m, nd_m), _fmt(r.Z_m, nd_m),
                _fmt(r.X0_m, nd_m), _fmt(r.Y0_m, nd_m), _fmt(r.Z0_m, nd_m),
                _fmt(r.epi_err_px, nd_c),
                _fmt(r.reproj.get("L"), nd_c), _fmt(r.reproj.get("R"), nd_c),
                _fmt(r.conf.get("L"), nd_c), _fmt(r.conf.get("R"), nd_c),
                _fmt(r.sync_delta_ms, nd_c),
                r.status_str, _csv_text(r.note),
            ]
            f.write(",".join(vals) + o["csv_newline"])


def _csv_text(s):
    s = (s or "").replace("\n", " ").strip()
    if any(ch in s for ch in ',"'):
        s = '"' + s.replace('"', '""') + '"'
    return s


def _write_velocity_csv(path, vel, cfg):
    o = cfg["output"]
    nd = int(o["coord_decimals"])
    fields = ["pair_seq", "segment_id", "dt_s", "vx_mm_s", "vy_mm_s", "vz_mm_s",
              "speed_mm_s", "ax_mm_s2", "ay_mm_s2", "az_mm_s2", "vel_status", "reason"]
    with open(path, "w", encoding=o["csv_encoding"], newline="") as f:
        f.write(",".join(fields) + o["csv_newline"])
        for r in vel:
            vals = [str(r["pair_seq"]), str(r["segment_id"]), _fmt(r["dt_s"], 6),
                    _fmt(r["vx_mm_s"], nd), _fmt(r["vy_mm_s"], nd), _fmt(r["vz_mm_s"], nd),
                    _fmt(r["speed_mm_s"], nd), _fmt(r["ax_mm_s2"], nd),
                    _fmt(r["ay_mm_s2"], nd), _fmt(r["az_mm_s2"], nd),
                    r["vel_status"], _csv_text(r["reason"])]
            f.write(",".join(vals) + o["csv_newline"])


def _summary_line(rows, inv, elapsed):
    ok = [r for r in rows if r.X_m is not None]
    return (f"[完成] {inv.session_id}: {len(rows)} 帧处理，{len(ok)} 帧有效，"
            f"耗时 {elapsed:.2f} s，输出已写入")
