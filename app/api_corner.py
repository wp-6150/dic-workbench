# -*- coding: utf-8 -*-
"""API · 棋盘格角点识别（/api/corner/run）：只检出内角点 + 亚像素坐标 + 每张检出率。

只读图片并在内存中计算，不写磁盘、不碰数据库；结果由前端写入「实验一」的记录。
跨帧跟踪、位移与毫米换算归实验四（轨迹追踪），这里不做。
"""
from __future__ import annotations

import os

from fastapi import File, Form, UploadFile
from fastapi.concurrency import run_in_threadpool

from common import _err
import corner_core as core


def _form_int(value, field: str, lo: int, hi: int) -> int:
    text = "" if value is None else str(value).strip()
    try:
        iv = int(text)
    except (TypeError, ValueError):
        raise _err(400, "%s 需为整数（收到 %s）" % (field, text[:20] or "空"),
                   "请填写 %d–%d 之间的整数" % (lo, hi))
    if not lo <= iv <= hi:
        raise _err(400, "%s 超出范围（收到 %s）" % (field, text[:20]),
                   "请填写 %d–%d 之间的整数" % (lo, hi))
    return iv


def _bool(value) -> bool:
    return str(value or "").strip().lower() in ("1", "true", "yes", "on", "是")


async def api_corner_run(
    images: list[UploadFile] | None = File(None),
    files: list[UploadFile] | None = File(None),
    cols: str = Form(""),
    rows: str = Form(""),
    use_clahe: str = Form("false"),
    detector: str = Form("auto"),
):
    uploaded = list(images or []) + list(files or [])
    if not uploaded:
        raise _err(400, "没有收到图片", "先选择一张或多张棋盘格图片，再点开始分析")
    if len(uploaded) > core.MAX_IMAGES:
        raise _err(400, "图片太多（%d 张）" % len(uploaded),
                   "一次最多 %d 张，请分批分析" % core.MAX_IMAGES)
    cols_i = _form_int(cols, "棋盘格内角点列数 cols", 2, 40)
    rows_i = _form_int(rows, "棋盘格内角点行数 rows", 2, 40)
    det = str(detector or "auto").strip().lower()
    if det not in ("auto", "classic", "sb"):
        det = "auto"
    items, total = [], 0
    for f in uploaded:
        raw = f.filename or "image"
        name = os.path.basename(raw.replace("\\", "/")).strip() or "image"
        ext = os.path.splitext(name)[1].lower()
        if ext and ext not in core.IMAGE_EXTS:
            raise _err(400, "图片「%s」格式不支持（%s）" % (name, ext),
                       "支持 " + " / ".join(x.lstrip(".") for x in core.IMAGE_EXTS))
        data = await f.read(core.MAX_IMAGE_BYTES + 1)
        if len(data) > core.MAX_IMAGE_BYTES:
            raise _err(413, "图片「%s」太大（超过 40 MB）" % name,
                       "单张图片不超过 40 MB，请压缩或换一张")
        total += len(data)
        if total > core.MAX_TOTAL_BYTES:
            raise _err(413, "这一批图片总量超过 300 MB", "请分批上传，单批总量不超过 300 MB")
        items.append({"name": name, "data": data})
    items.sort(key=lambda it: core.natural_key(it["name"]))
    try:
        result = await run_in_threadpool(
            core.analyze_batch, items, cols=cols_i, rows=rows_i,
            use_clahe=_bool(use_clahe), detector=det)
    except ValueError as exc:
        raise _err(400, "角点分析没做成", str(exc))
    except Exception as exc:
        raise _err(500, "角点分析出错：%s" % exc, "请换几张清晰的棋盘格图片重试；仍不行就重启工作台")
    return result


def api_corner_health():
    return {
        "ok": True,
        "opencv": getattr(core.cv2, "__version__", ""),
        "limits": {
            "max_images": core.MAX_IMAGES,
            "max_image_bytes": core.MAX_IMAGE_BYTES,
            "max_total_bytes": core.MAX_TOTAL_BYTES,
            "cols": [2, 40], "rows": [2, 40],
        },
        "exts": list(core.IMAGE_EXTS),
    }


def register(app) -> None:
    app.post("/api/corner/run")(api_corner_run)
    app.get("/api/corner/health")(api_corner_health)
