# -*- coding: utf-8 -*-
"""实验五 · 挠度对比的计算核心（不碰 HTTP、不写盘）：标定参数 + 成对照片 → 三角化（mm）→ 逐级挠度。

每级：① 探杆灰度模板归一化互相关认测头，模板中心横坐标 = 测头中线（抗亮度变化）；
② 待求点 = 测头中线与最下面一行网格线的交点（沿行位置 xq，mm，从 P1 起算）；
③ 已知点 = 最下面一行内角点 P1..Pn（画面从左到右）相对 0 点的竖向位移 dy（向下为正）；
④ xq 处用 LOESS 局部二次（最近 4 点，tricube 权重）插值出挠度，转角 θ = atan(该点斜率)；
⑤ 差值 = 相机挠度 − 表位移；相对误差 = |差值| ÷ |表位移| × 100%。

外参：先用标定来源的 R、T；对不上就用本次照片重解；本次标靶太小解不稳时借时间相近、条件好的会话的外参。
角点检测、同名匹配与三角化全部复用 采集台/traj_stereo.run_stereo_tracking。"""
from __future__ import annotations

import copy
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

import bridge_geom as bg
import bridge_interp as bi
from bridge_probe import detect_probe, detect_probe_frame
from bridge_annot import annotate_stage
from bridge_stereo import (grid_badness, fix_grid_pairing,
                           calib_health, baseline_of, recover_extrinsic)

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


from bridge_sessions import list_sessions, products_root


