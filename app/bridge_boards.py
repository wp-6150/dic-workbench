# -*- coding: utf-8 -*-
"""挠度对比借用外参时，候选标靶规格（内角点列/行/边长 mm）的唯一出处。

非双目会话（3 mm 标定板、5 mm 小标靶）自己没有 calibration.json，规格只记在
session.json 或 data/bridge_truth_binding.json 里；只扫 calibration.json 会漏掉 3 mm 板，
5 mm 小标靶会话就借不到 3 mm 会话的外参。
"""
from __future__ import annotations

import json
from pathlib import Path


def known_boards(root, calib):
    """收齐标定自带、calibration.json、session.json、挠度真值绑定里的板规格，按物理尺寸从大到小排。"""
    specs, seen = [], set()

    def add(c, r, q):
        try:
            c, r, q = int(c), int(r), float(q)
        except (TypeError, ValueError):
            return
        if c < 3 or r < 3 or q <= 0:
            return
        key = (c, r, round(q, 4))
        if key not in seen:
            seen.add(key)
            specs.append(key)

    b = (calib.get("board") or {}) if isinstance(calib, dict) else {}
    add(b.get("cols"), b.get("rows"), b.get("square_mm"))
    root = Path(root)
    try:
        files = sorted(root.glob("*/calib/calibration.json"))
    except Exception:
        files = []
    for p in files:
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
            b = j.get("board") or {}
            add(b.get("cols"), b.get("rows"), b.get("square_mm"))
        except Exception:
            continue
    try:
        for p in sorted(root.glob("*/session.json")):
            try:
                b = json.loads(p.read_text(encoding="utf-8")).get("board") or {}
                add(b.get("cols"), b.get("rows"), b.get("square_mm"))
            except Exception:
                continue
    except Exception:
        pass
    try:
        tp = root.resolve().parent.parent / "data" / "bridge_truth_binding.json"
        if tp.is_file():
            tb = json.loads(tp.read_text(encoding="utf-8"))
            for blk in (tb.get("blocks") or []):
                add(blk.get("cols"), blk.get("rows"), blk.get("square_mm"))
    except Exception:
        pass
    specs.sort(key=lambda s: -((s[0] - 1) * s[2]))
    return specs
