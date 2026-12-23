# -*- coding: utf-8 -*-
"""实验五 · 挠度对比的计算核心（不碰 HTTP、不写盘）：
拿采集台已有的一套双目标定参数，把试验会话里左右成对的棋盘格照片三角化成毫米（mm），
每一级取「所有角点位移的平均」当相机挠度，再与手填的百分表 / 千分表读数比较。

约定与采集台 traj_stereo 同一条：相机系 X 向右、Y 向下（向下为正）、Z 朝景物；
外参 X_right = R·X_left + T；一切位移都相对「0 点（空载）」那一级。
角点检测、同名匹配与三角化全部复用 采集台/traj_stereo.run_stereo_tracking（同一条规矩只留一个出处）。
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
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
    sessions, calibs = [], []
    if not root.is_dir():
        return {"ok": True, "sessions": sessions, "calibs": calibs}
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
        st = j.get("stereo") if isinstance(j, dict) else None
        if not (isinstance(mono, dict) and isinstance(st, dict)):
            continue
        if not (isinstance(mono.get("L"), dict) and isinstance(mono.get("R"), dict)):
            continue
        if not (st.get("R") is not None and (st.get("T_mm") is not None or st.get("T") is not None)):
            continue
        bd = j.get("board") if isinstance(j.get("board"), dict) else {}
        calibs.append({
            "id": d.name, "cols": _int(bd.get("cols")), "rows": _int(bd.get("rows")),
            "square_mm": _num(bd.get("square_mm")),
            "baseline_mm": round(_num(st.get("baseline_mm")), 3),
            "rms_px": round(_num(st.get("rms_px")), 4),
            "created_at": str(j.get("created_at") or ""),
        })
    return {"ok": True, "sessions": sessions, "calibs": calibs}


def analyze(session_dir, calib, cols, rows, square_mm, rows_in=None, ref_pair=None, dial_dir=1):
    """对一次会话做逐级挠度换算并与表读数比较。session_dir 是目录；calib 是 calibration.json 的内容。"""
    tc, ts = _modules()
    cols, rows, square_mm = tc.norm_board_args(cols, rows, square_mm)
    if dial_dir not in (1, -1):
        raise ValueError("表的方向只能是 1（向下挠读数变大）或 -1（向下挠读数变小）")
    res = ts.run_stereo_tracking(str(session_dir), cols, rows, square_mm, calib=calib)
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
            if abs(dd) > 1e-9:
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
    st = calib.get("stereo") if isinstance(calib, dict) else {}
    st = st if isinstance(st, dict) else {}
    return {"ok": True, "cols": cols, "rows": rows, "square_mm": square_mm, "n_corners": cols * rows,
            "reference": {"pair": ref, "index": fr_ref.get("index"), "dial_mm": dial_ref},
            "calib": {"baseline_mm": round(_num(st.get("baseline_mm")), 3),
                      "rms_px": round(_num(st.get("rms_px")), 4)},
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
    try:
        dd = float(p.get("dial_dir", 1))
    except (TypeError, ValueError):
        dd = 1.0
    res = analyze(d, calib, board.get("cols"), board.get("rows"), board.get("square_mm"),
                  rows_in=p.get("rows"), ref_pair=p.get("ref_pair"), dial_dir=(-1 if dd < 0 else 1))
    res["session"] = session
    res["calib_session"] = calib_session
    return res


def export_xlsx(result):
    """把算好的结果做成 Excel（两张表：逐级对照 / 说明）。返回 (字节, 文件名)。"""
    if not isinstance(result, dict) or not isinstance(result.get("stages"), list) or not result["stages"]:
        raise ValueError("还没有算好的结果，先点「计算对比」再导出")
    import xlsx_min
    head = ["序号", "照片", "阶段", "荷载", "表读数(mm)", "表位移(mm)", "相机挠度(mm)",
            "水平位移(mm)", "前后位移(mm)", "角点离散(mm)", "立体重投影(px)", "差值(mm)",
            "相对误差(%)", "状态"]

    def nz(v):
        return "" if v is None else v

    rows = [head]
    for r in result["stages"]:
        rows.append([r.get("no"), r.get("pair"), r.get("phase_label") or "",
                     nz(r.get("load")), nz(r.get("dial_mm")), nz(r.get("dial_disp_mm")),
                     nz(r.get("cam_down_mm")), nz(r.get("cam_right_mm")), nz(r.get("cam_depth_mm")),
                     nz(r.get("cam_spread_mm")), nz(r.get("reproj_rms_px")), nz(r.get("diff_mm")),
                     nz(r.get("rel_pct")), "正常" if r.get("ok") else (r.get("why") or "")])
    ref = result.get("reference") or {}
    cal = result.get("calib") or {}
    s = result.get("summary") or {}
    notes = [["项目", "内容"],
             ["试验会话", str(result.get("session") or "")],
             ["标定来源", str(result.get("calib_session") or "")],
             ["双目标定基线(mm)", cal.get("baseline_mm")],
             ["双目标定重投影RMS(px)", cal.get("rms_px")],
             ["棋盘格内角点", "%s × %s" % (result.get("cols"), result.get("rows"))],
             ["格子边长(mm)", result.get("square_mm")],
             ["0 点（空载）", str(ref.get("pair") or "")],
             ["0 点表读数(mm)", ref.get("dial_mm") if ref.get("dial_mm") is not None else "没填"],
             ["表的方向", "向下挠读数变大" if s.get("dial_dir", 1) > 0 else "向下挠读数变小"],
             ["参与对比级数", s.get("n_compared")],
             ["相机最大挠度(mm)", s.get("max_cam_down_mm")],
             ["最大绝对差值(mm)", s.get("max_abs_diff_mm")],
             ["差值均方根RMS(mm)", s.get("rms_diff_mm")],
             ["最大相对误差(%)", s.get("max_rel_pct")],
             ["算法", "每级把左右照片的棋盘格内角点三角化成左相机系三维坐标(mm)，位移 = 该级 − 0 点；"
                      "相机挠度 = 所有角点竖向（Y，向下为正）位移的平均；差值 = 相机挠度 − 表位移；"
                      "相对误差 = |差值| ÷ |表位移| × 100%"],
             ["导出时间", time.strftime("%Y-%m-%d %H:%M:%S")]]
    data = xlsx_min.build_xlsx([
        {"name": "逐级对照", "rows": rows,
         "widths": [6, 10, 8, 9, 11, 11, 12, 11, 11, 12, 13, 10, 11, 34]},
        {"name": "说明", "rows": notes, "widths": [22, 96]},
    ])
    fname = "挠度对比_%s.xlsx" % (result.get("session") or time.strftime("%Y%m%d-%H%M%S"))
    return data, fname
