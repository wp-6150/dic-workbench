# -*- coding: utf-8 -*-
"""轨迹追踪 · 手动输入真值（千分表读数）的保存与对照（与 Excel 绑定文件分开）。

会话没有在 data/traj_gauge_binding.json 里绑定千分表真值时，页面让用户按帧手动填表读数（mm），
存到 data/traj_gauge_manual.json（不动 Excel 生成的绑定文件）。对照口径与绑定真值完全一样：
  真值 = 本帧读数 − 参考帧读数；相机实测 = 全部内角点位移均值（向上为正）；
  差值 = 相机实测 − 真值；相对误差 = |差值| ÷ |真值| × 100%（|真值| < 0.05 mm 不报）。
绑定的真值优先：会话在 traj_gauge_binding.json 里有时，不走这份手动真值。
"""
from __future__ import annotations

import json
import math
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import rt_paths                   # noqa: E402
import traj_core as tc            # noqa: E402
import traj_gauge as tg           # noqa: E402

FILE = "traj_gauge_manual.json"
SCHEMA = "dic-traj-gauge-manual/1"
LABEL = "手动输入真值"
SOURCE = "手动输入真值"
_SPLIT = re.compile(r"[\s,，;；、]+")


def store_path():
    return Path(rt_paths.APP_ROOT) / "data" / FILE


def load_store():
    p = store_path()
    if not p.is_file():
        return {"schema": SCHEMA, "sessions": {}}
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError("手动真值文件读不出来：%s" % exc)
    if not isinstance(j, dict) or not isinstance(j.get("sessions"), dict):
        raise ValueError("手动真值文件格式不对（缺 sessions）")
    return j


def _write_store(store):
    p = store_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(str(tmp), str(p))


def get_record(session_id):
    try:
        ent = (load_store().get("sessions") or {}).get(str(session_id))
    except ValueError:
        return None
    return ent if isinstance(ent, dict) and isinstance(ent.get("values"), list) else None


def list_sessions():
    try:
        store = load_store()
    except ValueError:
        return {}
    out = {}
    for sid, rec in (store.get("sessions") or {}).items():
        if isinstance(rec, dict) and isinstance(rec.get("values"), list):
            out[str(sid)] = {"n_values": len(rec["values"]), "board": rec.get("board"),
                             "saved_at": rec.get("saved_at") or ""}
    return out


def parse_values(text=None, values=None):
    """把页面输入的文本（换行/逗号/空格分隔）或数字数组解析成 float 列表；不合法抛 ValueError。"""
    if isinstance(values, list) and values:
        out = []
        for v in values:
            if isinstance(v, bool):
                raise ValueError("读数不是数字：%r" % (v,))
            try:
                out.append(float(v))
            except (TypeError, ValueError):
                raise ValueError("读数不是数字：%r" % (v,))
    else:
        s = str(text or "").strip()
        if not s:
            raise ValueError("还没填读数：按帧填千分表读数（mm），一行一个")
        out = []
        for tok in (t for t in _SPLIT.split(s) if t):
            try:
                out.append(float(tok))
            except ValueError:
                raise ValueError("读数里有不是数字的内容：%r（只填数字，一行一个，或用逗号/空格隔开）" % (tok,))
    if any(not math.isfinite(x) for x in out):
        raise ValueError("读数里有不是有限数的值（NaN/无穷大）")
    if len(out) < 2:
        raise ValueError("至少要 2 帧读数才能算位移变化（现在只有 %d 个）" % len(out))
    return out


