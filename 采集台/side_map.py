# -*- coding: utf-8 -*-
"""左右照片目录 ↔ 物理相机编号（采集台会话的 index_map 是唯一出处）。

标定里的 20261216Tzuo 是物理左相机（camera_index=2），20261216Tyou 是物理右相机（camera_index=0）。
采集台重启后编号标签可能回到 L=0 / R=2：这时 raw/left 里装的是物理右相机的照片、raw/right 装的是物理左相机。
凡是拿「左内参 × 左图、右内参 × 右图」解外参的地方，都要先按这里判断要不要把两个目录对调。
"""
from __future__ import annotations

import json
import re
from pathlib import Path


def session_index_map(session_dir):
    d = Path(session_dir)
    try:
        sj = json.loads((d / "session.json").read_text(encoding="utf-8"))
        im = ((sj.get("capture") or {}).get("index_map") or {})
        if isinstance(im, dict) and im.get("L") is not None and im.get("R") is not None:
            return {"L": int(im["L"]), "R": int(im["R"])}
    except Exception:
        pass
    m = re.search(r"[_-]([LR])(\d+)([LR])(\d+)$", d.name)
    if m:
        return {m.group(1): int(m.group(2)), m.group(3): int(m.group(4))}
    return {}


def swapped_for_calib(session_dir, want_left_index):
    """raw/left 装的是不是物理右相机（与标定里物理左相机的编号不一致）。"""
    if want_left_index is None:
        return False
    im = session_index_map(session_dir)
    try:
        return bool(im) and int(im.get("L")) != int(want_left_index)
    except (TypeError, ValueError):
        return False
