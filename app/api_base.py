# -*- coding: utf-8 -*-
"""API · 基础：健康检查、首屏一次拉齐（bootstrap）、总览页统计。

路径、状态码与返回形状是对外契约 —— 改动前先跑 scripts/snapshot_api.py --check。
"""
from __future__ import annotations


import db
import seed as _seed

from common import (DEFAULT_UPLOAD_TYPES, _read_json, draft_row, handout_row, lab_row,
                    now, task_row, upload_row)

# ---------------------------------------------------------------------------
# API · 基础
# ---------------------------------------------------------------------------

def api_health():
    return db.health()


def api_bootstrap():
    conn = db.connect()
    labs = [lab_row(r) for r in conn.execute(
        "SELECT * FROM lab ORDER BY seq, created_at")]
    uploads = [upload_row(r) for r in conn.execute(
        "SELECT * FROM upload_log ORDER BY id DESC LIMIT 200")]
    conflicts = [dict(r) for r in conn.execute(
        "SELECT * FROM conflict ORDER BY id DESC LIMIT 200")]
    syncs = [dict(r) for r in conn.execute(
        "SELECT * FROM sync_log ORDER BY id DESC LIMIT 50")]
    steps = [dict(r) for r in conn.execute("SELECT * FROM step_progress")]
    overrides = {s["step_id"]: s["status"] for s in steps}

    handouts = [handout_row(r) for r in conn.execute(
        "SELECT * FROM handout ORDER BY seq DESC LIMIT 100")]
    drafts = [draft_row(r) for r in conn.execute(
        "SELECT * FROM term_draft ORDER BY seq LIMIT 400")]
    tasks = [task_row(r) for r in conn.execute(
        "SELECT * FROM task ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'doing' THEN 1"
        " WHEN 'done' THEN 2 ELSE 3 END, seq LIMIT 200")]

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
        # 名词解释的离线交互动画规格（迭代10）。走 bootstrap 出口 merge，**不新增接口**。
        # 前端按术语 id 取：animations.items[t.id] 有就渲染一个动画块，没有就照旧只有文字。
        "animations": _read_json("animations.json", _seed.DEFAULT_ANIMATIONS),
        # 讲义配图（迭代11）：【资料层】，由 scripts/extract_figures.py 从讲义 docx 抽出。
        # 没有 seed 兜底 —— 图片是从外部 docx 派生的，代码里造不出来；缺文件时前端显示空态。
        "figures": _read_json("figures.json", {"schema": 1, "items": []}),
        # 代码对照卡（用户 m00663 定的唯一形态：函数 → 作用 → 对应公式 → 对应数据文件）。
        # 同样没有 seed 兜底 —— 内容是从讲义 §1.6/§2.7/§3.5/§4.7 提炼的手写层，
        # 手写层在 content/代码对照/，这里有文件才有内容。缺文件时前端显示空态。
        "code_refs": _read_json("code_refs.json", {"schema": 1, "items": []}),
        "upload_types": _read_json("upload_types.json", DEFAULT_UPLOAD_TYPES),
        "labs": labs,
        "uploads": uploads,
        "conflicts": conflicts,
        "syncs": syncs,
        "handouts": handouts,
        "drafts": drafts,
        "tasks": tasks,
        "server_time": now(),
    }


