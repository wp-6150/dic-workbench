# -*- coding: utf-8 -*-
"""页面路由 + favicon + 404 兜底。

页面本身是 app/static/*.html（无构建链）；这里只做"路径 -> 文件"与 404 口径。
"""
from __future__ import annotations

import os

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse, Response

from common import STATIC, _err


def _page(name: str):
    path = os.path.join(STATIC, name)
    if not os.path.exists(path):
        raise _err(404, f"页面缺失：{name}", "请检查地址栏里的路径，或回到总览页重新进入")
    return FileResponse(path, media_type="text/html; charset=utf-8")


def page_index():
    return _page("index.html")


def page_bridge():
    """挠度对比独立页（实验五的工具本体，不用进工作台实验页里找）。"""
    return _page("bridge.html")


def favicon():
    p = os.path.join(STATIC, "favicon.ico")
    if os.path.exists(p):
        return FileResponse(p)
    # 204 不能带 body：JSONResponse 会把 "{}" 两个字节塞进去，h11 直接报错。
    return Response(status_code=204)


async def _404(request: Request, exc):
    """404 兜底：路由没匹配到的走这里；接口自己 raise 的 404（detail 不是 "Not Found"）原样透出。"""
    detail = getattr(exc, "detail", None)
    if detail and detail != "Not Found":
        return JSONResponse({"detail": detail}, status_code=404)
    return JSONResponse({"error": "not found", "path": str(request.url.path)},
                        status_code=404)


def register(app) -> None:
    """把本模块的接口挂到 app 上 —— server.py 里只调用一次。"""
    app.get("/")(page_index)
    app.get("/bridge")(page_bridge)
    app.get("/favicon.ico")(favicon)
    app.exception_handler(404)(_404)
