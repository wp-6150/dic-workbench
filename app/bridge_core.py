# -*- coding: utf-8 -*-
"""实验五 · 挠度对比的计算核心（不碰 HTTP、不写盘）：
拿采集台已有的一套双目标定参数，把试验会话里左右成对的棋盘格照片三角化成毫米（mm），
每一级取「所有角点位移的平均」当相机挠度，再与手填的百分表 / 千分表读数比较。

约定与采集台 traj_stereo 同一条：相机系 X 向右、Y 向下（向下为正）、Z 朝景物；
外参 X_right = R·X_left + T；一切位移都相对「0 点（空载）」那一级。
角点检测、同名匹配与三角化全部复用 采集台/traj_stereo.run_stereo_tracking（同一条规矩只留一个出处）。
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import sys
from pathlib import Path

import numpy as np

CAPTURE_DIR = Path(__file__).resolve().parent.parent / "采集台"
PHASE_LABEL = {"load": "加载", "unload": "卸载"}


def _add_capture_path():
    p = str(CAPTURE_DIR)
    if p not in sys.path:
        sys.path.insert(0, p)


def _modules():
    _add_capture_path()
    import traj_core as tc
    import traj_stereo as ts
    return tc, ts


def runs_root():
    """照片会话根目录：默认跟采集台同一条（数据/runs）；DIC_RUNS_ROOT 可指到别的目录（隔离测试用）。"""
    env = os.environ.get("DIC_RUNS_ROOT")
    if env:
        return Path(env)
    _add_capture_path()
    import rt_paths
    return Path(rt_paths.DATA_RUNS)


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return f if math.isfinite(f) else 0.0


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _fnum(v, label):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError("%s 不是数字（收到 %r）" % (label, v))
    if not math.isfinite(f):
        raise ValueError("%s 不是有限数字" % label)
    return f


def _brief(text, n=78):
    s = str(text or "").strip()
    m = re.search(r"平均重投影误差\s*([0-9.]+)\s*px（上限\s*([0-9.]+)\s*px）", s)
    if m:
        return "三角化平均重投影 %s px，上限 %s px" % (m.group(1), m.group(2))
    return s if len(s) <= n else s[:n] + "…"


def _reorder4(corners, cols, rows):
    g = np.asarray(corners, dtype=np.float64).reshape(int(rows), int(cols), 2)
    return [g.reshape(-1, 2), g[::-1, ::-1].reshape(-1, 2), g[::-1, :].reshape(-1, 2), g[:, ::-1].reshape(-1, 2)]


def _resolve_stereo_extrinsic(session_dir, calib, cols, rows, square_mm):
    """标定来源的外参与这次照片对不上时：左右内参仍用标定来源的（固定不动），
    只用本次会话自己的成对照片重解 R、T（cv2.stereoCalibrate + CALIB_FIX_INTRINSIC）。
    返回 (新的标定副本, 立体 RMS, 用上的对数)。"""
    import cv2
    tc, ts = _modules()
    geo = ts.stereo_from_calib(calib)
    KL, DL, KR, DR = geo["KL"], geo["DL"], geo["KR"], geo["DR"]
    cli = tc._cli()
    d = Path(session_dir)
    pairs, _mode = cli.build_pairs(cli.list_images(str(d / "raw" / "left")),
                                   cli.list_images(str(d / "raw" / "right")), [])
    if not pairs:
        raise ValueError("本次会话没有能配对的左右照片，解不出外参")
    obj = cli.board_object_points(cols, rows, square_mm).astype(np.float32)
    objs, img_l, img_r = [], [], []
    prev_l, shape0 = None, None
    for _key, lp, rp in pairs:
        gl, gr = cli.imread_gray(str(lp)), cli.imread_gray(str(rp))
        if gl is None or gr is None:
            continue
        rl, _ml = cli.detect_corners(gl, (cols, rows), "auto")
        rr, _mr = cli.detect_corners(gr, (cols, rows), "auto")
        if rl is None or rr is None or len(rl) != cols * rows or len(rr) != cols * rows:
            continue
        cand_l = _reorder4(rl, cols, rows)
        left = cand_l[0] if prev_l is None else min(
            cand_l, key=lambda c: float(np.median(np.linalg.norm(c - prev_l, axis=1))))
        right = min(_reorder4(rr, cols, rows), key=lambda c: float((c - left).std(axis=0).sum()))
        objs.append(obj)
        img_l.append(np.ascontiguousarray(left, dtype=np.float32))
        img_r.append(np.ascontiguousarray(right, dtype=np.float32))
        prev_l = left
        if shape0 is None:
            shape0 = (int(gl.shape[1]), int(gl.shape[0]))
    n = len(objs)
    if n < 3:
        raise ValueError("本次会话能同时检出 %d×%d 内角点的配对只有 %d 对（至少 3 对），解不出外参" % (cols, rows, n))
    size = shape0
    sz = calib.get("image_size") if isinstance(calib, dict) else None
    if isinstance(sz, (list, tuple)) and len(sz) == 2:
        try:
            size = (int(sz[0]), int(sz[1]))
        except (TypeError, ValueError):
            pass
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 500, 1e-10)
    s_rms, _, _, _, _, R, T, _, _ = cv2.stereoCalibrate(
        objs, img_l, img_r, KL.copy(), DL.reshape(1, -1), KR.copy(), DR.reshape(1, -1), size,
        flags=cv2.CALIB_FIX_INTRINSIC, criteria=crit)
    R = np.asarray(R, dtype=np.float64)
    T = np.asarray(T, dtype=np.float64).reshape(3)
    s_rms = float(s_rms)
    if not np.isfinite(s_rms) or s_rms > 1.0:
        raise ValueError("用本次 %d 对照片重解外参的立体误差 %.2f px（超过 1.0 px），这些照片解不出可靠的外参" % (n, s_rms))
    cal2 = copy.deepcopy(calib)
    cal2["stereo"] = {"R": R.tolist(), "T_mm": T.tolist(), "baseline_mm": float(np.linalg.norm(T)),
                      "rms_px": s_rms,
                      "rel_rotation_deg": float(np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1)))),
                      "used_pairs": [str(k) for k, _l, _r in pairs], "resolved_from_session": True}
    return cal2, s_rms, n


SIDE_NAME = {"L": "左相机", "R": "右相机"}


def _mono_of(session_dir, side, what):
    p = Path(session_dir) / "calib" / "calibration.json"
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError("%s（%s）的标定文件读不出来：%s" % (what, Path(session_dir).name, exc))
    m = (j.get("mono") or {}).get(side) if isinstance(j, dict) else None
    if not isinstance(m, dict):
        raise ValueError("%s（%s）里没有%s的单目标定结果（mono.%s）" % (what, Path(session_dir).name, SIDE_NAME.get(side, side), side))
    return j, m


def overlay_intrinsics(calib, left_dir=None, right_dir=None):
    """把标定来源自带的左右内参换成另外两次单目标定的结果（只取它们的 mono.L / mono.R）。
    没指定哪一侧就沿用标定来源原来的。返回 (新的标定副本, 说明文字)。"""
    out = copy.deepcopy(calib)
    notes = []
    size0 = tuple(out.get("image_size") or ()) if isinstance(out, dict) else ()
    for side, sdir, what in (("L", left_dir, "左内参来源"), ("R", right_dir, "右内参来源")):
        if not sdir:
            continue
        j, m = _mono_of(sdir, side, what)
        sz = tuple(j.get("image_size") or ()) if isinstance(j, dict) else ()
        if size0 and sz and size0 != sz:
            raise ValueError("%s（%s）的画幅 %d×%d 和标定来源的 %d×%d 不一致" % (what, Path(sdir).name, sz[0], sz[1], size0[0], size0[1]))
        out.setdefault("mono", {})[side] = m
        notes.append("%s %s" % (SIDE_NAME[side], Path(sdir).name))
    return out, "；".join(notes)

def resolve_session_dir(name):
    root = runs_root().resolve()
    s = str(name or "").strip()
    if not s:
        raise ValueError("会话名不能为空")
    if any(ch in s for ch in "/\\") or ".." in s or s in (".",):
        raise ValueError("会话名不合法：%s" % s)
    d = (root / s).resolve()
    if d.parent != root or not d.is_dir():
        raise ValueError("会话不存在：%s" % s)
    return d


def list_sessions():
    """列出照片会话与可用的双目标定来源。

    sessions：有左右成对照片的会话（pairs 是每一对的名字，如 P0001）；
    calibs：calib/calibration.json 里左右内参 + 双目外参都齐的会话。
    两个数组分开、字段类型固定（不出现 null），接口快照才不会因为某次碰巧没标定而漂移。
    """
    tc, _ts = _modules()
    cli = tc._cli()
    root = runs_root()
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
            sessions.append({"id": d.name, "n_pairs": len(pairs), "pairs": [str(k) for k, _l, _r in pairs]})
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
        calibs.append({
            "id": d.name, "cols": _int(bd.get("cols")), "rows": _int(bd.get("rows")),
            "square_mm": _num(bd.get("square_mm")),
            "baseline_mm": round(_num(st.get("baseline_mm")), 3),
            "rms_px": round(_num(st.get("rms_px")), 4),
            "created_at": str(j.get("created_at") or ""),
        })
    return {"ok": True, "sessions": sessions, "calibs": calibs, "mono_left": mono_left, "mono_right": mono_right}


def analyze(session_dir, calib, cols, rows, square_mm, rows_in=None, ref_pair=None, dial_dir=1, intrinsics_note=""):
    """对一次会话做逐级挠度换算并与表读数比较。session_dir 是目录；calib 是 calibration.json 的内容。"""
    tc, ts = _modules()
    cols, rows, square_mm = tc.norm_board_args(cols, rows, square_mm)
    if dial_dir not in (1, -1):
        raise ValueError("表的方向只能是 1（向下挠读数变大）或 -1（向下挠读数变小）")
    extrinsic_note, calib_used = "", calib
    try:
        res = ts.run_stereo_tracking(str(session_dir), cols, rows, square_mm, calib=calib)
    except ValueError as exc:
        first = str(exc)
        try:
            cal2, s_rms, n_pairs = _resolve_stereo_extrinsic(session_dir, calib, cols, rows, square_mm)
        except ValueError as exc2:
            raise ValueError("%s；试着用本次照片重解双目外参也没成：%s" % (first, exc2))
        calib_used = cal2
        try:
            res = ts.run_stereo_tracking(str(session_dir), cols, rows, square_mm, calib=cal2)
        except ValueError as exc3:
            raise ValueError("%s；用本次 %d 对照片重解外参后仍不能用：%s" % (first, n_pairs, exc3))
        old = (calib.get("stereo") or {}) if isinstance(calib, dict) else {}
        who = intrinsics_note or "这份标定的左右内参"
        extrinsic_note = ("标定来源的外参与这次照片对不上（%s）。已改用 %s + 本次会话的 %d 对照片重解外参："
                          "立体 RMS %.3f px、基线 %.1f mm（原标定自带立体 RMS %.2f px）。"
                          % (_brief(first), who, n_pairs, s_rms, float(np.linalg.norm(cal2["stereo"]["T_mm"])), _num(old.get("rms_px"))))
    frames = res.get("frames") or []
    by_pair = {str(f.get("pair")): f for f in frames}
    order = [str(f.get("pair")) for f in frames]
    if not order:
        raise ValueError("这次会话里没有配对成功的左右照片")

    src = rows_in if isinstance(rows_in, list) and rows_in else [{"pair": k} for k in order]
    stages_in = []
    for i, r in enumerate(src):
        if not isinstance(r, dict):
            raise ValueError("第 %d 级的参数格式不对" % (i + 1))
        pair = str(r.get("pair") or "").strip()
        if pair not in by_pair:
            raise ValueError("会话里没有这一对照片：%s（可用的是 %s …）" % (pair or "空", "、".join(order[:3])))
        phase = str(r.get("phase") or "load").strip()
        if phase not in PHASE_LABEL:
            raise ValueError("第 %d 级的阶段只能是 load（加载）或 unload（卸载）" % (i + 1))
        u = r.get("use", True)
        use = not (u is False or u == 0 or str(u).strip().lower() in ("0", "false", "no", "off"))
        stages_in.append({"pair": pair, "phase": phase,
                          "load": _fnum(r.get("load"), "第 %d 级的荷载" % (i + 1)),
                          "dial": _fnum(r.get("dial"), "第 %d 级的表读数" % (i + 1)),
                          "use": use})

    ref = str(ref_pair or "").strip() or order[0]
    if ref not in by_pair:
        raise ValueError("0 点（空载）选的那一级不在这次会话里：%s" % ref)
    fr_ref = by_pair[ref]
    if not fr_ref.get("ok"):
        raise ValueError("0 点（%s）这一对没算成：%s" % (ref, fr_ref.get("why") or "角点没检出或左右对不上"))
    Xref = np.asarray(fr_ref.get("coords_mm"), dtype=float).reshape(-1, 3)
    if Xref.shape[0] != cols * rows:
        raise ValueError("0 点（%s）检出的角点数（%d）与格子规格 %d×%d 不一致" % (ref, Xref.shape[0], cols, rows))
    dial_ref = next((s["dial"] for s in stages_in if s["pair"] == ref), None)

    stages = []
    for i, s in enumerate(stages_in):
        fr = by_pair[s["pair"]]
        out = {"no": i + 1, "pair": s["pair"], "index": fr.get("index"), "phase": s["phase"],
               "phase_label": PHASE_LABEL[s["phase"]], "load": s["load"], "dial_mm": s["dial"],
               "use": s["use"], "ok": False, "why": "",
               "cam_down_mm": None, "cam_right_mm": None, "cam_depth_mm": None, "cam_norm_mm": None,
               "cam_spread_mm": None, "reproj_rms_px": None, "dial_disp_mm": None,
               "diff_mm": None, "rel_pct": None}
        if not s["use"]:
            out["why"] = "这一级没参与计算"
            stages.append(out)
            continue
        if not fr.get("ok"):
            out["why"] = str(fr.get("why") or "角点没检出或左右对不上")
            stages.append(out)
            continue
        X = np.asarray(fr.get("coords_mm"), dtype=float).reshape(-1, 3)
        if X.shape != Xref.shape:
            out["why"] = "这一对检出的角点数（%d）和 0 点（%d）不一样" % (X.shape[0], Xref.shape[0])
            stages.append(out)
            continue
        d = X - Xref
        mv = d.mean(axis=0)
        out.update({"ok": True,
                    "cam_down_mm": round(float(mv[1]), 4), "cam_right_mm": round(float(mv[0]), 4),
                    "cam_depth_mm": round(float(mv[2]), 4),
                    "cam_norm_mm": round(float(np.linalg.norm(mv)), 4),
                    "cam_spread_mm": round(float(d[:, 1].std()), 4),
                    "reproj_rms_px": round(float(fr.get("reproj_rms_px") or 0.0), 3)})
        if s["dial"] is not None and dial_ref is not None:
            dd = round(dial_dir * (s["dial"] - dial_ref), 4)
            out["dial_disp_mm"] = dd
            diff = round(out["cam_down_mm"] - dd, 4)
            out["diff_mm"] = diff
            if abs(dd) >= 0.05:
                out["rel_pct"] = round(abs(diff) / abs(dd) * 100.0, 2)
        stages.append(out)

    ok_rows = [r for r in stages if r["ok"]]
    cmp_rows = [r for r in ok_rows if r["pair"] != ref and r["diff_mm"] is not None]
    diffs = [r["diff_mm"] for r in cmp_rows]
    summary = {
        "n_rows": len(stages),
        "n_used": sum(1 for r in stages if r["use"]),
        "n_ok": len(ok_rows),
        "n_failed": sum(1 for r in stages if r["use"] and not r["ok"]),
        "n_compared": len(cmp_rows),
        "max_cam_down_mm": round(max([r["cam_down_mm"] for r in ok_rows], default=0.0), 4),
        "max_abs_diff_mm": round(max([abs(v) for v in diffs], default=0.0), 4),
        "rms_diff_mm": round(float(np.sqrt(np.mean(np.square(diffs)))) if diffs else 0.0, 4),
        "max_rel_pct": round(max([r["rel_pct"] for r in cmp_rows if r["rel_pct"] is not None], default=0.0), 2),
        "dial_ref_mm": dial_ref,
        "dial_dir": dial_dir,
    }
    st = calib_used.get("stereo") if isinstance(calib_used, dict) else {}
    st = st if isinstance(st, dict) else {}
    return {"ok": True, "cols": cols, "rows": rows, "square_mm": square_mm, "n_corners": cols * rows,
            "reference": {"pair": ref, "index": fr_ref.get("index"), "dial_mm": dial_ref},
            "calib": {"baseline_mm": round(_num(st.get("baseline_mm")), 3),
                      "rms_px": round(_num(st.get("rms_px")), 4)},
            "extrinsic_resolved": bool(extrinsic_note), "extrinsic_note": extrinsic_note,
            "intrinsics_note": intrinsics_note,
            "stages": stages, "summary": summary}


def analyze_request(payload):
    """HTTP 接口用的入口：按会话名解析目录、读标定、再算。"""
    tc, _ts = _modules()
    p = payload if isinstance(payload, dict) else {}
    session = str(p.get("session") or "").strip()
    calib_session = str(p.get("calib_session") or "").strip()
    if not session:
        raise ValueError("先选试验会话（拍桥的那次）")
    if not calib_session:
        raise ValueError("先选标定来源（做过双目标定的那次会话）")
    board = p.get("board") if isinstance(p.get("board"), dict) else {}
    d = resolve_session_dir(session)
    cd = resolve_session_dir(calib_session)
    calib = tc.load_calib(cd)
    l_src = str(p.get("mono_left_session") or "").strip()
    r_src = str(p.get("mono_right_session") or "").strip()
    try:
        calib, intr_note = overlay_intrinsics(calib,
            resolve_session_dir(l_src) if l_src else None,
            resolve_session_dir(r_src) if r_src else None)
    except ValueError as exc:
        raise ValueError("内参来源用不了：%s" % exc)
    try:
        dd = float(p.get("dial_dir", 1))
    except (TypeError, ValueError):
        dd = 1.0
    res = analyze(d, calib, board.get("cols"), board.get("rows"), board.get("square_mm"),
                  rows_in=p.get("rows"), ref_pair=p.get("ref_pair"), dial_dir=(-1 if dd < 0 else 1),
                  intrinsics_note=intr_note)
    res["session"] = session
    res["calib_session"] = calib_session
    return res

