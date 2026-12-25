# -*- coding: utf-8 -*-
"""轨迹追踪页 · 千分表真值对照接口（Blueprint traj_gauge_api）。

与 traj_api.py 分开：traj_api.py 已经贴到 20 KB 上限，独立蓝图把「千分表真值」这条路单独挂在采样台上。
路由：GET /trajectory-gauge.js、GET /api/traj/gauge/sessions、GET /api/traj/gauge?session=、
      POST /api/traj/gauge/run {session}（返回与 /api/traj/run 同形的追踪结果 + gauge 字段）。
"""
from __future__ import annotations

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
import traj_plan                      # noqa: E402

bp = Blueprint("traj_gauge_api", __name__)
PAGE_JS = (HERE / "traj_gauge.js").resolve()


@bp.get("/trajectory-gauge.js")
def trajectory_gauge_js():
    if not PAGE_JS.is_file():
        return Response("", mimetype="application/javascript")
    return Response(PAGE_JS.read_text(encoding="utf-8"), mimetype="application/javascript; charset=utf-8")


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
    return jsonify({"ok": True, "source": b.get("source") or "", "sessions": out})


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
        return jsonify({"ok": False, "error": "先选一个绑定了千分表真值的会话"}), 400
    try:
        d = pa._session_dir(session)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    hit = traj_cache.hit(d, body)          # 参数与会话没变：直接回上次落盘的结果
    if hit is not None:
        return jsonify(hit)
    try:
        res = traj_gauge.run_gauge_compare(d)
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