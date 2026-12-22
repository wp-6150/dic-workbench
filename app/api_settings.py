# -*- coding: utf-8 -*-
"""API · 同步位置设置：资料库 / 提交区 放在哪个文件夹。"""
from __future__ import annotations

from fastapi import Body
from fastapi.responses import JSONResponse

from common import _err
import settings_store as S


def api_settings_get():
    out = {"ok": True}
    out.update(S.info())
    return out


def api_settings_save(payload: dict = Body(...)):
    try:
        S.save(payload)
    except ValueError as exc:
        raise _err(400, "同步位置保存失败", str(exc))
    out = {"ok": True}
    out.update(S.info())
    return out


def register(app) -> None:
    app.get("/api/settings")(api_settings_get)
    app.post("/api/settings")(api_settings_save)
