# -*- coding: utf-8 -*-
"""轨迹追踪 · 千分表真值对照（与实验五挠度对比、平板追踪 truth.json 分开）。

真值来自 data/traj_gauge_binding.json（scripts/bind_traj_gauge_truth.py 生成），
标定来源也绑在同一份文件里：左目内参 20261216Tzuo / 右目内参 20261216Tyou / 配对照片 20261224T1710shuang，
以及由这三者合成的最新双目结果（产物/双目-*）。

相机系沿用 traj_stereo（X 右、Y 下、Z 朝景物，mm）：每帧每个内角点的位移 = 本帧坐标 − 参考帧坐标；
位移均值 = 全部内角点位移向量的平均；与千分表同向的竖向位移取向上为正（−ΔY 的均值）。
千分表位移 = 本帧读数 − 参考帧读数；差值 = 相机位移均值 − 千分表位移；
相对误差 = |差值| ÷ |千分表位移| × 100%（|表位移| < 0.05 mm 不报）。
外参：优先直接用绑定的合成双目结果；若它直接三角化没过质量闸，才兜底用它的内参按本次照片重解/借大板外参。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

import rt_paths
import traj_calib as tcal
import traj_core as tc
import traj_stereo as ts

BINDING_FILE = "traj_gauge_binding.json"
MIN_REL_DISP_MM = 0.05
RMS_MEDIAN_MAX = 1.2
MIN_OWN_CORNERS = 40
R_ACCEPT = 0.5
BASELINE_LO, BASELINE_HI = 0.90, 1.10
_EXT_CACHE = {}


def binding_path():
    return Path(rt_paths.APP_ROOT) / "data" / BINDING_FILE


def load_binding():
    p = binding_path()
    if not p.is_file():
        return {"ok": True, "source": "", "sessions": {}}
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError("千分表真值绑定文件读不出来：%s" % exc)
    if not isinstance(j, dict) or not isinstance(j.get("sessions"), dict):
        raise ValueError("千分表真值绑定文件格式不对（缺 sessions）")
    return j


def find_session(binding, session_id):
    ent = (binding.get("sessions") or {}).get(str(session_id))
    return ent if isinstance(ent, dict) else None


def public_summary(ent):
    return {"session": ent.get("session"), "label": ent.get("label"),
            "squares": ent.get("squares"), "cols": ent.get("cols"), "rows": ent.get("rows"),
            "square_mm": ent.get("square_mm"), "n_pairs": ent.get("n_pairs"),
            "n_values": ent.get("n_values"), "count_ok": ent.get("count_ok"),
            "column": ent.get("column"), "excel_header": ent.get("excel_header"),
            "values": ent.get("values") or [], "note": ent.get("note") or ""}


def _grid_spacing(res):
    cols, rows = int(res.get("cols") or 0), int(res.get("rows") or 0)
    ok = next((f for f in (res.get("frames") or []) if f.get("ok")), None)
    if not ok or not cols or not rows:
        return None
    try:
        X = np.asarray(ok["coords_mm"], dtype=float).reshape(rows, cols, 3)
        parts = []
        if cols > 1:
            parts.append(np.linalg.norm(X[:, 1:] - X[:, :-1], axis=2).ravel())
        if rows > 1:
            parts.append(np.linalg.norm(X[1:] - X[:-1], axis=2).ravel())
        return float(np.concatenate(parts).mean()) if parts else None
    except Exception:
        return None


def _quality(res):
    frames = res.get("frames") or []
    oks = [f for f in frames if f.get("ok")]
    if not oks:
        return {"ok": False, "why": "没有一帧三角化成功"}
    rms = [float(f.get("reproj_rms_px") or 0.0) for f in oks]
    med, mx = float(np.median(rms)), float(max(rms))
    srms = float(((res.get("calib") or {}).get("stereo") or {}).get("rms_px") or 0.0)
    limit = max(RMS_MEDIAN_MAX, 4.0 * srms)
    sp = _grid_spacing(res)
    nom = float(res.get("square_mm") or 0)
    return {"ok": med <= limit, "n_ok": len(oks), "n_frames": len(frames),
            "rms_median_px": round(med, 4), "rms_max_px": round(mx, 4),
            "limit_px": round(limit, 4),
            "grid_spacing_mm": None if sp is None else round(sp, 4),
            "grid_nominal_mm": nom,
            "grid_rel_dev": None if (sp is None or not nom) else round(abs(sp / nom - 1.0), 4),
            "why": "" if med <= limit else "逐帧重投影误差中位数 %.2f px（上限 %.2f px）" % (med, limit)}


def _solved_ext(session_id, base, cols, rows, square_mm, calib_key):
    key = (str(calib_key), str(session_id), int(cols), int(rows), round(float(square_mm), 4))
    if key not in _EXT_CACHE:
        _EXT_CACHE[key] = tcal.solve_extrinsic_from_session(session_id, base, cols, rows, square_mm)
    return _EXT_CACHE[key]


def _acceptable(sol, b0):
    bt = float(np.linalg.norm(sol["T"]))
    return sol["rms"] <= R_ACCEPT and b0 > 0 and BASELINE_LO <= bt / b0 <= BASELINE_HI


def resolve_tracking(session_dir, entry, binding):
    """标定来源优先用绑定的合成双目结果；直接三角化不过质量闸才兜底另解外参。"""
    sd = Path(session_dir)
    sid = sd.name
    cols, rows = int(entry["cols"]), int(entry["rows"])
    sq = float(entry["square_mm"])
    ci = tcal.calib_for_session(sid, binding)
    recipe = ci.get("recipe") or {}
    base_cal, product_err = None, ""
    if ci.get("available"):
        try:
            base_cal = tcal.load_product_calib(ci["product"])
        except Exception as exc:
            product_err = str(exc)
    if base_cal is not None:
        try:
            res = ts.run_stereo_tracking(str(sd), cols, rows, sq, calib=base_cal)
            q = _quality(res)
            if q.get("ok"):
                st = base_cal.get("stereo") or {}
                meta = {"kind": "product", "resolved_from": ci["product"], "base_calib": ci["product"],
                        "rms_px": round(float(st.get("rms_px") or 0), 4),
                        "baseline_mm": round(float(st.get("baseline_mm") or 0), 3),
                        "left_session": recipe.get("left_session"), "right_session": recipe.get("right_session"),
                        "pair_session": recipe.get("pair_session"),
                        "note": "取绑定的合成双目结果 %s：左目内参 %s，右目内参 %s，外参由配对照片 %s 解出（双目 RMS %.3f px，基线 %.2f mm）。"
                                % (ci["product"], recipe.get("left_session"), recipe.get("right_session"),
                                   recipe.get("pair_session"), float(st.get("rms_px") or 0), float(st.get("baseline_mm") or 0))}
                return res, base_cal, meta, q
            product_err = q.get("why") or "质量没过"
        except Exception as exc:
            product_err = str(exc)
    else:
        product_err = product_err or "没有找到与绑定来源对应的合成双目结果"
    # —— 兜底：用合成双目结果（没有就用基础标定）的左右内参，按本次照片重解外参；小板借最近大板 ——
    if base_cal is not None:
        base = base_cal
        base_label = "合成双目结果 %s 的左右内参" % ci.get("product")
    else:
        base_sid = str(binding.get("calib_session") or "").strip()
        if not base_sid:
            raise ValueError("没有可用的标定来源：%s" % product_err)
        base = tc.load_calib(tcal.session_dir(base_sid))
        base_label = "基础标定 %s 的左右内参" % base_sid
    b0 = float(ts.stereo_from_calib(base)["baseline_mm"])
    if b0 <= 0:
        raise ValueError("标定来源没有可用的双目基线")
    calib_key = str(ci.get("product") or binding.get("calib_session") or "")
    candidates, attempts = [], []
    if cols * rows >= MIN_OWN_CORNERS:
        try:
            sol = _solved_ext(sid, base, cols, rows, sq, calib_key)
            if _acceptable(sol, b0):
                bt = float(np.linalg.norm(sol["T"]))
                cal = tcal.with_stereo(base, sol["R"], sol["T"], sol["rms"], {"resolved_from_session": True})
                meta = {"kind": "own", "resolved_from": sid, "base_calib": calib_key,
                        "rms_px": round(sol["rms"], 4), "baseline_mm": round(bt, 3),
                        "left_session": recipe.get("left_session"), "right_session": recipe.get("right_session"),
                        "pair_session": recipe.get("pair_session"),
                        "note": "%s；绑定的合成双目结果 %s 直接三角化没通过（%s），外参改用本会话照片重解（立体 RMS %.3f px，基线 %.2f mm）。"
                                % (base_label, ci.get("product") or "（无）", product_err, sol["rms"], bt)}
                candidates.append((cal, meta))
            else:
                attempts.append("本会话重解外参不可靠（RMS %.3f px，基线 %.1f mm）" % (sol["rms"], float(np.linalg.norm(sol["T"]))))
        except Exception as exc:
            attempts.append("本会话重解外参失败：%s" % exc)
    else:
        attempts.append("本会话只有 %d 个内角点，自己解外参不稳" % (cols * rows))
    if not candidates:
        others = [e for e in (binding.get("sessions") or {}).values()
                  if isinstance(e, dict) and e.get("session") != sid
                  and int(e.get("cols") or 0) * int(e.get("rows") or 0) >= MIN_OWN_CORNERS]
        cur_t = tcal.stamp(sid)
        others.sort(key=lambda e: abs((tcal.stamp(e.get("session")) or 0) - (cur_t or 0)))
        for e in others:
            osid = str(e.get("session"))
            try:
                sol = _solved_ext(osid, base, int(e["cols"]), int(e["rows"]), float(e["square_mm"]), calib_key)
            except Exception as exc:
                attempts.append("%s 重解外参失败：%s" % (osid, exc))
                continue
            if not _acceptable(sol, b0):
                attempts.append("%s 重解外参不可靠" % osid)
                continue
            bt = float(np.linalg.norm(sol["T"]))
            cal = tcal.with_stereo(base, sol["R"], sol["T"], sol["rms"], {"resolved_from_session": True})
            meta = {"kind": "borrowed", "resolved_from": osid, "base_calib": calib_key,
                    "rms_px": round(sol["rms"], 4), "baseline_mm": round(bt, 3),
                    "left_session": recipe.get("left_session"), "right_session": recipe.get("right_session"),
                    "pair_session": recipe.get("pair_session"),
                    "note": "%s；本会话标靶小，兜底借用时间最近的 %s（%s）重解的外参（立体 RMS %.3f px，基线 %.2f mm）。"
                            % (base_label, osid, e.get("label") or "大板会话", sol["rms"], bt)}
            candidates.append((cal, meta))
    if not candidates:
        raise ValueError("没有可用的双目外参：%s" % "；".join(attempts[:4]))
    last = attempts[-1] if attempts else "原因不明"
    for cal, meta in candidates:
        try:
            res = ts.run_stereo_tracking(str(sd), cols, rows, sq, calib=cal)
        except Exception as exc:
            last = str(exc)
            continue
        q = _quality(res)
        if q.get("ok"):
            return res, cal, meta, q
        last = q.get("why") or "质量检查没过"
    raise ValueError("千分表对照的双目三角化没通过质量检查：%s" % last)


def compare_gauge(res, entry, binding):
    """把逐帧三维坐标按绑定对到千分表读数，取全部内角点位移均值与真值比较。"""
    frames = res.get("frames") or []
    by_pair = {str(f.get("pair")): f for f in frames if f.get("pair") is not None}
    by_index = {int(f.get("index")): f for f in frames if f.get("index") is not None}
    bindings = [b for b in (entry.get("bindings") or []) if isinstance(b, dict)]
    if not bindings:
        raise ValueError("这个会话的真值绑定里没有帧")
    def _find(b):
        """优先按照片对（pair）找；单相机没有 pair，就按帧序号 index 找（手动真值用）。"""
        p = b.get("pair")
        if p is not None and str(p) in by_pair:
            return by_pair[str(p)]
        if b.get("index") is not None:
            return by_index.get(int(b["index"]))
        return None
    ref_i = int(res.get("reference_index") or 0)
    ref_f = frames[ref_i] if 0 <= ref_i < len(frames) else None
    ref_b = next((b for b in bindings if ref_f is not None and _find(b) is ref_f), None) or bindings[0]
    ref_f = _find(ref_b)
    if not ref_f or not ref_f.get("ok"):
        raise ValueError("参考帧 %s 没有三角化成功，算不出相对位移"
                         % (ref_b.get("pair") if ref_b.get("pair") is not None else ref_b.get("no")))
    X0 = np.asarray(ref_f.get("coords_mm"), dtype=float)
    dial_ref = float(ref_b["dial"])
    n_expected = int(res.get("n_corners") or X0.shape[0])
    rows_out = []
    for b in bindings:
        pair = str(b.get("pair")) if b.get("pair") is not None else None
        row = {"no": b.get("no"), "pair": pair, "file": b.get("file"), "file_r": b.get("file_r"),
               "dial_mm": float(b["dial"]) if b.get("dial") is not None else None,
               "ok": False, "why": "", "n_corners": n_expected,
               "dial_disp_mm": None, "cam_disp_up_mm": None, "mean_dx_mm": None,
               "mean_dy_mm": None, "mean_dz_mm": None, "mean_norm_mm": None,
               "corner_spread_mm": None, "diff_mm": None, "rel_pct": None,
               "reproj_rms_px": None}
        f = _find(b)
        if not f:
            row["why"] = "这次会话里找不到这一帧照片"
            rows_out.append(row); continue
        if not f.get("ok"):
            row["why"] = str(f.get("why") or "角点没检出或三角化失败")
            rows_out.append(row); continue
        X = np.asarray(f.get("coords_mm"), dtype=float)
        if X.shape != X0.shape or X.shape[0] != n_expected:
            row["why"] = "这一帧的内角点数（%d）和参考帧（%d）对不上" % (X.shape[0], X0.shape[0])
            rows_out.append(row); continue
        D = X - X0
        dmean = D.mean(axis=0)
        up = -D[:, 1]
        dial = row["dial_mm"]
        if dial is None:
            row["why"] = "这一帧没有千分表读数"
            rows_out.append(row); continue
        dd = float(dial - dial_ref)
        cam_up = float(up.mean())
        diff = cam_up - dd
        rel = (abs(diff) / abs(dd) * 100.0) if abs(dd) >= MIN_REL_DISP_MM else None
        row.update({"ok": True, "dial_disp_mm": round(dd, 4), "cam_disp_up_mm": round(cam_up, 4),
                    "mean_dx_mm": round(float(dmean[0]), 4), "mean_dy_mm": round(float(dmean[1]), 4),
                    "mean_dz_mm": round(float(dmean[2]), 4),
                    "mean_norm_mm": round(float(np.linalg.norm(D, axis=1).mean()), 4),
                    "corner_spread_mm": round(float(up.max() - up.min()), 4),
                    "diff_mm": round(diff, 4),
                    "rel_pct": None if rel is None else round(rel, 2),
                    "reproj_rms_px": f.get("reproj_rms_px")})
        rows_out.append(row)
    ok_rows = [r for r in rows_out if r.get("ok")]
    ref_pair = str(ref_b.get("pair")) if ref_b.get("pair") is not None else None
    def _is_ref(r):
        if ref_b.get("no") is not None and r.get("no") is not None:
            return r.get("no") == ref_b.get("no")
        return r.get("pair") is not None and r.get("pair") == ref_pair
    cmp_rows = [r for r in ok_rows if not _is_ref(r)]
    diffs = [float(r["diff_mm"]) for r in cmp_rows]
    rels = [float(r["rel_pct"]) for r in cmp_rows if r.get("rel_pct") is not None]
    spreads = [float(r["corner_spread_mm"]) for r in ok_rows if r.get("corner_spread_mm") is not None]
    summary = {
        "n_frames": len(bindings), "n_ok": len(ok_rows), "n_compared": len(cmp_rows),
        "max_abs_diff_mm": round(max([abs(x) for x in diffs], default=0.0), 4),
        "mean_abs_diff_mm": round(float(np.mean([abs(x) for x in diffs])) if diffs else 0.0, 4),
        "rms_diff_mm": round(float(np.sqrt(np.mean(np.square(diffs)))) if diffs else 0.0, 4),
        "mean_rel_pct": round(float(np.mean(rels)) if rels else 0.0, 2),
        "max_rel_pct": round(max(rels) if rels else 0.0, 2),
        "max_corner_spread_mm": round(max(spreads) if spreads else 0.0, 4),
    }
    notes = [
        "真值（理论值）= 千分表读数的变化 = 本帧读数 − 参考帧读数（表上读数是绝对读数，先减掉第一帧才是位移）。",
        "相机实测 = 全部内角点的位移均值（相对参考帧的位移向量取平均），与千分表同向的竖向分量取向上为正（−ΔY 的均值）。",
        "差值 = 相机实测位移均值 − 真值；相对误差 = |差值| ÷ |真值| × 100%%（|真值| < %.2f mm 不算；真值很小时相对误差会被放大，优先看差值 mm）。" % MIN_REL_DISP_MM,
    ]
    if summary["max_corner_spread_mm"] > 0.1:
        notes.append("本组各内角点的竖向位移并不完全一致（角点间最大差 %.3f mm），说明标定板在移动时有转动/倾斜；题目要求取全部内角点的均值，与千分表单点读数之间的差包含这部分转动贡献。" % summary["max_corner_spread_mm"])
    if entry.get("note"):
        notes.append(str(entry["note"]))
    if binding.get("source"):
        col = entry.get("column")
        notes.append("真值来源：%s%s，与平板追踪的 truth.json 真值分开。"
                     % (binding.get("source"), ("（%s 列）" % col) if col else ""))
    return {"available": True, "truth_kind": "gauge", "source": binding.get("source") or "",
            "label": entry.get("label"), "cols": int(entry["cols"]), "rows": int(entry["rows"]),
            "square_mm": float(entry["square_mm"]), "squares": entry.get("squares"),
            "n_corners": n_expected, "column": entry.get("column"),
            "excel_header": entry.get("excel_header"), "calib_session": binding.get("calib_session"),
            "reference": {"pair": ref_pair, "dial_mm": dial_ref},
            "frames": rows_out, "summary": summary, "notes": notes}


def run_gauge_compare(session_dir, binding=None):
    """一次会话的完整千分表对照：绑定的双目结果（失败才兜底）→ 三角化 → 全部内角点位移均值 vs 千分表。"""
    sd = Path(session_dir)
    binding = binding if isinstance(binding, dict) else load_binding()
    entry = find_session(binding, sd.name)
    if not entry:
        raise ValueError("这个会话没有绑定千分表真值：%s" % sd.name)
    res, _cal, meta, q = resolve_tracking(sd, entry, binding)
    gauge = compare_gauge(res, entry, binding)
    gauge["calib_meta"] = meta
    gauge["quality"] = q
    if q.get("grid_spacing_mm") and q.get("grid_rel_dev", 0) > 0.03:
        gauge["notes"].append("重建出的格距 %.3f mm 与名义 %g mm 相差 %.1f%%；位移换算以双目基线为准，本次位移与千分表一致性见上表。" % (q["grid_spacing_mm"], q["grid_nominal_mm"], q["grid_rel_dev"] * 100.0))
    res["gauge"] = gauge
    if isinstance(res.get("calib"), dict):
        prod = meta.get("resolved_from") if meta.get("kind") == "product" else meta.get("base_calib")
        is_prod = str(prod or "").startswith("双目-")
        res["calib"].update({"source_id": ("product:" if is_prod else "session:") + str(prod or ""),
                             "source_kind": "product" if is_prod else "session",
                             "source_name": prod or binding.get("calib_session"),
                             "borrowed": bool(meta.get("kind") != "own"),
                             "resolved_from": meta.get("resolved_from"), "resolved_kind": meta.get("kind"),
                             "intrinsics_from": {"L": meta.get("left_session") or binding.get("calib_session"),
                                                  "R": meta.get("right_session") or binding.get("calib_session")},
                             "pairs_from": meta.get("pair_session") if meta.get("kind") == "product" else meta.get("resolved_from"),
                             "note": meta.get("note")})
    return res
