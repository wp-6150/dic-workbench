# -*- coding: utf-8 -*-
"""页面路由 + favicon + 404 兜底。

页面本身是 app/static/*.html（无构建链）；这里只做"路径 -> 文件"与 404 口径。
"""
from __future__ import annotations

import os

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response

from common import STATIC, _err

# ---------------------------------------------------------------------------
# 页面路由
# ---------------------------------------------------------------------------


def _page(name: str):
    path = os.path.join(STATIC, name)
    if not os.path.exists(path):
        raise _err(404, f"页面缺失：{name}", "请检查地址栏里的路径，或回到总览页重新进入")
    return FileResponse(path, media_type="text/html; charset=utf-8")


def page_index():
    return _page("index.html")


# 页面走单页 hash 路由：/a-flow → /#a-flow，方便分享直达链接
def page_pipeline():
    return RedirectResponse("/#a-flow")


def page_labs():
    return RedirectResponse("/#a-labs")


def page_upload():
    return RedirectResponse("/#upload")


def page_sync():
    return RedirectResponse("/#sync")


def page_terms():
    return RedirectResponse("/#a-terms")


def page_teacher():
    return RedirectResponse("/#teacher")


def favicon():
    p = os.path.join(STATIC, "favicon.ico")
    if os.path.exists(p):
        return FileResponse(p)
    # 204 不能带 body：JSONResponse 会把 "{}" 两个字节塞进去，h11 直接
    # 报 "Too much data for declared Content-Length"（浏览器每次开页面留一条
    # 假 500 栈）。空 Response 才是 204 该有的样子。
    return Response(status_code=204)


async def _404(request: Request, exc):
    """404 兜底。

    **这里曾经是个坑**（迭代17 · P3-3 发现）：按状态码注册的 404 处理器会把
    **接口自己 `raise` 的 404** 一起接走，于是 `_err(404, "实验不存在", "……")`
    写成的人话全被换成一句 `{"error": "not found"}` —— 前端 toast 只能显示
    "HTTP 404"。判据是 `detail`：路由没匹配到时 FastAPI 给的默认 detail 正是
    `"Not Found"`，而人写的 404 一定带着自己的话。前一种走兜底，后一种原样透出。
    """
    detail = getattr(exc, "detail", None)
    if detail and detail != "Not Found":
        return JSONResponse({"detail": detail}, status_code=404)
    return JSONResponse({"error": "not found", "path": str(request.url.path)},
                        status_code=404)


def register(app) -> None:
    """把本模块的接口挂到 app 上 —— server.py 里只调用一次。"""
    app.get("/")(page_index)
    app.get("/pipeline")(page_pipeline)
    app.get("/labs")(page_labs)
    app.get("/upload")(page_upload)
    app.get("/terms")(page_terms)
    app.get("/favicon.ico")(favicon)
    app.exception_handler(404)(_404)
