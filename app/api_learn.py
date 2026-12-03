# -*- coding: utf-8 -*-
"""API · 复述评分 / 复述记录 / 讲义目录树与学习进度 / 讲义正文与线代正文。

评分本身在 app/learn.py（纯字符串运算、零网络），这里只负责取卡、落库、读库。
"""
from __future__ import annotations

import json
import os
import re

import db
import learn as _learn
import seed as _seed

from common import DATA, _err, _read_json, now

# ---------------------------------------------------------------------------
# API · 复述评分（升级描述 §3.1 教学闭环）
#   两条接口，都只碰「记录」：
#     POST /api/learn/recite   —— 交一次复述，离线打分，写 learn_recite
#     GET  /api/learn/records  —— 读复述记录（学生自查 / 老师看谁掌握了）
#   评分本身在 app/learn.py（纯字符串运算、零网络），这里只负责取卡、落库、读库。
# ---------------------------------------------------------------------------

def _term_cards() -> list:
    """读名词卡。**只读 data/terms.json（资料层）**，不碰数据库。

    注意：terms.json 的顶层就是一张卡数组（不是 {"terms": [...]}）。
    """
    data = _read_json("terms.json", _seed.DEFAULT_TERMS)
    return data if isinstance(data, list) else []


def _recite_row(r) -> dict:
    try:
        answers = json.loads(r["answer_json"] or "{}")
    except (ValueError, TypeError):
        answers = {}
    try:
        detail = json.loads(r["score_json"] or "{}")
    except (ValueError, TypeError):
        detail = {}
    out = {
        "id": r["id"],
        "term_id": r["term_id"],
        "term": (detail.get("term") or ""),
        "part": r["part"],
        "member": r["member"] or "",
        "scores": {"accuracy": r["accuracy"], "structure": r["structure"],
                   "terms": r["terms"], "transfer": r["transfer"]},
        "mastered": bool(r["mastered"]),
        "verdict": "已掌握" if r["mastered"] else "未掌握",
        "gap": r["gap"] or "",
        "nextQuestion": r["next_question"] or "",
        "attempt": r["attempt"],
        "answers": answers,
        "detail": detail,
        "created_at": r["created_at"],
    }
    # score_json 存的是 learn.score() 的完整返回；把它的键摊到顶层。
    # 不这么做的话，同一个页面会**两种样子**：刚提交那一次走 POST 的完整返回
    # （有 checks / shortcuts / criticalGap / feedback），刷新后走这里的历史记录
    # 就只剩 gap 骨架 —— 四行得分格渲染成空框、最关键缺口与反馈不显示。
    # 加 isinstance 只防一种坏数据：score_json 不是对象时不至于把读接口打崩。
    for k, v in (detail.items() if isinstance(detail, dict) else ()):
        if k not in out:
            out[k] = v
    return out


def api_learn_recite(payload: dict):
    """交一次复述。返回四项评分 + **最关键的一处缺口** + 下一次复习问题。

    无证据不写「已掌握」：四项全过且没触发作弊闸，才会在库里留下 mastered=1。
    """
    payload = payload or {}
    term_id = (payload.get("term_id") or "").strip()
    if not term_id:
        raise _err(400, "term_id 必填", "请从名词解释页那张卡下面的复述区进入，不要手工拼请求")
    card = next((c for c in _term_cards() if c.get("id") == term_id), None)
    if card is None:
        raise _err(404, f"名词卡不存在：{term_id}", "这张卡可能已被改名或删除；请刷新名词解释页后重试")

    raw = payload.get("answers") or {}
    if not isinstance(raw, dict):
        raise _err(400, "answers 必须是 {q1..q4} 的对象", "四问各给一条答案，键名用 q1 / q2 / q3 / q4")
    answers = {q: str(raw.get(q) or "").strip() for q, _t, _h in _learn.QUESTIONS}
    if not any(answers.values()):
        raise _err(400, "四问至少要答一问", "至少把第 1 问「它解决什么问题」用你自己的话写一句再提交")

    # 迁移词表带上「你自己的实验名」——卡片之外、学生自己的语境
    ctx = [w for w in re.findall(r"[0-9A-Za-z\u4e00-\u9fff]{2,}", payload.get("context") or "")][:8]
    if not ctx:
        ctx = [p["name"] for p in
               (db.connect().execute("SELECT name FROM lab WHERE status!='dropped' LIMIT 6")
                .fetchall()) if p["name"]]
    result = _learn.score(card, answers, context_words=ctx)
    result["canonical"] = _learn.canonical(card)
    result["answers"] = answers

    with db.tx() as c:
        prev = c.execute("SELECT COUNT(*) n FROM learn_recite WHERE term_id=?",
                         (term_id,)).fetchone()["n"]
        c.execute(
            "INSERT INTO learn_recite(term_id,part,member,answer_json,score_json,accuracy,"
            "structure,terms,transfer,mastered,gap,next_question,attempt,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (term_id, card.get("part") or "A", (payload.get("member") or "").strip(),
             json.dumps(answers, ensure_ascii=False),
             json.dumps({k: result[k] for k in
                         ("term", "verdict", "scores", "checks", "weak", "shortcuts",
                          "criticalGap", "feedback", "nextQuestion", "evidence")},
                        ensure_ascii=False),
             result["scores"]["accuracy"], result["scores"]["structure"],
             result["scores"]["terms"], result["scores"]["transfer"],
             1 if result["mastered"] else 0, result["criticalGap"], result["nextQuestion"],
             prev + 1, now()))

    # 「掌握了」要留痕：只有真过了写台账；没过也记一次，方便老师看到谁反复卡在哪
    result["attempt"] = prev + 1
    result["saved"] = True
    return result