def norm_board(board):
    if not isinstance(board, dict):
        raise ValueError("棋盘格参数不是对象：需要 cols / rows / square_mm")
    try:
        cols = int(round(float(board["cols"])))
        rows = int(round(float(board["rows"])))
        sq = float(board["square_mm"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("棋盘格参数不全：需要内角点列、行、方格边长")
    if cols < 2 or rows < 2 or not (sq > 0) or not math.isfinite(sq):
        raise ValueError("棋盘格参数不合理：内角点列/行至少 2，方格边长要大于 0")
    return {"cols": cols, "rows": rows, "square_mm": sq}


def frame_counts(session_dir):
    """这个会话三种数：双目配成的对数、左图张数、右图张数（只看文件名，不读图）。"""
    d = Path(session_dir)
    cli = tc._cli()
    left = cli.list_images(str(d / "raw" / "left"))
    right = cli.list_images(str(d / "raw" / "right"))
    pairs = cli.build_pairs(left, right, [])[0] if (left and right) else []
    return {"stereo": len(pairs), "L": len(left), "R": len(right)}


def count_for(counts, mode, side="L"):
    if str(mode or "").strip().lower() == "mono":
        return int((counts or {}).get(tc._norm_side(side)) or 0)
    return int((counts or {}).get("stereo") or 0)


def save_record(session_dir, text=None, values=None, board=None, mode="stereo", side="L"):
    sd = Path(session_dir)
    vals = parse_values(text=text, values=values)
    mode = str(mode or "stereo").strip().lower()
    if mode not in ("stereo", "mono"):
        raise ValueError("追踪方式只能是 stereo（双目）或 mono（单相机）")
    side = tc._norm_side(side) if mode == "mono" else None
    bd = norm_board(board) if board is not None else None
    counts = frame_counts(sd)
    n = count_for(counts, mode, side or "L")
    if n <= 0:
        raise ValueError("这个会话没有可用的照片（当前追踪方式一帧也没有），填不了真值")
    if len(vals) != n:
        unit = "帧照片" if mode == "mono" else "对照片"
        raise ValueError("对不上：这个会话有 %d %s，你填了 %d 条读数；请按照片顺序一帧一个（少填/多填都不存）"
                         % (n, unit, len(vals)))
    store = load_store()
    sessions = store.setdefault("sessions", {})
    old = sessions.get(sd.name) if isinstance(sessions.get(sd.name), dict) else {}
    rec = {"session": sd.name, "label": LABEL, "values": vals, "mode": mode,
           "side": side, "board": bd or old.get("board") or None,
           "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    sessions[sd.name] = rec
    _write_store(store)
    return rec


def delete_record(session_id):
    store = load_store()
    sessions = store.get("sessions") or {}
    if str(session_id) in sessions:
        sessions.pop(str(session_id), None)
        store["sessions"] = sessions
        _write_store(store)
        return True
    return False


def board_args(rec, body):
    """棋盘格参数：优先用页面这次填的（body），没有再退回手动真值存档里的。"""
    body = body if isinstance(body, dict) else {}
    bd = rec.get("board") if isinstance(rec.get("board"), dict) else {}
    def pick(key):
        v = body.get(key)
        if v in (None, ""):
            v = bd.get(key)
        return v
    try:
        cols = int(round(float(pick("cols"))))
        rows = int(round(float(pick("rows"))))
        sq = float(pick("square_mm"))
    except (TypeError, ValueError):
        raise ValueError("棋盘格参数不全：先在页面上填好内角点列、行、方格边长")
    if cols < 2 or rows < 2 or not (sq > 0):
        raise ValueError("棋盘格参数不合理：内角点列/行至少 2，方格边长要大于 0")
    return cols, rows, sq


def build_entry(rec, res, cols=None, rows=None, square_mm=None):
    """手动真值记录 + 这次追踪结果的帧 → compare_gauge 认的 entry（按当前照片顺序逐帧对应）。"""
    vals = [float(v) for v in (rec.get("values") or [])]
    frames = res.get("frames") or []
    if len(vals) != len(frames):
        raise ValueError("手动真值的读数有 %d 条，这次追踪有 %d 帧，对不上；请按当前照片顺序重新填"
                         % (len(vals), len(frames)))
    bd = rec.get("board") if isinstance(rec.get("board"), dict) else {}
    c0 = cols if cols not in (None, "") else (bd.get("cols") if bd.get("cols") not in (None, "") else res.get("cols"))
    r0 = rows if rows not in (None, "") else (bd.get("rows") if bd.get("rows") not in (None, "") else res.get("rows"))
    s0 = square_mm if square_mm not in (None, "") else (bd.get("square_mm") if bd.get("square_mm") not in (None, "") else res.get("square_mm"))
    try:
        c, r, sq = int(round(float(c0))), int(round(float(r0))), float(s0)
    except (TypeError, ValueError):
        raise ValueError("棋盘格参数不全：内角点列、行、方格边长都要填")
    if c < 2 or r < 2 or not (sq > 0):
        raise ValueError("棋盘格参数不合理：内角点列/行至少 2，方格边长要大于 0")
    binds = []
    for i, (fr, v) in enumerate(zip(frames, vals)):
        b = {"no": i + 1, "index": fr.get("index", i), "dial": v,
             "file": fr.get("file"), "file_r": fr.get("file_r")}
        if fr.get("pair") is not None:
            b["pair"] = str(fr.get("pair"))
        binds.append(b)
    return {"session": rec.get("session"), "label": LABEL, "cols": c, "rows": r, "square_mm": sq,
            "squares": [c + 1, r + 1], "values": vals, "bindings": binds,
            "source": SOURCE, "column": None, "excel_header": None,
            "note": "真值是手动输入的千分表读数（共 %d 帧，按照片顺序逐帧对应），不是从 Excel 绑定文件读的。" % len(vals)}


def decorate(gauge, res):
    """补上与绑定真值路径同形的标定说明/质量字段，页面卡片底部与质量闸要用。"""
    try:
        gauge["quality"] = tg._quality(res)
    except Exception:
        gauge["quality"] = {}
    cal = res.get("calib") or {}
    if res.get("mode") == "mono":
        src = cal.get("source_session") or res.get("session")
        gauge["calib_meta"] = {"mode": "mono", "kind": "mono", "side": res.get("side"),
                               "source": src, "left_session": src}
        gauge["mode"] = "mono"
    else:
        intr = cal.get("intrinsics_from") or {}
        gauge["calib_meta"] = {"mode": "stereo", "kind": cal.get("source_kind"),
                               "resolved_from": cal.get("source_name"),
                               "left_session": intr.get("L") or cal.get("source_name"),
                               "right_session": intr.get("R") or cal.get("source_name"),
                               "pair_session": cal.get("pairs_from") or cal.get("source_name")}
        gauge["mode"] = "stereo"
    return gauge


_AXES = [("y", -1, "上下 Y（向上为正）"), ("y", 1, "上下 Y（向下为正）"),
         ("x", 1, "左右 X（向右为正）"), ("x", -1, "左右 X（向左为正）"),
         ("z", 1, "深度 Z（+ΔZ 为正）"), ("z", -1, "深度 Z（-ΔZ 为正）")]
_IDX = {"x": 0, "y": 1, "z": 2}


def align_axis(res, gauge):
    """手动真值不知道千分表对着哪个方向：从 6 个方向里挑与表读数变化最吻合的，默认先试竖向向上
    （与绑定千分值的口径一致）。把每帧「相机实测」改成沿该方向的位移均值，并重算差值/相对误差/汇总。"""
    frames = res.get("frames") or []
    rows = gauge.get("frames") or []
    ref_i = int(res.get("reference_index") or 0)
    if not (0 <= ref_i < len(frames)):
        return gauge
    X0 = np.asarray(frames[ref_i].get("coords_mm") or [], dtype=float)
    if X0.size == 0:
        return gauge
    Ds = []
    for i, r in enumerate(rows):
        f = frames[i] if i < len(frames) else None
        if r.get("ok") and f and f.get("ok") and f.get("coords_mm"):
            Ds.append((i, np.asarray(f["coords_mm"], dtype=float) - X0))
    if not Ds:
        return gauge
    best = None
    for key, sign, label in _AXES:
        idx = _IDX[key]
        errs = []
        for i, D in Ds:
            dd = rows[i].get("dial_disp_mm")
            if dd is None:
                continue
            errs.append(float((D[:, idx] * sign).mean() - dd))
        if not errs:
            continue
        rms = math.sqrt(sum(e * e for e in errs) / len(errs))
        if best is None or rms < best[0] - 1e-12:
            best = (rms, key, sign, label)
    if best is None:
        return gauge
    _rms, key, sign, label = best
    idx = _IDX[key]
    ref_no = ref_i + 1
    for i, D in Ds:
        r = rows[i]
        v = D[:, idx] * sign
        cam = float(v.mean())
        dd = r.get("dial_disp_mm")
        r["cam_disp_up_mm"] = round(cam, 4)
        r["corner_spread_mm"] = round(float(v.max() - v.min()), 4)
        if dd is not None:
            diff = cam - float(dd)
            r["diff_mm"] = round(diff, 4)
            rel = (abs(diff) / abs(float(dd)) * 100.0) if abs(float(dd)) >= tg.MIN_REL_DISP_MM else None
            r["rel_pct"] = None if rel is None else round(rel, 2)
    ok_rows = [r for r in rows if r.get("ok")]
    cmp_rows = [r for r in ok_rows if r.get("no") != ref_no]
    diffs = [float(r["diff_mm"]) for r in cmp_rows if r.get("diff_mm") is not None]
    rels = [float(r["rel_pct"]) for r in cmp_rows if r.get("rel_pct") is not None]
    spreads = [float(r["corner_spread_mm"]) for r in ok_rows if r.get("corner_spread_mm") is not None]
    gauge["summary"] = {
        "n_frames": len(rows), "n_ok": len(ok_rows), "n_compared": len(cmp_rows),
        "max_abs_diff_mm": round(max([abs(x) for x in diffs], default=0.0), 4),
        "mean_abs_diff_mm": round(float(np.mean([abs(x) for x in diffs])) if diffs else 0.0, 4),
        "rms_diff_mm": round(float(np.sqrt(np.mean(np.square(diffs)))) if diffs else 0.0, 4),
        "mean_rel_pct": round(float(np.mean(rels)) if rels else 0.0, 2),
        "max_rel_pct": round(max(rels) if rels else 0.0, 2),
        "max_corner_spread_mm": round(max(spreads) if spreads else 0.0, 4),
    }
    gauge["cam_axis"] = {"key": key, "sign": sign, "label": label}
    notes = gauge.get("notes") or []
    for n in range(len(notes)):
        if "与千分表同向的竖向分量" in notes[n]:
            notes[n] = ("相机实测 = 全部内角点的位移均值（相对参考帧的位移向量取平均），沿千分表方向取分量："
                        + label + "（自动从 6 个方向里挑与表读数变化最吻合的；默认先试竖向向上）。")
            break
    if not (key == "y" and sign == -1):
        notes.append("这次自动识别出的千分表方向是「%s」，不是竖向（-ΔY）。" % label)
    if gauge["summary"]["max_corner_spread_mm"] > 0.1 and not any("角点间最大差" in n for n in notes):
        notes.append("本组各内角点在千分表方向上的位移并不完全一致（角点间最大差 %.3f mm），说明标定板在移动时有转动/倾斜；全部内角点均值与千分表单点读数之间的差包含这部分转动贡献。"
                     % gauge["summary"]["max_corner_spread_mm"])
    gauge["notes"] = notes
    return gauge


def compare(res, rec, cols=None, rows=None, square_mm=None):
    entry = build_entry(rec, res, cols=cols, rows=rows, square_mm=square_mm)
    g = tg.compare_gauge(res, entry, {"source": SOURCE})
    g = align_axis(res, g)
    g["manual"] = True
    decorate(g, res)
    return g


def run_manual_tracking(session_dir, rec, body):
    """按页面选的追踪方式/标定来源跑一次追踪，再把手动真值对照挂到 res["gauge"] 上。"""
    import process_api as pa      # noqa: E402
    import traj_api as ti         # noqa: E402  复用它的标定来源解析（同一把尺子）
    import traj_stereo as ts      # noqa: E402

    d = Path(session_dir)
    body = body if isinstance(body, dict) else {}
    mode = str(body.get("mode") or "stereo").strip().lower()
    if mode in ("双目", "立体", "both"):
        mode = "stereo"
    if mode in ("单目", "single"):
        mode = "mono"
    if mode not in ("stereo", "mono"):
        raise ValueError("追踪方式只能是 stereo（双目）或 mono（单相机）")
    cols, rows, sq = board_args(rec, body)
    if mode == "stereo":
        cal, meta = ti._resolve_stereo_calib(body.get("stereo_id"), d)
        res = ts.run_stereo_tracking(d, cols, rows, sq, calib=cal, max_frames=body.get("max_frames"))
        org = ti._calib_origin(cal)
        res["calib"].update({"source_id": meta["source_id"], "source_kind": meta["kind"],
                             "source_name": meta["name"], "borrowed": meta["name"] != d.name,
                             "intrinsics_from": org["intrinsics_from"], "pairs_from": org["pairs_from"]})
    else:
        side = tc._norm_side(body.get("side") or "L")
        calib_session = str(body.get("calib_session") or "").strip()
        cal = None
        if calib_session:
            try:
                dcal = pa._session_dir(calib_session)
                cal = tc.load_calib(dcal)
            except ValueError as exc:
                raise ValueError("标定来源用不了：%s" % exc)
        res = tc.run_tracking(d, side, cols, rows, sq, calib=cal, max_frames=body.get("max_frames"),
                              calib_from_other=bool(calib_session and calib_session != d.name))
        if isinstance(res.get("calib"), dict):
            res["calib"]["source_session"] = calib_session or d.name
            res["calib"]["borrowed"] = bool(calib_session and calib_session != d.name)
    res["gauge"] = compare(res, rec, cols, rows, sq)
    return res
