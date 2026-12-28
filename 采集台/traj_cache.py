# -*- coding: utf-8 -*-
"""轨迹追踪页 · 上次结果的落盘缓存（再次进入页面不用重算）。

存到 数据/traj/_last/<会话名>.json：{"key", "saved_at", "result"}，每个会话只留最近一次。
- key 由页面按「这次请求的全部参数」拼出来（session / 模式 / 标定来源 / 棋盘格规格）：
  任一参数变了 key 就对不上 → 页面不拿旧结果冒充新结果，照常重算。
- 读不出来 / 写失败都按「没有缓存」处理：缓存只是省一次等待，不能拖垮追踪本身。
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from rt_paths import APP_ROOT   # noqa: E402

CACHE_DIR = APP_ROOT / "数据" / "traj" / "_last"


def _safe(name: str) -> str:
    return re.sub(r"[^0-9A-Za-z_.-]", "_", str(name or ""))[:120] or "_"


def _path(session: str) -> Path:
    return CACHE_DIR / (_safe(session) + ".json")


def session_stamp(d: Path) -> str:
    """会话指纹：session.json 的修改时间/大小 + raw 下照片数。照片换过或会话改过 → 指纹变 → 旧缓存不认。"""
    try:
        sj = (d / "session.json").stat()
        raw = d / "raw"
        n = sum(1 for p in raw.rglob("*") if p.is_file()) if raw.is_dir() else 0
        cp = d / "calib" / "calibration.json"
        cs = cp.stat() if cp.is_file() else None
        return "%d:%d:%d:%d:%d" % (int(sj.st_mtime), sj.st_size, n, int(cs.st_mtime) if cs else 0, cs.st_size if cs else 0)
    except Exception:
        return ""


def load(session: str, key: str | None = None, stamp: str | None = None) -> dict | None:
    """读某会话的上次结果。给了 key / stamp 时必须都对上（参数没变、照片没换才复用）。"""
    try:
        j = json.loads(_path(session).read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(j, dict) or not isinstance(j.get("result"), dict):
        return None
    if key is not None and j.get("key") != key:
        return None
    if stamp is not None and j.get("stamp") != stamp:
        return None
    return j


def save(session: str, key: str, result: dict, stamp: str = "") -> None:
    """覆盖写该会话的上次结果；失败静默（例如目录只读），下次进入照常重算。"""
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        p = _path(session)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({
            "key": key,
            "stamp": stamp,
            "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "result": result,
        }, ensure_ascii=False), encoding="utf-8")
        os.replace(str(tmp), str(p))
    except Exception:
        pass


def hit(d: Path, body: dict) -> dict | None:
    """接口入口用：请求体带 _key 且与落盘结果一致 → 返回可直接回给页面的 dict（cached=True）；否则 None。"""
    key = str((body or {}).get("_key") or "")
    if not key:
        return None
    h = load(d.name, key, session_stamp(d))
    if not h:
        return None
    res = dict(h["result"])
    res["cached"] = True
    res["saved_at"] = h.get("saved_at") or ""
    return res


def remember(d: Path, body: dict, res: dict) -> dict:
    """接口出口用：请求体带 _key 就把这次结果落盘，并标 cached=False。"""
    key = str((body or {}).get("_key") or "")
    if key:
        save(d.name, key, res, session_stamp(d))
    res["cached"] = False
    return res
