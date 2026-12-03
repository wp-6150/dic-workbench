# -*- coding: utf-8 -*-
"""API · 上传 / 冲突 / 同步 / 反馈（迭代15 的"真人输入口"）。
"""
from __future__ import annotations

import json
import os

from fastapi.responses import Response

import db
from common import DATE_RE, ROOT, VER_RE, _err, archive_path, now, upload_row

# ---------------------------------------------------------------------------
# API · 上传 / 冲突 / 同步 / 步骤
# ---------------------------------------------------------------------------

def api_params_refs():
    """参数引用候选：标定档案目录 + 已有上传记录里用过的值。
    前端做成 datalist —— 可选、也可手填，不给学生"该填什么"的黑洞。"""
    out, seen = [], set()

    def add(v):
        v = (v or "").strip()
        if v and v not in seen:
            seen.add(v)
            out.append(v)

    # 1) 扫描 records 目录（数据包模板里约定的标定档案位置）
    for base in (os.path.join(ROOT, "records"),
                 os.path.join(ROOT, "DIC课设数据包模板", "01-calibration", "records")):
        if os.path.isdir(base):
            for fn in sorted(os.listdir(base)):
                if fn.lower().endswith(".json"):
                    add(f"records/{fn}")
    # 2) 已经用过的不重复列
    conn = db.connect()
    for r in conn.execute(
            "SELECT DISTINCT params_ref FROM upload_log WHERE params_ref <> '' LIMIT 50"):
        add(r["params_ref"])
    return {
        "refs": out,
        "scanned": ["records/", "DIC课设数据包模板/01-calibration/records/"],
        "hint": "还没有档案就先手填一个路径（如 records/2026-09-28_studio-pc.json），"
                "它只是引用标签，不要求文件此刻已存在。",
    }


def api_uploads():
    conn = db.connect()
    return [upload_row(r) for r in conn.execute(
        "SELECT * FROM upload_log ORDER BY id DESC LIMIT 200")]


def api_upload_preview(payload: dict):
    """只做路径拼接与校验，不落库 —— 供前端实时预演。"""
    lab_type = (payload.get("lab_type") or "").strip()
    member = (payload.get("member") or "").strip()
    date = (payload.get("date") or "").strip()
    version = (payload.get("version") or "").strip()
    params_ref = (payload.get("params_ref") or "").strip()
    errors = []
    if not lab_type:
        errors.append("实验类型必填")
    if member not in ("A", "B", "C"):
        errors.append("成员必须是 A / B / C")
    if not DATE_RE.match(date):
        errors.append("日期格式须为 YYYY-MM-DD")
    if not VER_RE.match(version):
        errors.append("版本格式须为 v1 / v1.0 / v1.0.2")
    if not params_ref:
        errors.append("参数引用必填 —— 内参变了位移场就变了，必须能追溯是哪一版标定参数")
    return {
        "ok": not errors,
        "errors": errors,
        "archive_path": archive_path(lab_type, member, date, version) if not errors else "",
    }


def api_upload_add(payload: dict):
    lab_type = (payload.get("lab_type") or "").strip()
    member = (payload.get("member") or "").strip()
    date = (payload.get("date") or "").strip()
    version = (payload.get("version") or "").strip() or "v1.0"
    params_ref = (payload.get("params_ref") or "").strip()
    if not lab_type or member not in ("A", "B", "C") or not DATE_RE.match(date):
        raise _err(400, "实验类型 / 成员 / 日期 不合法", "请把这三项都选全再提交（日期用 YYYY-MM-DD）")
    if not params_ref:
        raise _err(400, "参数引用必填", "请在下拉里选一个已有档案，或先手填一个路径标签（不要求文件此刻存在）")
    ap = archive_path(lab_type, member, date, version)
    with db.tx() as conn:
        cur = conn.execute(
            "INSERT INTO upload_log(data_no,lab_type,lab_id,member,version,date,files,summary,"
            "metrics,params_ref,hardware,note,archive_path,created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (payload.get("data_no") or "", lab_type, payload.get("lab_id") or "",
             member, version, date,
             json.dumps(payload.get("files") or [], ensure_ascii=False),
             payload.get("summary") or "", payload.get("metrics") or "",
             params_ref, payload.get("hardware") or "", payload.get("note") or "",
             ap, now()))
        rid = cur.lastrowid
    return {"ok": True, "id": rid, "archive_path": ap}




def api_conflicts():
    conn = db.connect()
    return [dict(r) for r in conn.execute("SELECT * FROM conflict ORDER BY id DESC")]


def api_conflict_resolve(cid: int, payload: dict):
    res = payload.get("resolution") or "manual"
    if res not in ("kept_both", "taken_newer", "manual"):
        raise _err(400, "resolution 不合法", "只能选 kept_both（两份都留）/ taken_newer（取较新）/ manual（人工）之一")
    with db.tx() as conn:
        conn.execute(
            "UPDATE conflict SET resolution=?, decided_by=?, decided_at=? WHERE id=?",
            (res, payload.get("decided_by") or "manual", now(), cid))
    return {"ok": True}


def api_sync_list():
    conn = db.connect()
    return [dict(r) for r in conn.execute("SELECT * FROM sync_log ORDER BY id DESC LIMIT 100")]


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
FEEDBACK_STATUS = ("new", "triaged", "fixed", "wontfix")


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


def api_feedback_status(fid: int, payload: dict):
    """改一条反馈的处理状态：new → triaged → fixed / wontfix。

    要求写 `note`：不写一句"为什么这么处理"，三个月后没人知道当时为什么跳过它
    （和项目里"改资料必须留台账"是同一条纪律）。
    """
    st = (payload.get("status") or "").strip()
    if st not in FEEDBACK_STATUS:
        raise _err(400, "status 不在允许的范围里", "只能是 %s 之一" % " / ".join(FEEDBACK_STATUS))
    note = (payload.get("note") or "").strip()
    if st in ("fixed", "wontfix") and not note:
        raise _err(400, "标记为 %s 时缺一句处理说明" % st, "请写一句当时为什么这样处理（三个月后还看得懂的那种）")
    with db.tx() as conn:
        cur = conn.execute("UPDATE feedback SET status=?, note=? WHERE id=?",
                           (st, note[:500], fid))
        if cur.rowcount == 0:
            raise _err(404, "反馈不存在", "它可能已被删除；请刷新讲课台的反馈列表后重试")
    return {"ok": True, "id": fid, "status": st}


def api_sync_add(payload: dict):
    ch = payload.get("channel")
    if ch not in ("smb", "git"):
        raise _err(400, "channel 不在允许的范围里", "只能选 smb（局域网共享）或 git（版本库）之一")
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO sync_log(channel,action,endpoint,file_count,bytes,result,message,"
            "created_at) VALUES(?,?,?,?,?,?,?,?)",
            (ch, payload.get("action") or "scan", payload.get("endpoint") or "",
             int(payload.get("file_count") or 0), int(payload.get("bytes") or 0),
             payload.get("result") or "ok", payload.get("message") or "", now()))
    return {"ok": True}


def register(app) -> None:
    """把本模块的接口挂到 app 上 —— server.py 里只调用一次。"""
    app.get("/api/params-refs")(api_params_refs)
    app.post("/api/feedback")(api_feedback_add)
    app.get("/api/feedback")(api_feedback_list)
    app.post("/api/feedback/{fid}/status")(api_feedback_status)
