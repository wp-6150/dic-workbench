# -*- coding: utf-8 -*-
"""已知真值对照：读 <会话>/truth.json，把轨迹追踪的结果与「生成位置」逐角点对账。

真值从哪来：标定/make_tracking_motion.py 生成直线移动验证会话时，每个位置的棋盘格内角点
像素坐标与虚拟 1:1 相机下的毫米坐标都是直接算出来的（不来自检测结果），写进 truth.json。
输出四类误差（每类都给 RMS 与最大值）：
  err_px      检出的角点像素位置 − 真值像素位置
  disp_px     相对参考帧的像素位移 − 真值位移
  coords_mm   解出来的角点毫米坐标 − 真值毫米坐标
  disp_mm     相对参考帧的毫米位移 − 真值位移
"""
from __future__ import annotations

import json
import os
from pathlib import Path


def load_truth(session_dir):
    p = Path(session_dir) / "truth.json"
    if not p.is_file():
        return None
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(j, dict) or not isinstance(j.get("files"), list):
        return None
    return j


def truth_summary(truth):
    if not truth:
        return None
    return {"schema": truth.get("schema"), "kind": truth.get("kind"),
            "direction": truth.get("direction"), "direction_cn": truth.get("direction_cn"),
            "states": truth.get("states"), "step_px": truth.get("step_px"),
            "step_mm": truth.get("step_mm"), "travel_px": truth.get("travel_px"),
            "travel_mm": truth.get("travel_mm"), "cols": truth.get("cols"),
            "rows": truth.get("rows"), "mm_per_px": truth.get("mm_per_px"),
            "square_mm": truth.get("square_mm")}


def _norm(vec):
    return sum(float(x) * float(x) for x in vec) ** 0.5


def _rms(vals):
    return (sum(v * v for v in vals) / len(vals)) ** 0.5 if vals else None


def _blk(vals):
    if not vals:
        return {"n": 0, "rms": None, "max": None}
    return {"n": len(vals), "rms": float(_rms(vals)), "max": float(max(vals))}


def compare(result, truth):
    """result = traj_core.run_tracking 的返回；truth = load_truth 的返回。返回纯 Python dict。"""
    if not truth:
        return {"available": False, "error": "这个会话没有 truth.json，无法对真值"}
    files = {}
    by_name = {}
    for f in truth.get("files") or []:
        if not isinstance(f, dict):
            continue
        if f.get("index") is not None:
            files[int(f["index"])] = f
        if f.get("file"):
            by_name[os.path.basename(str(f["file"]))] = f
    ref_i = result.get("reference_index")
    ref_t = files.get(int(ref_i)) if ref_i is not None else None
    if ref_t is None:
        ref_t = next(iter(files.values()), None)
    frames_out = []
    acc = {"err_px": [], "disp_px": [], "coords_mm": [], "disp_mm": []}
    if ref_t is None:
        return {"available": False, "error": "truth.json 里没有可用的角点真值", **truth_summary(truth)}
    rpx = ref_t.get("corner_px") or []
    rmm = ref_t.get("corner_mm") or []
    for fr in result.get("frames") or []:
        idx = fr.get("index")
        t = files.get(int(idx)) if idx is not None else None
        if t is None:
            t = by_name.get(os.path.basename(str(fr.get("file") or "")))
        if not fr.get("ok") or t is None:
            frames_out.append({"index": idx, "file": fr.get("file"), "ok": False,
                               "why": fr.get("why") or ("truth.json 里没有这一帧" if t is None else "")})
            continue
        corners = fr.get("corners") or []
        disp = fr.get("disp_px") or []
        coords = fr.get("coords_mm") or []
        dmm = fr.get("disp_mm") or []
        tpx = t.get("corner_px") or []
        tmm = t.get("corner_mm") or []
        n = min(len(corners), len(tpx), len(tmm), len(rpx), len(rmm))
        if n == 0:
            frames_out.append({"index": idx, "file": fr.get("file"), "ok": False, "why": "真值角点数不够"})
            continue
        e_px, dp, cm, dm = [], [], [], []
        for k in range(n):
            e_px.append(_norm([corners[k][0] - tpx[k][0], corners[k][1] - tpx[k][1]]))
            if k < len(disp):
                tdx, tdy = tpx[k][0] - rpx[k][0], tpx[k][1] - rpx[k][1]
                dp.append(_norm([disp[k][0] - tdx, disp[k][1] - tdy]))
            if k < len(coords):
                m = min(3, len(coords[k]), len(tmm[k]))
                cm.append(_norm([coords[k][j] - tmm[k][j] for j in range(m)]))
            if k < len(dmm):
                m = min(3, len(dmm[k]), len(tmm[k]), len(rmm[k]))
                dm.append(_norm([dmm[k][j] - (tmm[k][j] - rmm[k][j]) for j in range(m)]))
        acc["err_px"] += e_px
        acc["disp_px"] += dp
        acc["coords_mm"] += cm
        acc["disp_mm"] += dm
        frames_out.append({"index": idx, "file": fr.get("file"), "ok": True,
                           "err_px_max": float(max(e_px)), "err_px_rms": float(_rms(e_px)),
                           "disp_px_max": float(max(dp)) if dp else None,
                           "disp_px_rms": float(_rms(dp)) if dp else None,
                           "coords_mm_max": float(max(cm)) if cm else None,
                           "disp_mm_max": float(max(dm)) if dm else None,
                           "disp_mm_rms": float(_rms(dm)) if dm else None})
    out = {"available": True, **truth_summary(truth),
           "n_frames_total": len(result.get("frames") or []),
           "n_compared": sum(1 for f in frames_out if f.get("ok")),
           "reference_index": ref_i,
           "errors": {"err_px": _blk(acc["err_px"]), "disp_px": _blk(acc["disp_px"]),
                      "coords_mm": _blk(acc["coords_mm"]), "disp_mm": _blk(acc["disp_mm"])},
           "frames": frames_out}
    return out