def api_learn_records(term_id: str = "", member: str = "", limit: int = 100):
    """复述记录。默认按最新在前返回，可按名词卡或人过滤。

    同时给一张**掌握清单**：每张卡的最新一次是不是过了 —— 学生看自己、老师看全班。
    """
    conn = db.connect()
    where, args = [], []
    if term_id:
        where.append("term_id=?")
        args.append(term_id)
    if member:
        where.append("member=?")
        args.append(member)
    sql = "SELECT * FROM learn_recite" + (" WHERE " + " AND ".join(where) if where else "") \
        + " ORDER BY id DESC LIMIT ?"
    rows = [_recite_row(r) for r in conn.execute(sql, (*args, max(1, min(int(limit), 500))))]

    latest = {}
    for r in conn.execute("SELECT * FROM learn_recite ORDER BY id ASC"):
        latest[r["term_id"]] = _recite_row(r)
    mastery = [{
        "term_id": k,
        "term": v["term"],
        "part": v["part"],
        "member": v["member"],
        "mastered": v["mastered"],
        "verdict": v["verdict"],
        "gap": v["gap"],
        "attempt": v["attempt"],
        "created_at": v["created_at"],
    } for k, v in sorted(latest.items())]

    total = conn.execute("SELECT COUNT(*) c FROM learn_recite").fetchone()["c"]
    done = conn.execute("SELECT COUNT(*) c FROM learn_recite WHERE mastered=1").fetchone()["c"]
    return {
        "rows": rows,
        "mastery": mastery,
        "stats": {"total": total, "mastered": done,
                  "cards": len(_term_cards()),
                  "mastered_cards": sum(1 for v in latest.values() if v["mastered"])},
    }


# ---------------------------------------------------------------------------
# API · 毕业设计指导页（章节一讲义目录树 + 「进程展示」）
#   讲义树读 data/guide.json（生成层，来自 handouts/*.md）；
#   「进程展示」= 学生自己读到哪了，写 section_read 表（记录层）。
#   两张表/两个文件的职责要分清：
#     guide.json   —— 讲义长什么样（老师给的内容，学生改不了）
#     section_read —— 我学到哪了（每个学生自己一份，UNIQUE(section_id, member)）
# ---------------------------------------------------------------------------

def _guide() -> dict:
    """读讲义目录树。文件缺失时返回一个"只有标题占位"的空壳，页面不至于白屏。

    刻意**不走 `_read_json`**：它在文件缺失时会把 default 写盘，而这里的 default
    是 None —— 那会凭空造出一个内容为 `null` 的 guide.json，下次真跑
    build_handout_content.py 前，谁都看不出这文件是"没生成"还是"生成坏了"。
    """
    path = os.path.join(DATA, "guide.json")
    if not os.path.exists(path):
        return {"schema": 1, "note": "data/guide.json 还没生成，请跑 scripts/build_handout_content.py",
                "chapters": []}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        data = None
    if isinstance(data, dict) and data.get("chapters"):
        return data
    return {"schema": 1, "note": "data/guide.json 读不出来或没有章节，请重跑 scripts/build_handout_content.py",
            "chapters": []}


def _section_row(r) -> dict:
    return {
        "section_id": r["section_id"],
        "chapter": r["chapter"] or "",
        "book": r["book"] or "",
        "title": r["title"] or "",
        "status": r["status"] or "未读",
        "member": r["member"] or "",
        "updated_at": r["updated_at"],
    }


