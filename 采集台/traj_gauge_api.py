# -*- coding: utf-8 -*-
"""轨迹追踪页 · 千分表真值对照接口（Blueprint traj_gauge_api）。

与 traj_api.py 分开：traj_api.py 已经贴到 20 KB 上限，独立蓝图把「千分表真值」这条路单独挂在采样台上。
路由：GET /trajectory-gauge.js、GET /trajectory-manual.js、
      GET /api/traj/gauge/sessions、GET /api/traj/gauge?session=、
      POST /api/traj/gauge/run {session}（返回与 /api/traj/run 同形的追踪结果 + gauge 字段）、
      GET/POST/DELETE /api/traj/gauge/manual（会话没绑定真值时，手动输入千分表读数）、
      POST /api/process/promote-synth（合成双目完成后记为配对会话自己的标定；放这里是为了不动已贴上限的 process_api.py）。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from flask import Blueprint, Response, jsonify, request

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import pair_capture_v8 as cap_core  # noqa: E402
import process_api as pa             # noqa: E402
import traj_board                     # noqa: E402
import traj_cache                     # noqa: E402  上次结果缓存（再进页面不用重算）
import traj_calib                     # noqa: E402
import traj_gauge                     # noqa: E402
import traj_manual                    # noqa: E402  手动输入真值（未绑定会话）
import stereo_assign                   # noqa: E402  四个双目会话按时间分配
import traj_plan                      # noqa: E402

bp = Blueprint("traj_gauge_api", __name__)
PAGE_JS = (HERE / "traj_gauge.js").resolve()
MANUAL_JS = (HERE / "traj_manual.js").resolve()


@bp.get("/trajectory-gauge.js")
def trajectory_gauge_js():
    if not PAGE_JS.is_file():
        return Response("", mimetype="application/javascript")
    return Response(PAGE_JS.read_text(encoding="utf-8"), mimetype="application/javascript; charset=utf-8")


@bp.get("/trajectory-manual.js")
def trajectory_manual_js():
    if not MANUAL_JS.is_file():
        return Response("", mimetype="application/javascript")
    return Response(MANUAL_JS.read_text(encoding="utf-8"), mimetype="application/javascript; charset=utf-8")


@bp.get("/api/traj/gauge/sessions")
def api_gauge_sessions():
    try:
        b = traj_gauge.load_binding()
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    root = Path(pa.DATA_ROOT)
    out = {}
    for sid, ent in (b.get("sessions") or {}).items():
        if isinstance(ent, dict) and (root / str(sid) / "raw").is_dir():
            out[str(sid)] = traj_gauge.public_summary(ent)
    return jsonify({"ok": True, "source": b.get("source") or "", "sessions": out,
                    "manual": traj_manual.list_sessions()})


@bp.get("/api/traj/gauge/manual")
def api_manual_get():
    """这个会话有没有存过手动真值（千分表读数）；带照片帧数，页面用来提示要填几条。"""
    sid = (request.args.get("session") or "").strip()
    if not sid:
        return jsonify({"ok": True, "available": False, "session": "", "values": [], "board": None,
                        "frames": None})
    try:
        d = pa._session_dir(sid)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    try:
        rec = traj_manual.get_record(d.name)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    try:
        counts = traj_manual.frame_counts(d)
    except Exception:
        counts = None
    if not rec:
        return jsonify({"ok": True, "available": False, "session": d.name, "values": [],
                        "board": None, "saved_at": "", "frames": counts})
    return jsonify({"ok": True, "available": True, "session": d.name,
                    "values": rec.get("values") or [], "board": rec.get("board"),
                    "saved_at": rec.get("saved_at") or "", "mode": rec.get("mode"),
                    "side": rec.get("side"), "frames": counts})


@bp.post("/api/traj/gauge/manual")
def api_manual_save():
    """保存手动输入的真值：{session, text 或 values, board:{cols,rows,square_mm}, mode, side}。"""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"ok": False, "error": "请求内容不是 JSON 对象，需要 {session, text/values, board}"}), 400
    session = str(body.get("session") or "").strip()
    try:
        d = pa._session_dir(session)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    try:
        if traj_gauge.find_session(traj_gauge.load_binding(), d.name):
            return jsonify({"ok": False, "error": "这个会话已经绑定了千分表真值（data/traj_gauge_binding.json），不需要手动填"}), 400
    except ValueError:
        pass
    try:
        rec = traj_manual.save_record(d, text=body.get("text"), values=body.get("values"),
                                      board=body.get("board"), mode=body.get("mode") or "stereo",
                                      side=body.get("side") or "L")
        counts = traj_manual.frame_counts(d)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "session": d.name, "values": rec["values"], "board": rec.get("board"),
                    "saved_at": rec.get("saved_at") or "", "frames": counts})


@bp.delete("/api/traj/gauge/manual")
def api_manual_delete():
    session = (request.args.get("session") or "").strip()
    try:
        d = pa._session_dir(session)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    try:
        traj_manual.delete_record(d.name)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "session": d.name, "deleted": True})


@bp.get("/api/traj/gauge")
def api_gauge_info():
    sid = (request.args.get("session") or "").strip()
    try:
        b = traj_gauge.load_binding()
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    ent = traj_gauge.find_session(b, sid)
    cinfo = traj_calib.calib_for_session(sid, b)
    if not ent:
        return jsonify({"ok": True, "available": False, "session": sid, "calib": cinfo})
    return jsonify({"ok": True, "available": True, "session": sid,
                    "binding": traj_gauge.public_summary(ent),
                    "source": b.get("source") or "",
                    "calib_session": b.get("calib_session") or "",
                    "calib": cinfo,
                    "corrections": b.get("corrections") or []})


@bp.get("/api/traj/gauge/calib")
def api_gauge_calib():
    """某会话绑定的标定来源（左目内参 / 右目内参 / 配对照片 / 最新合成双目结果）。"""
    sid = (request.args.get("session") or "").strip()
    try:
        b = traj_gauge.load_binding()
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    c = traj_calib.calib_for_session(sid, b)
    return jsonify({"ok": True, "session": sid, "available": bool(c.get("available")),
                    "recipe": c.get("recipe"), "product": c.get("product"),
                    "product_id": c.get("product_id"), "baseline_mm": c.get("baseline_mm"),
                    "rms_px": c.get("rms_px"), "calib": c})


@bp.post("/api/traj/gauge/run")
def api_gauge_run():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"ok": False, "error": "请求内容不是 JSON 对象，需要 {session}"}), 400
    session = str(body.get("session") or "").strip()
    if not session:
        return jsonify({"ok": False, "error": "先选一个会话"}), 400
    try:
        d = pa._session_dir(session)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    hit = traj_cache.hit(d, body)          # 参数与会话没变：直接回上次落盘的结果
    if hit is not None:
        return jsonify(hit)
    try:
        binding = traj_gauge.load_binding()
        ent = traj_gauge.find_session(binding, session)
        if ent:
            res = traj_gauge.run_gauge_compare(d, binding)
        else:
            rec = None
            tv = body.get("truth_values")
            if isinstance(tv, list) and tv:
                rec = {"session": d.name, "label": traj_manual.LABEL, "values": traj_manual.parse_values(values=tv)}
            if rec is None:
                rec = traj_manual.get_record(d.name)
            if rec is None:
                raise ValueError("这个会话没有绑定千分表真值，也没有手动输入真值：先在「手动输入真值」里填读数并保存")
            res = traj_manual.run_manual_tracking(d, rec, body)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"ok": False, "error": "千分表对照过程中出错：%s: %s" % (type(exc).__name__, exc)}), 500
    try:
        traj_plan.attach(res, d)
        traj_board.attach(res)
    except Exception:
        pass
    res["sync_budget_ms"] = float(cap_core.PROFILE.sync_budget_ms)
    traj_cache.remember(d, body, res)
    return jsonify(res)


def _promote_synth_check(session, out):
    """校验「合成双目」的产物目录与配对会话：产物必须在 产物/双目-* 下，且就是这个会话的照片解的。"""
    root = Path(pa.OUT_BASE).resolve()
    out_s = str(out or "").strip()
    if not out_s:
        raise ValueError("缺少合成双目结果的位置（out）")
    p = Path(out_s)
    if not p.is_absolute():
        p = root / p
    p = p.resolve()
    if p.parent != root or not p.is_dir() or "双目" not in p.name:
        raise ValueError("合成双目结果只能是 产物/双目-* 下的目录：%s" % out_s)
    cp = p / "calibration.json"
    if not cp.is_file():
        raise ValueError("这个合成双目结果里没有 calibration.json：%s" % p.name)
    try:
        cal = json.loads(cp.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError("合成双目结果读不出来：%s" % exc)
    if not isinstance(cal, dict) or not isinstance(cal.get("stereo"), dict):
        raise ValueError("这份结果不是双目结果（缺 stereo）：%s" % p.name)
    q = cal.get("quality") or {}
    src = cal.get("source") or {}
    pair = str(q.get("pairs_from") or "")
    srcsess = Path(str(src.get("session") or "")).name
    if session not in (pair, srcsess):
        raise ValueError("这份合成双目结果不是用这个会话的照片解的（配对会话 %s）：%s"
                         % (pair or srcsess or "不明", session))
    return p, cal


@bp.post("/api/process/promote-synth")
def api_promote_synth():
    """合成双目完成 = 这次配对会话的双目标定完成了：会话自己还没有标定结果时，把它记成会话的标定。
    有了 <会话>/calib/calibration.json，处理页的卡片「已标定」、刷新后重看结果、轨迹入口，
    以及轨迹页的「已标定」与棋盘格默认值都会自然认它；已有自己的标定不覆盖。"""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"ok": False, "error": "请求内容不是 JSON 对象，需要 {session, out}"}), 400
    session = str(body.get("session") or "").strip()
    try:
        d = pa._session_dir(session)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    try:
        p, cal = _promote_synth_check(d.name, body.get("out"))
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    target = d / "calib" / "calibration.json"
    if target.exists():
        return jsonify({"ok": True, "session": d.name, "wrote": False, "out": str(p),
                        "reason": "这个会话已经有自己的标定结果，没有覆盖；合成双目结果仍可在轨迹页「双目标定来源」里选"})
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(cal, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(str(tmp), str(target))
    except OSError as exc:
        return jsonify({"ok": False, "error": "标定结果写不进会话目录：%s" % exc}), 500
    return jsonify({"ok": True, "session": d.name, "wrote": True, "path": str(target), "out": str(p),
                    "reason": "已记为这个会话自己的标定"})


@bp.get("/api/stereo/assignments")
def api_stereo_assignments():
    """四个双目会话与「其他会话用哪场双目标定」的时间分配表。"""
    d = stereo_assign.load()
    return jsonify({"ok": True, "rule": d.get("rule") or "", "sources": d.get("sources") or [],
                    "assignments": stereo_assign.effective_assignments(),
                    "choices": stereo_assign.choices_all()})
