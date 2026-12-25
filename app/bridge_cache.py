# -*- coding: utf-8 -*-
"""实验五 · 挠度对比的「上次结果」落盘缓存（再次进入工作台自动恢复，不用重新点计算）。

写 `数据/bridge_last/<试验会话>.json`：{"sig", "saved_at", "result"}，每个会话只留最近一次。
- sig 由页面按本次表单参数拼出来（标定来源 / 试验会话 / 左右内参来源 / 棋盘格 / 表型 / 表方向 /
  0 点 / 每级阶段、荷载、表读数与是否参与），任一改动 sig 就变 → 不拿旧结果冒充新结果。
- 目录走 paths.APP_ROOT（DIC_DATA_ROOT 可挪走，隔离测试不碰真实的 数据/）。
- 读写失败都按「没有缓存」处理：缓存只省一次等待，不能拖垮计算本身。
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime

from paths import APP_ROOT

CACHE_DIR = os.path.join(APP_ROOT, "数据", "bridge_last")


def _path(session: str) -> str:
    name = re.sub(r"[^0-9A-Za-z_.-]", "_", str(session or ""))[:120] or "_"
    return os.path.join(CACHE_DIR, name + ".json")


def load(session: str, sig: str | None = None) -> dict | None:
    """读某会话的上次结果。给了 sig 时只认 sig 一致的那份（表单没改过才复用）。"""
    try:
        with open(_path(session), "r", encoding="utf-8") as f:
            j = json.load(f)
    except Exception:
        return None
    if not isinstance(j, dict) or not isinstance(j.get("result"), dict):
        return None
    if sig is not None and j.get("sig") != sig:
        return None
    return j


def save(session: str, sig: str, result: dict) -> None:
    """覆盖写该会话的上次结果；失败静默，下次进入照常重算。"""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        p = _path(session)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"sig": sig, "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                       "result": result}, f, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception:
        pass