# 三种状态就是这把尺子的全部刻度。刻意不设「已复习」之类中间态：
# 学生自己填的进度越简单越不会骗自己。
SECTION_STATUS = ("未读", "在读", "已懂")


def api_guide(member: str = ""):
    """毕业设计指导页的全部数据：三章目录树 + 我的阅读进度 + 章节一的进度条。

    进度分母 = **讲义真正解析出来的小节数**（章节二/三没讲义 → 不参与分母），
    不是写死的常数 —— 老师哪天多发一章，进度条自己就变长了。
    """
    guide = _guide()
    conn = db.connect()
    rows = [_section_row(r) for r in conn.execute(
        "SELECT * FROM section_read" + (" WHERE member=?" if member else ""),
        ((member,) if member else ()))]

    by_id = {r["section_id"]: r for r in rows}
    for ch in guide.get("chapters") or []:
        total = done = 0
        for bk in ch.get("books") or []:
            bk_done = bk_total = 0
            for s in bk.get("sections") or []:
                rec = by_id.get(s["id"])
                s["status"] = rec["status"] if rec else "未读"
                s["updated_at"] = rec["updated_at"] if rec else ""
                bk_total += 1
                if s["status"] == "已懂":
                    bk_done += 1
            bk["done"], bk["total"] = bk_done, bk_total
            total += bk_total
            done += bk_done
        ch["done"], ch["total"] = done, total
        ch["percent"] = round(100.0 * done / total) if total else 0

    return {"guide": guide, "rows": rows,
            "stats": {"sections": sum(len(bk.get("sections") or [])
                                      for ch in guide.get("chapters") or []
                                      for bk in ch.get("books") or []),
                      "read": sum(1 for r in rows if r["status"] == "已懂")}}


def api_guide_read(payload: dict):
    """标一节「未读 / 在读 / 已懂」。同一个 (section_id, member) 只有一行，重复标就更新。"""
    payload = payload or {}
    sid = (payload.get("section_id") or "").strip()
    status = (payload.get("status") or "").strip()
    member = (payload.get("member") or "").strip()
    if not sid:
        raise _err(400, "section_id 必填", "请从指导页的小节标题上点状态，不要手工拼请求")
    if status not in SECTION_STATUS:
        raise _err(400, f"状态只能是 {'/'.join(SECTION_STATUS)}",
                   "这是学生自己的阅读进度，只记三档；要写别的请先改 SECTION_STATUS")

    # 小节必须真实存在于目录树里 —— 否则库里会攒下一堆点错了的孤儿行
    known = None
    guide = _guide()
    for ch in guide.get("chapters") or []:
        for bk in ch.get("books") or []:
            for s in bk.get("sections") or []:
                if s["id"] == sid:
                    known = (ch["id"], ch["title"], bk["title"], s["title"])
    if known is None:
        raise _err(404, f"讲义里没有这一节：{sid}", "目录树可能已重建，请刷新指导页")

    cid, ctitle, btitle, stitle = known
    conn = db.connect()
    conn.execute(
        "INSERT INTO section_read (section_id, chapter, book, title, status, member) "
        "VALUES (?,?,?,?,?,?) "
        "ON CONFLICT(section_id, member) DO UPDATE SET "
        "status=excluded.status, updated_at=datetime('now','localtime')",
        (sid, ctitle, btitle, stitle, status, member))
    conn.commit()
    return {"ok": True, "section_id": sid, "status": status, "chapter": cid,
            "member": member}


# ---------------------------------------------------------------------------
# 讲义 / 线性代数 / 拍照程序（2026-11-28 重构新增）
# ---------------------------------------------------------------------------
# 为什么这三块单独成段：重构后侧栏只剩「总览 / 讲义 / 线性代数 / 实验 / 工具」，
# 前三块是新骨架，实验页要调外部拍照程序。原「结果上传 / 协同同步」已按
# docs/decisions-工作台重构.md 的 D10 删除 —— 单人使用，不需要多端与冲突台账。


def api_handout():
    """讲义正文（真源 content/讲义/*.html → scripts/build_handout_content.py → 本文件）。"""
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
    """把本模块的接口挂到 app 上 —— server.py 里只调用一次。"""
    app.post("/api/learn/recite")(api_learn_recite)
    app.get("/api/learn/records")(api_learn_records)
    app.get("/api/guide")(api_guide)
    app.post("/api/guide/read")(api_guide_read)
    app.get("/api/handout")(api_handout)
    app.get("/api/algebra")(api_algebra)
