# -*- coding: utf-8 -*-
"""API · 基础：健康检查、首屏一次拉齐（bootstrap）。

路径、状态码与返回形状是对外契约 —— 改动前先跑 scripts/snapshot_api.py --check。
"""
from __future__ import annotations

import db
import seed as _seed

from common import _read_json, lab_row


def api_health():
    return db.health()


def api_bootstrap():
    """首屏要的四样：课程、三部分流程、名词卡、实验列表。"""
    conn = db.connect()
    labs = [lab_row(r) for r in conn.execute("SELECT * FROM lab ORDER BY seq, created_at")]
    overrides = {r["step_id"]: r["status"] for r in conn.execute("SELECT * FROM step_progress")}
    course = _read_json("course.json", _seed.DEFAULT_COURSE)
    flows = {}
    for pid in ("A", "B", "C"):
        flow = _read_json(f"pipeline-{pid.lower()}.json",
                          {"part": pid, "steps": _seed.DEFAULT_FLOWS[pid]})
        for st in flow.get("steps", []):
            if st["id"] in overrides:
                st["state"] = overrides[st["id"]]
        flows[pid] = flow.get("steps", [])

    return {
        "course": course,
        "flows": flows,
        "terms": _read_json("terms.json", _seed.DEFAULT_TERMS),
        "labs": labs,
    }


def register(app) -> None:
    app.get("/api/health")(api_health)
    app.get("/api/bootstrap")(api_bootstrap)
