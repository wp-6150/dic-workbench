# -*- coding: utf-8 -*-
"""API · 实验五：挠度对比（/api/bridge/*）。

· GET  /api/bridge/sessions  列出可用的照片会话与可用的双目标定来源
· POST /api/bridge/analyze   逐级三角化 + 与百分表读数比较（计算在 bridge_core.py）
· POST /api/bridge/export    把算好的逐级对照导出 Excel（.xlsx，写出在 xlsx_min.py）
· POST /api/bridge/truth     上传真值表 Excel（base64），解析成逐块逐会话的读数（解析在 bridge_truth.py）
"""
from __future__ import annotations

import base64
import binascii
from urllib.parse import quote

from fastapi import Response
from fastapi.concurrency import run_in_threadpool

from common import _err
import bridge_binding
import bridge_cache
import bridge_core as core
import bridge_export
import bridge_truth

TRUTH_MAX_BYTES = 5 * 1024 * 1024   # 真值表上传上限：解码后 5 MB


async def api_bridge_sessions():
    try:
        return await run_in_threadpool(core.list_sessions)
    except Exception as exc:
        raise _err(500, "照片会话列表读不出来：%s" % exc, "确认 数据/runs 目录还在，然后重启工作台再试")


async def api_bridge_analyze(payload: dict):
    """POST /api/bridge/analyze：逐级算挠度对比。

    同一份表单（sig 相同）算过就落盘，下次同参数直接回上次结果（cached=true），不用重算。
    页面再次进入时用 {session, sig, peek:true} 问一句有没有上次结果（不触发计算）。
    """
    p = payload if isinstance(payload, dict) else {}
    session = str(p.get("session") or "").strip()
    sig = str(p.get("sig") or "").strip()
    if p.get("peek"):
        hit = bridge_cache.load(session, sig) if (session and sig) else None
        if not hit:
            return {"ok": True, "cached": False}
        return {"ok": True, "cached": True, "saved_at": hit.get("saved_at") or "", "result": hit.get("result")}
    if sig and session and not p.get("fresh"):
        hit = bridge_cache.load(session, sig)
        if hit:
            res = dict(hit["result"])
            res["cached"] = True
            res["saved_at"] = hit.get("saved_at") or ""
            return res
    try:
        res = await run_in_threadpool(core.analyze_request, p)
        if sig and session:
            bridge_cache.save(session, sig, res)
            res["cached"] = False
        return res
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


def _truth_bytes(payload: dict) -> bytes:
    """从请求里取出 base64 的 Excel 内容并解码（允许带 data:...;base64, 前缀），超过 5 MB 拒绝。"""
    raw = payload.get("data_base64")
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("请求里没带 Excel 文件内容（data_base64 为空）")
    s = raw.strip()
    if s[:5].lower() == "data:":
        comma = s.find(",")
        if comma < 0:
            raise ValueError("data: 前缀后面缺少逗号，base64 内容读不出来")
        s = s[comma + 1:]
    s = "".join(s.split())
    if not s:
        raise ValueError("请求里没带 Excel 文件内容（data_base64 为空）")
    s += "=" * (-len(s) % 4)
    try:
        data = base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("Excel 文件的 base64 解不开，确认选的是原始文件")
    if len(data) > TRUTH_MAX_BYTES:
        raise ValueError("Excel 文件太大了（%d 字节），最多 5 MB" % len(data))
    if not data:
        raise ValueError("Excel 文件内容解出来是空的")
    return data


async def api_bridge_truth(payload: dict):
    try:
        payload = payload or {}
        data = _truth_bytes(payload)
        res = await run_in_threadpool(bridge_truth.parse_truth_xlsx, data)
    except ValueError as exc:
        raise _err(400, "真值表没读出来", str(exc))
    except Exception as exc:
        raise _err(500, "真值表没读出来：%s" % exc, "确认上传的是实验五的真值表（.xlsx）；仍不行就重启工作台")
    name = payload.get("name")
    res["name"] = name if isinstance(name, str) else ""
    return res



async def api_bridge_truth_binding():
    """GET /api/bridge/truth_binding：读固定的「真值 ↔ 照片」配对表（没有就返回空表）。"""
    try:
        return await run_in_threadpool(bridge_binding.load_binding)
    except Exception as exc:
        raise _err(500, "固定配对读不出来：%s" % exc, "确认 data/bridge_truth_binding.json 没坏；删掉它再导入一次真值表即可")


async def api_bridge_truth_binding_save(payload: dict):
    """POST /api/bridge/truth_binding：把刚导入的真值表按现存照片顺序固定成配对并存盘。"""
    try:
        payload = payload or {}
        blocks = payload.get("blocks")
        if not isinstance(blocks, list) or not blocks:
            raise ValueError("请求里没带真值表的 blocks（先导入真值 Excel）")
        res = await run_in_threadpool(bridge_binding.build_binding, blocks, str(payload.get("name") or ""))
        await run_in_threadpool(bridge_binding.save_binding, res)
        return res
    except ValueError as exc:
        raise _err(400, "固定配对没存成", str(exc))
    except Exception as exc:
        raise _err(500, "固定配对没存成：%s" % exc, "确认 数据/runs 目录还在，再试一次")


def register(app) -> None:
    app.get("/api/bridge/sessions")(api_bridge_sessions)
    app.post("/api/bridge/analyze")(api_bridge_analyze)
    app.post("/api/bridge/export")(api_bridge_export)
    app.post("/api/bridge/truth")(api_bridge_truth)
    app.get("/api/bridge/truth_binding")(api_bridge_truth_binding)
    app.post("/api/bridge/truth_binding")(api_bridge_truth_binding_save)