def load_calib_source(sid):
    """标定来源：会话名，或 product:<产物目录名>（产物/双目-*/calibration.json）。"""
    s = str(sid or "").strip()
    tc, _ts = _modules()
    if not s.startswith("product:"):
        return tc.load_calib(resolve_session_dir(s))
    nm = s[len("product:"):].strip()
    if not nm or nm != Path(nm).name or ".." in nm or "/" in nm or "\\" in nm:
        raise ValueError("双目标定来源不合法：%s" % s)
    root = products_root().resolve()
    cp = (root / nm / "calibration.json").resolve()
    if cp.parent.parent != root or not cp.is_file():
        raise ValueError("找不到这份合成双目结果：%s（产物目录里没有它的 calibration.json）" % nm)
    try:
        j = json.loads(cp.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError("合成双目结果读不出来（%s）：%s" % (nm, exc))
    if not isinstance(j, dict):
        raise ValueError("合成双目结果格式不对：%s" % nm)
    return j


def _track_ok(res, cols, rows, square_mm):
    """直接三角化的质量闸：成功帧重投影中位数 ≤ 1.2 px，且重建出的格长与标称格长相差 ≤ 12%。"""
    fr = [f for f in (res.get("frames") or []) if f.get("ok")]
    if not fr:
        return False, "没有一对照片三角化成功"
    rms = [float(f["reproj_rms_px"]) for f in fr if f.get("reproj_rms_px") is not None]
    if not rms:
        return False, "成功帧缺少重投影误差（reproj_rms_px），没法过质量闸"
    med = float(np.median(rms))
    if med > 1.2:
        return False, "平均重投影误差中位数 %.2f px（超过 1.2 px）" % med
    try:
        X = np.asarray(fr[0].get("coords_mm"), float).reshape(rows, cols, 3)
        sp = [np.linalg.norm(X[:, 1:] - X[:, :-1], axis=2).mean(), np.linalg.norm(X[1:] - X[:-1], axis=2).mean()]
        sp = float(np.mean(sp))
    except Exception as exc:
        return False, "0 点的重建坐标读不出来或长度不对：%s" % exc
    if abs(sp / float(square_mm) - 1.0) > 0.12:
        return False, "重建出的格长 %.2f mm 与标称 %.1f mm 相差超过 12%%" % (sp, float(square_mm))
    return True, ""


def analyze(session_dir, calib, cols, rows, square_mm, rows_in=None, ref_pair=None, dial_dir=1, intrinsics_note=""):
    """对一次会话做逐级挠度换算并与表读数比较。session_dir 是目录；calib 是 calibration.json 的内容。"""
    tc, ts = _modules()
    cols, rows, square_mm = tc.norm_board_args(cols, rows, square_mm)
    if dial_dir not in (1, -1):
        raise ValueError("表的方向只能是 1（向下挠读数变大）或 -1（向下挠读数变小）")
    h = calib_health(calib)
    if not h["sane"]:
        raise ValueError("所选标定来源体检不过关：%s。请换一个正常的标定来源（例如 20261223T154356_R0L2）" % "；".join(h["issues"]))
    extrinsic_note, calib_used, ext_kind = "", calib, "calib"
    res, first = None, ""
    try:
        res = ts.run_stereo_tracking(str(session_dir), cols, rows, square_mm, calib=calib)
        good, why_not = _track_ok(res, cols, rows, square_mm)
        if not good:
            first, res = "本次照片用标定来源的外参直接三角化对不上：" + why_not, None
    except ValueError as exc:
        first, res = str(exc), None
    if res is None:
        cal2, extrinsic_note, ext_kind = recover_extrinsic(session_dir, calib, cols, rows, square_mm, first)
        calib_used = cal2
        try:
            res = ts.run_stereo_tracking(str(session_dir), cols, rows, square_mm, calib=cal2)
        except ValueError as exc3:
            raise ValueError("%s；换用重解/借来的外参后仍不能用：%s" % (first, exc3))
        good2, why2 = _track_ok(res, cols, rows, square_mm)
        if not good2:
            raise ValueError("%s；重解/借来的外参也过不了质量闸：%s" % (first, why2))
    frames = res.get("frames") or []
    for f in frames:
        if not f.get("ok"):
            continue
        try:
            bad = grid_badness(f.get("coords_mm"), cols, rows, square_mm)
        except Exception:
            bad = 0.0
        if bad > 0.35:
            fixed = fix_grid_pairing(f, cols, rows, square_mm, calib_used)
            if fixed:
                f.update(fixed)
            else:
                f["ok"] = False
                f["why"] = "左右角点三维网格被拉歪（相邻角点间距偏离格子 %.1f mm 太多），这一对不可靠" % square_mm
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
    cli = tc._cli()
    # 测头会随加载一起移动（实测最大级横移 ~7 px、下移 ~15 px）：先在 0 点照片上认一次作起点，
    # 之后每一级都在自己那张照片上重新认（模板小窗粗定位 + 墙背景剪影修中线），见 detect_probe_frame。
    corners_ref = fr_ref.get("corners") or []
    gray_ref = cli.imread_gray(str(Path(session_dir) / fr_ref.get("file"))) if fr_ref.get("file") else None
    probe = detect_probe(gray_ref, corners_ref, cols, rows, square_mm) if gray_ref is not None else {"ok": False, "reason": "读不到左相机照片"}
    probe["measured_on"] = str(ref)
    probe["method"] = probe.get("method") or ""
    hint = probe
    Xa = Xref.reshape(rows, cols, 3)
    try:
        gdx = np.linalg.norm(Xa[:, 1:, :] - Xa[:, :-1, :], axis=2).mean() if cols > 1 else 0.0
        gdy = np.linalg.norm(Xa[1:, :, :] - Xa[:-1, :, :], axis=2).mean() if rows > 1 else 0.0
        grid_spacing = float((gdx + gdy) / 2.0)
    except Exception:
        grid_spacing = 0.0

    stages = []
    probe_fail, n_extrap = 0, 0
    for i, s in enumerate(stages_in):
        fr = by_pair[s["pair"]]
        out = {"no": i + 1, "pair": s["pair"], "index": fr.get("index"), "phase": s["phase"],
               "phase_label": PHASE_LABEL[s["phase"]], "load": s["load"], "dial_mm": s["dial"],
               "use": s["use"], "ok": False, "status": "", "why": "",
               "probe": None, "target": None, "known": [], "interp": None, "annot": None,
               "cam_down_mm": None, "cam_theta_deg": None, "reproj_rms_px": None, "dial_disp_mm": None,
               "diff_mm": None, "rel_pct": None}
        if not s["use"]:
            out["status"] = "unused"
            out["why"] = "这一级没参与计算"
            stages.append(out)
            continue
        if not fr.get("ok"):
            out["status"] = "stereo_failed"
            out["why"] = str(fr.get("why") or "角点没检出或左右对不上")
            stages.append(out)
            continue
        X = np.asarray(fr.get("coords_mm"), dtype=float).reshape(-1, 3)
        if X.shape != Xref.shape:
            out["status"] = "corner_count_changed"
            out["why"] = "这一对检出的角点数（%d）和 0 点（%d）不一样" % (X.shape[0], Xref.shape[0])
            stages.append(out)
            continue
        out["reproj_rms_px"] = round(float(fr.get("reproj_rms_px") or 0.0), 3)
        corners_px = fr.get("corners") or []
        gray_i = cli.imread_gray(str(Path(session_dir) / fr.get("file"))) if fr.get("file") else None
        pst = detect_probe_frame(gray_i, corners_px, cols, rows, square_mm, hint=hint) if gray_i is not None else None
        if pst and pst.get("ok"):
            hint = pst
            out["probe"] = pst
        else:
            out["status"] = "probe_failed"
            out["why"] = "测头识别失败：%s" % ((pst or {}).get("reason") or probe.get("reason") or "原因不明")
            probe_fail += 1
            stages.append(out)
            continue
        out["probe"]["measured_on"] = str(s["pair"])
        tp = bg.target_point(corners_px, cols, rows, square_mm, out["probe"]["center"][0])
        out["target"] = {"u": round(tp["u"], 2), "v": round(tp["v"], 2), "s_mm": round(tp["s_mm"], 3),
                         "col_frac": round(tp["col_frac"], 4), "row": tp["row"], "row_no": tp["row_no"],
                         "n": tp["n"], "grid_rms_u": round(tp["grid_rms_u"], 3), "grid_rms_v": round(tp["grid_rms_v"], 3)}
        known = bg.known_points(corners_px, cols, rows, square_mm, (X - Xref).reshape(rows, cols, 3))
        out["known"] = known
        try:
            itp = bi.interpolate_at([k["s_mm"] for k in known], [k["dy_mm"] for k in known], tp["s_mm"])
        except ValueError as exc:
            out["status"] = "interp_failed"
            out["why"] = "插值没算成：%s" % exc
            stages.append(out)
            continue
        out["interp"] = {"method": bi.METHOD, "value": round(itp["value"], 6),
                         "slope_deg": round(itp["slope_deg"], 4), "extrap": bool(itp["extrap"]),
                         "points": itp["points"], "point_idx": itp["point_idx"],
                         "weights": [round(w, 6) for w in itp["weights"]],
                         "h_mm": round(itp["h_mm"], 3), "k": itp["k"], "span": round(itp["span"], 4)}
        out["ok"] = True
        out["target"]["extrap"] = bool(itp["extrap"])
        out["cam_down_mm"] = round(itp["value"], 4)
        out["cam_theta_deg"] = round(itp["slope_deg"], 4)
        if itp["extrap"]:
            out["status"] = "ok_extrapolated"
            out["why"] = "待求点在已知点列之外，LOESS 是外推，结果要谨慎"
            n_extrap += 1
        else:
            out["status"] = "ok"
        out["annot"] = annotate_stage(str(Path(session_dir) / fr.get("file")), corners_px, cols, rows, square_mm,
                                       out["probe"], tp, known, itp, out["cam_down_mm"], out["cam_theta_deg"])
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
    rels = [r["rel_pct"] for r in cmp_rows if r["rel_pct"] is not None]
    summary = {
        "n_rows": len(stages),
        "n_used": sum(1 for r in stages if r["use"]),
        "n_ok": len(ok_rows),
        "n_failed": sum(1 for r in stages if r["use"] and not r["ok"]),
        "n_probe_failed": probe_fail,
        "n_extrapolated": n_extrap,
        "n_compared": len(cmp_rows),
        "max_cam_down_mm": round(max([r["cam_down_mm"] for r in ok_rows]), 4) if ok_rows else None,
        "max_abs_diff_mm": round(max([abs(v) for v in diffs]), 4) if diffs else None,
        "rms_diff_mm": round(float(np.sqrt(np.mean(np.square(diffs)))), 4) if diffs else None,
        "max_rel_pct": round(max(rels), 2) if rels else None,
        "method": bi.METHOD,
        "dial_ref_mm": dial_ref,
        "dial_dir": dial_dir,
    }
    st = calib_used.get("stereo") if isinstance(calib_used, dict) else {}
    st = st if isinstance(st, dict) else {}
    return {"ok": True, "cols": cols, "rows": rows, "square_mm": square_mm, "n_corners": cols * rows,
            "reference": {"pair": ref, "index": fr_ref.get("index"), "dial_mm": dial_ref},
            "calib": {"baseline_mm": round(baseline_of(calib_used), 3),
                      "rms_px": round(_num(st.get("rms_px")), 4)},
            "extrinsic_resolved": bool(extrinsic_note), "extrinsic_kind": ext_kind,
            "extrinsic_note": extrinsic_note, "intrinsics_note": intrinsics_note,
            "grid_spacing_mm": round(grid_spacing, 4), "grid_spacing_nominal_mm": square_mm,
            "method": bi.METHOD, "loess_k": bi.LOESS_K, "loess_widen": bi.LOESS_WIDEN, "probe": probe, "probe_tracked": True,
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
    calib = load_calib_source(calib_session)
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