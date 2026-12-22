# -*- coding: utf-8 -*-
"""API · 讲义正文与线代正文（只读资料层 data/handout.json、data/algebra.json）。"""
from __future__ import annotations

from common import _read_json


def api_handout():
    """讲义正文（真源 content/讲义/*.html → scripts/build_handout_content.py → data/handout.json）。"""
    return _read_json("handout.json", {
        "schema": "dic-workbench-handout/2", "chapters": [], "algebra_ids": [],
        "missing_images": [], "stats": {"chapters": 0, "sections": 0, "subs": 0, "chars": 0},
        "hint": "还没生成 —— 跑 scripts/build_handout_content.py",
    })


def api_algebra():
    """线性代数独立一册（真源 content/线性代数/*.html，由同一脚本装配）。"""
    return _read_json("algebra.json", {
        "schema": "dic-workbench-algebra/1", "book": "线性代数工具箱", "chapters": [], "stats": {},
        "hint": "还没生成 —— 跑 scripts/build_handout_content.py",
    })


def register(app) -> None:
    app.get("/api/handout")(api_handout)
    app.get("/api/algebra")(api_algebra)
