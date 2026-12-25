# -*- coding: utf-8 -*-
"""轨迹追踪页 · 上次结果查询接口（Blueprint traj_last_api）。

GET /api/traj/last?session=xxx → {ok, available, key, saved_at, result}
页面再次进入时拿它自动恢复上次结果（参数与会话指纹都对得上才认）。
单独一个蓝图：traj_api.py 已经贴到 20 KB 上限，缓存逻辑在 traj_cache.py。
"""
from __future__ import annotations

import sys
from pathlib import Path

from flask import Blueprint, jsonify, request

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from flask import Response

import process_api as pa   # noqa: E402
import traj_cache          # noqa: E402

bp = Blueprint("traj_last_api", __name__)
EXTRA_JS = (HERE / "traj_extra.js").resolve()


@bp.get("/trajectory-extra.js")
def trajectory_extra_js():
    """序号连续 + 会话记忆 + 上次结果恢复 + run（从 traj_page.js 拆出的脚本）。"""
    if not EXTRA_JS.is_file():
        return Response("", mimetype="application/javascript")
    return Response(EXTRA_JS.read_text(encoding="utf-8"), mimetype="application/javascript; charset=utf-8")


@bp.get("/api/traj/last")
def api_last():
    session = (request.args.get("session") or "").strip()
    try:
        d = pa._session_dir(session)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    hit = traj_cache.load(d.name, None, traj_cache.session_stamp(d))
    if not hit:
        return jsonify({"ok": True, "available": False})
    return jsonify({"ok": True, "available": True, "key": hit.get("key") or "",
                    "saved_at": hit.get("saved_at") or "", "result": hit.get("result")})
