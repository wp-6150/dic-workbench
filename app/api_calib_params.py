# -*- coding: utf-8 -*-
"""API · 相机参数（保存在项目自己的 data/ 文件里，不写浏览器 localStorage）。

单目标定、双目标定共用左右相机的基本参数：编号、光圈、焦距、像素数、分辨率、
传感器靶面尺寸、自动算出的像元大小。只做保存/读取，不参与计算。
"""
from __future__ import annotations

import json
import os

from common import DATA, _err, _write_json, now

FILE = "calib_camera_params.json"
FIELDS = (
    "camera_no", "aperture", "focal_mm", "pixels_mp", "width_px", "height_px",
    "sensor_label", "sensor_w_mm", "sensor_h_mm", "pixel_um",
)
EMPTY = {k: "" for k in FIELDS}


def _clean_side(value) -> dict:
    if not isinstance(value, dict):
        return dict(EMPTY)
    out = {}
    for k in FIELDS:
        v = value.get(k, "")
        if isinstance(v, (int, float)):
            v = str(v)
        out[k] = str(v if v is not None else "").strip()[:80]
    return out


def _payload() -> dict:
    try:
        with open(os.path.join(DATA, FILE), encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    return {
        "ok": True,
        "left": _clean_side(raw.get("left")),
        "right": _clean_side(raw.get("right")),
        "updated_at": str(raw.get("updated_at") or ""),
    }


def api_calib_params_get():
    return _payload()


def api_calib_params_save(payload: dict):
    if not isinstance(payload, dict):
        raise _err(400, "相机参数格式不对", "页面会把左右相机参数一起提交，请刷新页面后再保存")
    data = {
        "left": _clean_side(payload.get("left")),
        "right": _clean_side(payload.get("right")),
        "updated_at": now(),
    }
    try:
        os.makedirs(DATA, exist_ok=True)
        _write_json(FILE, data)
    except OSError as exc:
        raise _err(500, "相机参数保存失败：%s" % exc, "检查项目 data 文件夹能不能写")
    return {"ok": True, **data}


def register(app) -> None:
    app.get("/api/calib-params")(api_calib_params_get)
    app.put("/api/calib-params")(api_calib_params_save)
