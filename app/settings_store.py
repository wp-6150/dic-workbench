# -*- coding: utf-8 -*-
"""资料库的文件夹位置（可指到 OneDrive 等同步盘）。

默认在 APP_ROOT/资料库；在界面「同步位置」里填了路径后存到 data/settings.json，
接口每次按当前设置取根目录 —— 不用重启工作台。相对路径按 APP_ROOT 解析（不按进程当前目录）。
"""
from __future__ import annotations

import json
import os

import paths

FILE_NAME = "settings.json"
KEYS = ("library_root",)


def _defaults():
    return {"library_root": paths.LIBRARY}


def _file():
    return os.path.join(paths.DATA, FILE_NAME)


def _raw():
    try:
        with open(_file(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}


def _clean(v):
    return str(v or "").strip().strip('"').strip("'")


def _resolve_setting(v: str) -> str:
    if os.path.isabs(v):
        return os.path.abspath(v)
    return os.path.abspath(os.path.join(paths.APP_ROOT, v))


def current():
    d = _defaults()
    raw = _raw()
    for k in KEYS:
        v = _clean(raw.get(k))
        if v:
            d[k] = _resolve_setting(v)
    return d


def library_root() -> str:
    return current()["library_root"]


def info():
    cur, d = current(), _defaults()
    return {
        "library_root": cur["library_root"],
        "library_default": d["library_root"],
        "library_exists": os.path.isdir(cur["library_root"]),
    }


def save(payload: dict):
    if not isinstance(payload, dict):
        raise ValueError("设置格式不对")
    raw = _raw()
    for k in KEYS:
        if k in payload:
            raw[k] = _clean(payload.get(k))
    targets = {}
    for k in KEYS:
        v = _clean(raw.get(k))
        target = _resolve_setting(v) if v else _defaults()[k]
        if os.path.exists(target) and not os.path.isdir(target):
            raise ValueError("这个位置不是文件夹：%s" % target)
        targets[k] = target
    for k, target in targets.items():
        try:
            os.makedirs(target, exist_ok=True)
        except OSError as e:
            raise ValueError("这个文件夹建不了：%s（%s）" % (target, e))
    os.makedirs(paths.DATA, exist_ok=True)
    tmp = _file() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _file())
    return current()
