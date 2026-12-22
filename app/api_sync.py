# -*- coding: utf-8 -*-
"""API · 用户反馈（迭代15 的"真人输入口"）。

共享方式只有一种：发 exe + 发 zip。原先的「结果上传 / 协同同步 / 冲突台账」三个通道
（以及它们的 /api/uploads、/api/sync、/api/conflicts 处理函数）已于 2026-12-03 全部删除 ——
都是单人单机用不上的东西，留着只会让人以为还有别的对接方式。
"""
from __future__ import annotations

import json

from fastapi.responses import Response

import db
from common import _err


# ---------------------------------------------------------------------------
# 用户反馈（迭代15）—— 迭代环的**真人输入口**
#
# 为什么要有这一段：迭代环跑了 15 轮，但 events.json 一直是"按六个画像代写"的，
# 优先级公式算得再准，输入是编的，输出就只是"我以为的痛点"。
# 这一段给出唯一能成立的收集形态：**同学/老师直接提交 → 落在本机 dic.db → 一键导出 NDJSON**。
# 不做云端上报（红线：不许发出任何外部请求），不做账号（硬锁：不做登录与权限）。
# ---------------------------------------------------------------------------

FEEDBACK_PERSONAS = ("sprint", "fragment", "newbie", "scholar", "cross", "rush",
                     "teacher", "unknown")
FEEDBACK_FRICTIONS = ("误触", "找不到", "慢", "看不懂", "打断", "")


def api_feedback_add(payload: dict):
    """收一条用户反馈。**只写本机 `dic.db`** —— 不联网、不上报、不需要注册。

    字段与《agent小组-体验反馈迭代.md》§2 的事件格式对齐，所以导出后能直接进事件池。
    `observed` 必填且要求"只写现象"：那条文档 §5 的红线写着"体验官不许提方案"，
    提了方案就会把根因丢掉（"按钮应该亮起来" vs "点了没反应"）。
    """
    observed = (payload.get("observed") or "").strip()
    if len(observed) < 4:
        raise _err(400, "「实际发生了什么」写得太短（不足 4 个字）", "请把那一下看到的、点了没反应的现象写清楚一点，不要写你觉得该怎么改")
    persona = (payload.get("persona") or "unknown").strip()
    if persona not in FEEDBACK_PERSONAS:
        persona = "unknown"
    friction = (payload.get("friction") or "").strip()
    if friction not in FEEDBACK_FRICTIONS:
        friction = ""
    try:
        severity = int(payload.get("severity") or 2)
    except (TypeError, ValueError):
        severity = 2
    severity = max(1, min(5, severity))
    with db.tx() as conn:
        cur = conn.execute(
            "INSERT INTO feedback(persona,screen,task,observed,expectation,friction,"
            "severity,contact,ua) VALUES(?,?,?,?,?,?,?,?,?)",
            (persona,
             (payload.get("screen") or "").strip()[:60],
             (payload.get("task") or "").strip()[:200],
             observed[:2000],
             (payload.get("expectation") or "").strip()[:1000],
             friction, severity,
             (payload.get("contact") or "").strip()[:120],
             (payload.get("ua") or "").strip()[:200]))
        fid = cur.lastrowid
    return {"ok": True, "id": fid}


def api_feedback_list(limit: int = 200, status: str = "", fmt: str = ""):
    """列出反馈。`?fmt=ndjson` 导出成**事件池能直接吃**的 NDJSON（一行一条）。

    导出形状 = 《agent小组-体验反馈迭代.md》§2 的事件格式 + `_real: true` ——
    有了这个标记，迭代报告才算得出"本轮输入里有多少条是真人的"，
    而不是把代写的事件和真人事件混在一个数里报。
    """
    q = "SELECT * FROM feedback WHERE 1=1"
    args: list = []
    if status:
        q += " AND status=?"
        args.append(status)
    q += " ORDER BY id DESC LIMIT ?"
    try:
        lim = max(1, min(int(limit or 200), 2000))
    except (TypeError, ValueError):
        lim = 200
    args.append(lim)
    rows = [dict(r) for r in db.connect().execute(q, args)]

    if fmt == "ndjson":
        lines = [json.dumps({
            "id": "FB-%04d" % r["id"],
            "when": r["created_at"],
            "persona": r["persona"],
            "device": r["ua"],
            "screen": r["screen"],
            "task": r["task"],
            "observed": r["observed"],
            "expectation": r["expectation"],
            "friction": r["friction"],
            "severity": r["severity"],
            "evidence": [],
            "_real": True,
            "_status": r["status"],
        }, ensure_ascii=False) for r in rows]
        return Response("\n".join(lines) + "\n", media_type="application/x-ndjson")
    return rows


def register(app) -> None:
    """把本模块的接口挂到 app 上 —— server.py 里只调用一次。"""
    app.post("/api/feedback")(api_feedback_add)
    app.get("/api/feedback")(api_feedback_list)
