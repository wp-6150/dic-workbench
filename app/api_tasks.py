# -*- coding: utf-8 -*-
"""API · 任务看板与内容台账、实验步骤进度。
"""
from __future__ import annotations

import json

import db
from common import DATE_RE, _audit, _err, _seq_of, now, task_row

# ---- 任务与实验发布 -------------------------------------------------------

def api_tasks():
    return [task_row(r) for r in db.connect().execute(
        "SELECT * FROM task ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'doing' THEN 1"
        " WHEN 'done' THEN 2 ELSE 3 END, seq")]


def api_task_create(payload: dict):
    title = (payload.get("title") or "").strip()
    if not title:
        raise _err(400, "任务标题必填", "请填一个学生一眼就知道要做什么的标题")
    part = (payload.get("part") or "A").strip().upper()
    if part not in ("A", "B", "C"):
        part = "A"
    due = (payload.get("due") or "").strip()
    if due and not DATE_RE.match(due):
        raise _err(400, "截止日期格式须为 YYYY-MM-DD", "例如 2026-10-31；请用日期选择器重选一次")
    steps = payload.get("steps") if isinstance(payload.get("steps"), list) else []
    with db.tx() as c:
        seq = _seq_of(c, "task")
        tid = f"tk-{seq:04d}"
        c.execute(
            "INSERT INTO task(id,seq,part,title,brief,steps,due,lab_id,status,author,"
            "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (tid, seq, part, title, (payload.get("brief") or "").strip(),
             json.dumps(steps, ensure_ascii=False), due, (payload.get("lab_id") or "").strip(),
             "open", (payload.get("author") or "指导教师").strip(), now(), now()))
        _audit(c, "publish_task", "dic.db:task", tid, "", "", f"布置任务「{title}」")
    return {"ok": True, "id": tid}


def api_task_status(tid: str, payload: dict):
    st = payload.get("status")
    if st not in ("open", "doing", "done", "closed"):
        raise _err(400, "status 不合法", "只能是 open（待办）/ doing（在做）/ done（做完）/ closed（关掉）之一")
    with db.tx() as c:
        c.execute("UPDATE task SET status=?, updated_at=? WHERE id=?", (st, now(), tid))
    return {"ok": True}


def api_task_delete(tid: str):
    with db.tx() as c:
        c.execute("DELETE FROM task WHERE id=?", (tid,))
    return {"ok": True}


def api_audit():
    """内容台账：谁在什么时候发布了什么、改前备份在哪。"""
    return [dict(r) for r in db.connect().execute(
        "SELECT * FROM content_audit ORDER BY id DESC LIMIT 100")]
