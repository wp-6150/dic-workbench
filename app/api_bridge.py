# -*- coding: utf-8 -*-
"""API · 实验五：挠度对比（/api/bridge/*）。

· GET  /api/bridge/sessions  列出可用的照片会话与可用的双目标定来源
· POST /api/bridge/analyze   逐级三角化 + 与百分表读数比较（计算在 bridge_core.py）
· POST /api/bridge/export    把算好的逐级对照导出 Excel（.xlsx，写出在 xlsx_min.py）
"""
from __future__ import annotations

from urllib.parse import quote

from fastapi import Response
from fastapi.concurrency import run_in_threadpool

from common import _err
import bridge_core as core
import bridge_export


async def api_bridge_sessions():
    try:
        return await run_in_threadpool(core.list_sessions)
    except Exception as exc:
        raise _err(500, "照片会话列表读不出来：%s" % exc, "确认 数据/runs 目录还在，然后重启工作台再试")


async def api_bridge_analyze(payload: dict):
    try:
        return await run_in_threadpool(core.analyze_request, payload or {})
    except ValueError as exc:
        raise _err(400, "挠度对比没算成", str(exc))
    except Exception as exc:
        raise _err(500, "挠度对比计算出错：%s" % exc, "先确认标定来源选的是双目已标定的会话；仍不行就重启工作台")


async def api_bridge_export(payload: dict):
    try:
        data, fname = await run_in_threadpool(bridge_export.export_xlsx, payload or {})
    except ValueError as exc:
        raise _err(400, "导出没做成", str(exc))
    except Exception as exc:
        raise _err(500, "导出没做成：%s" % exc, "重新点一次「计算对比」再导出")
    headers = {"Content-Disposition": "attachment; filename=\"bridge.xlsx\"; filename*=UTF-8''%s" % quote(fname)}
    return Response(content=data,
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers=headers)


def register(app) -> None:
    app.get("/api/bridge/sessions")(api_bridge_sessions)
    app.post("/api/bridge/analyze")(api_bridge_analyze)
    app.post("/api/bridge/export")(api_bridge_export)