def api_overview():
    """总览实时状态卡墙的数据（升级描述 §3.4）。

    **只读，零新表**：全部取自既有表的聚合 —— step_progress / lab / task / upload_log
    / conflict / sample_log / term_draft。总览的卡片墙因此不需要任何后端新状态，
    也不需要在浏览器里把 bootstrap 的原始行重新数一遍。

    这里刻意只返回**计数与最近几条**，不返回明细：明细由 /api/bootstrap 那一份负责。
    """
    conn = db.connect()
    one = lambda sql, *p: conn.execute(sql, p).fetchone()[0]  # noqa: E731

    parts = {}
    for pid in ("A", "B", "C"):
        flows = _read_json(f"pipeline-{pid.lower()}.json", {}).get("steps", [])
        ids = [s["id"] for s in flows]
        done = doing = blocked = 0
        if ids:
            marks = ",".join("?" * len(ids))
            # 口径必须与 /api/bootstrap 完全一致：**step_progress 覆盖 pipeline 快照**
            # （bootstrap 里就是 `st["state"] = overrides[st["id"]]`，是覆盖不是相加）。
            # 早期这里写成「资料里 done 的 + 库里 done 的」，于是同一个页面在总览卡墙和
            # 流程页会显示两个不同的进度数 —— 记分卡与明细对不上，是最难查的那种错。
            ovr = {r["step_id"]: r["status"] for r in conn.execute(
                f"SELECT step_id,status FROM step_progress WHERE step_id IN ({marks})", ids)}
            for s in flows:
                st = ovr.get(s["id"], s.get("state"))
                if st == "done":
                    done += 1
                elif st == "doing":
                    doing += 1
                elif st == "blocked":
                    blocked += 1
        row = conn.execute(
            "SELECT COUNT(*) n, COALESCE(SUM(status='done'),0) d,"
            " COALESCE(SUM(status='running'),0) r, COALESCE(SUM(status='blocked'),0) b"
            " FROM lab WHERE part=?", (pid,)).fetchone()
        parts[pid] = {
            "steps_total": len(flows),
            "steps_done": done,
            "steps_doing": doing,
            "steps_blocked": blocked,
            "labs": row["n"], "labs_done": row["d"],
            "labs_running": row["r"], "labs_blocked": row["b"],
        }

    own = {r["owner"] or "未指派": r["n"] for r in conn.execute(
        "SELECT owner, COUNT(*) n FROM lab GROUP BY owner")}
    task_own = {r["author"] or "未指派": r["n"] for r in conn.execute(
        "SELECT author, COUNT(*) n FROM task WHERE status IN ('open','doing') GROUP BY author")}

    flow_ids = []
    for pid in ("A", "B", "C"):
        flow_ids += [s["id"] for s in _read_json(
            f"pipeline-{pid.lower()}.json", {}).get("steps", [])]
    next_step = None
    if flow_ids:
        # 「下一步」= 第一个还没做完的步骤，**按 pipeline-*.json 里的声明顺序**。
        # 以前这里是 `ORDER BY … updated_at LIMIT 1`，而 updated_at 是插入时间 ——
        # 于是"谁先被种进库"变成了"谁是下一步"（实测 a2 比 a1 早 2 秒入库，
        # 卡墙就报 a2，而同屏「今日三件事」报 A1）。种入顺序不是业务顺序，见迭代09 · UX-09-03。
        flow_rank = {sid: i for i, sid in enumerate(flow_ids)}
        marks = ",".join("?" * len(flow_ids))
        rows = conn.execute(
            f"SELECT * FROM step_progress WHERE step_id IN ({marks})"
            " AND status IN ('todo','doing')",
            flow_ids).fetchall()
        best = None
        for r in rows:
            # doing 优先（有人在做的就是当下这一步），同档再按流程声明顺序
            key = (0 if r["status"] == "doing" else 1,
                   flow_rank.get(r["step_id"], 10 ** 6))
            if best is None or key < best[0]:
                best = (key, r)
        if best:
            ns = best[1]
            next_step = {"step_id": ns["step_id"], "status": ns["status"]}

    reviews = []
    for r in conn.execute(
            "SELECT id,name,part,owner FROM lab WHERE status='running' LIMIT 6"):
        reviews.append({"kind": "lab", "id": r["id"], "label": r["name"],
                        "part": r["part"], "who": r["owner"] or "", "why": "实验进行中，等结论"})
    for r in conn.execute(
            "SELECT id,kind,field,members FROM conflict WHERE resolution='open' LIMIT 6"):
        reviews.append({"kind": "conflict", "id": str(r["id"]),
                        "label": f"冲突 · {r['field'] or r['kind']}",
                        "part": "", "who": r["members"] or "", "why": "三方口径不一致"})
    for r in conn.execute(
            "SELECT id,term,part,confidence FROM term_draft WHERE status='draft' LIMIT 6"):
        reviews.append({"kind": "draft", "id": str(r["id"]), "label": f"名词卡 · {r['term']}",
                        "part": r["part"] or "", "who": "", "why": "草稿待审阅发布"})
    reviews = reviews[:8]

    activity = []
    for r in conn.execute(
            "SELECT member,lab_type,date,data_no,created_at FROM upload_log"
            " ORDER BY id DESC LIMIT 6"):
        activity.append({"who": r["member"], "what": f"上传 {r['lab_type']}",
                         "when": (r["created_at"] or r["date"] or "")[:16],
                         "ref": r["data_no"] or ""})
    for r in conn.execute(
            "SELECT action,target,actor,created_at FROM content_audit"
            " ORDER BY id DESC LIMIT 6"):
        activity.append({"who": r["actor"] or "老师",
                         "what": f"{r['action']} {r['target'] or ''}".strip(),
                         "when": (r["created_at"] or "")[:16], "ref": ""})
    for r in conn.execute(
            "SELECT member,kind,shot_count,created_at FROM sample_log"
            " ORDER BY id DESC LIMIT 6"):
        activity.append({"who": r["member"],
                         "what": f"采集登记 {r['kind']} × {r['shot_count']}",
                         "when": (r["created_at"] or "")[:16], "ref": ""})
    activity.sort(key=lambda a: a["when"] or "", reverse=True)

    return {
        "parts": parts,
        "capabilities": {
            "lab_total": one("SELECT COUNT(*) FROM lab"),
            "lab_doing": one("SELECT COUNT(*) FROM lab WHERE status='running'"),
            "lab_blocked": one("SELECT COUNT(*) FROM lab WHERE status='blocked'"),
            "upload_total": one("SELECT COUNT(*) FROM upload_log"),
            "conflict_open": one("SELECT COUNT(*) FROM conflict WHERE resolution='open'"),
            "task_open": one("SELECT COUNT(*) FROM task WHERE status='open'"),
            "task_doing": one("SELECT COUNT(*) FROM task WHERE status='doing'"),
            "draft_pending": one("SELECT COUNT(*) FROM term_draft WHERE status='draft'"),
            "sample_active": one("SELECT COUNT(*) FROM sample_log WHERE kind IN ('speckle','chessboard')"),
        },
        "owners": own,
        "task_owners": task_own,
        "next_step": next_step,
        "reviews": reviews,
        "activity": activity[:6],
        "server_time": now(),
    }


def register(app) -> None:
    """把本模块的接口挂到 app 上 —— server.py 里只调用一次。"""
    app.get("/api/health")(api_health)
    app.get("/api/bootstrap")(api_bootstrap)
    app.get("/api/overview")(api_overview)
