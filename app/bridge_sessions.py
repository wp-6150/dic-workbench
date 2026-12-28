# -*- coding: utf-8 -*-
"""实验五 · 会话与标定来源列表（从 bridge_core 拆出，给核心文件腾 20 KB 余量）。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from bridge_stereo import calib_health, baseline_of

CAPTURE_DIR = Path(__file__).resolve().parent.parent / "采集台"


def _modules():
    p = str(CAPTURE_DIR)
    if p not in sys.path:
        sys.path.insert(0, p)
    import traj_core as tc
    import traj_stereo as ts
    return tc, ts


def _runs_root():
    env = os.environ.get("DIC_RUNS_ROOT")
    if env:
        return Path(env)
    p = str(CAPTURE_DIR)
    if p not in sys.path:
        sys.path.insert(0, p)
    import rt_paths
    return Path(rt_paths.DATA_RUNS)


def products_root():
    """合成双目结果目录：默认 产物/；隔离测试（DIC_RUNS_ROOT=…/runs）跟着到 …/产物，不沾真实产物。"""
    env = os.environ.get("DIC_PRODUCTS_ROOT")
    if env:
        return Path(env)
    rr = os.environ.get("DIC_RUNS_ROOT")
    if rr:
        return Path(rr).resolve().parent / "产物"
    _modules()
    import rt_paths
    return Path(rt_paths.PRODUCTS)


def _calib_row(cid, kind, name, j, board=None):
    """把一份完整的双目 calibration.json 变成桥页「双目标定来源」候选项。"""
    st = j.get("stereo") if isinstance(j, dict) else None
    mono = j.get("mono") if isinstance(j, dict) else None
    if not (isinstance(st, dict) and isinstance(mono, dict) and isinstance(mono.get("L"), dict) and isinstance(mono.get("R"), dict)):
        return None
    if not (st.get("R") is not None and (st.get("T_mm") is not None or st.get("T") is not None)):
        return None
    q = j.get("quality") if isinstance(j.get("quality"), dict) else {}
    intr = q.get("intrinsics_from") if isinstance(q.get("intrinsics_from"), dict) else {}
    src = j.get("source") if isinstance(j.get("source"), dict) else {}
    bd = board if isinstance(board, dict) else (j.get("board") if isinstance(j.get("board"), dict) else {})
    h = calib_health(j)
    return {
        "id": cid, "kind": kind, "name": name,
        "cols": _int(bd.get("cols")), "rows": _int(bd.get("rows")), "square_mm": _num(bd.get("square_mm")),
        "baseline_mm": round(baseline_of(j), 3), "rms_px": round(_num(st.get("rms_px")), 4),
        "created_at": str(j.get("created_at") or ""),
        "sane": bool(h["sane"]), "issues": "；".join(h["issues"]),
        "intrinsics_l": str(intr.get("L") or src.get("left_session") or ""),
        "intrinsics_r": str(intr.get("R") or src.get("right_session") or ""),
        "pairs_from": str(q.get("pairs_from") or Path(str(src.get("session") or "")).name or ""),
    }


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0



def list_sessions():
    """列出照片会话与可用的双目标定来源。

    sessions：有左右成对照片的会话（pairs 是每一对的名字，如 P0001）；
    calibs：calib/calibration.json 里左右内参 + 双目外参都齐的会话，带体检标记 sane / issues；
    两个数组分开、字段类型固定（不出现 null），接口快照才不会因为某次碰巧没标定而漂移。
    """
    tc, _ts = _modules()
    import session_purpose          # 采集台/session_purpose.py：会话用途标注的唯一出处
    from stereo_assign import assigned_for, choice_for
    cli = tc._cli()
    root = _runs_root()
    sessions, calibs, mono_left, mono_right = [], [], [], []
    if not root.is_dir():
        return {"ok": True, "sessions": sessions, "calibs": calibs, "mono_left": mono_left, "mono_right": mono_right}
    for d in sorted(root.iterdir(), key=lambda p: p.name):
        if not d.is_dir():
            continue
        ld, rd = d / "raw" / "left", d / "raw" / "right"
        pairs = []
        if ld.is_dir() and rd.is_dir():
            try:
                pairs, _mode = cli.build_pairs(cli.list_images(str(ld)), cli.list_images(str(rd)), [])
            except Exception:
                pairs = []
        if pairs:
            ch = choice_for(d.name)
            ent = {"id": d.name, "n_pairs": len(pairs), "pairs": [str(k) for k, _l, _r in pairs],
                   "stereo_assigned": assigned_for(d.name),
                   "stereo_intr_l": str(ch.get("left_intr") or ""),
                   "stereo_intr_r": str(ch.get("right_intr") or "")}
            sessions.append(session_purpose.annotate(ent))
        cp = d / "calib" / "calibration.json"
        if not cp.is_file():
            continue
        try:
            j = json.loads(cp.read_text(encoding="utf-8"))
        except Exception:
            continue
        mono = j.get("mono") if isinstance(j, dict) else None
        if not isinstance(mono, dict):
            continue
        bd = j.get("board") if isinstance(j.get("board"), dict) else {}
        for side, bucket in (("L", mono_left), ("R", mono_right)):
            m = mono.get(side)
            if isinstance(m, dict) and m.get("fx") is not None:
                bucket.append({"id": d.name, "fx": round(_num(m.get("fx")), 2), "fy": round(_num(m.get("fy")), 2),
                               "rms_px": round(_num(m.get("rms_px")), 4), "used": len(m.get("used_files") or []),
                               "created_at": str(j.get("created_at") or "")})
        st = j.get("stereo") if isinstance(j, dict) else None
        if not isinstance(st, dict):
            continue
        if not (isinstance(mono.get("L"), dict) and isinstance(mono.get("R"), dict)):
            continue
        if not (st.get("R") is not None and (st.get("T_mm") is not None or st.get("T") is not None)):
            continue
        row = _calib_row(d.name, "session", d.name, j, bd)
        if row:
            calibs.append(row)
    proot = products_root()
    if proot.is_dir():
        for d in sorted(proot.iterdir(), key=lambda p: p.name):
            if not d.is_dir() or "双目" not in d.name:
                continue
            cp = d / "calibration.json"
            if not cp.is_file():
                continue
            try:
                j = json.loads(cp.read_text(encoding="utf-8"))
            except Exception:
                continue
            row = _calib_row("product:" + d.name, "product", d.name, j)
            if row:
                calibs.append(row)
    return {"ok": True, "sessions": sessions, "calibs": calibs, "mono_left": mono_left, "mono_right": mono_right}


