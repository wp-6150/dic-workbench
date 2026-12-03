# -*- coding: utf-8 -*-
"""API · 讲义与名词卡：handouts 增删改、引擎分析、草稿、发布（改资料层前先备份）。
"""
from __future__ import annotations

import json
import re

from typing import Optional

import db
import seed as _seed
import teacher as _teacher

from common import (
    _audit, _backup_data_file, _clean_draft, _confidence_of, _err, _read_json, _seq_of,
    _write_json, draft_row, handout_row, now)

def api_step_set(sid: str, payload: dict):
    st = payload.get("status")
    if st not in ("todo", "doing", "done", "blocked", "na"):
        raise _err(400, "status 不合法", "只能是 todo（没做）/ doing（在做）/ done（做完）/ blocked（卡住）/ na（不适用）之一")
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO step_progress(step_id,status,note,updated_at) VALUES(?,?,?,?) "
            "ON CONFLICT(step_id) DO UPDATE SET status=excluded.status,"
            "note=excluded.note, updated_at=excluded.updated_at",
            (sid, st, payload.get("note") or "", now()))
    return {"ok": True}


# ---------------------------------------------------------------------------
# API · 老师：放讲义 → 自动生成名词解释（费曼五段卡）→ 审阅发布 → 布置任务 / 实验
#
# 三条纪律：
#   1. 生成是**规则的组装**，不联网、不编内容；讲义里抽不到的段落留空，记进 needs
#   2. 发布 = 改资料层 → 先备份到 data/_backup/，再留一条 content_audit 台账
#   3. 同名词条**不许静默覆盖** → 自动改名「X（讲义补充）」，两份都留
# ---------------------------------------------------------------------------

def api_handouts():
    conn = db.connect()
    return [handout_row(r) for r in conn.execute(
        "SELECT * FROM handout ORDER BY seq DESC")]


def api_handout_save(payload: dict):
    """新建（不带 id）或更新（带 id）一份讲义。"""
    title = (payload.get("title") or "").strip()
    if not title:
        raise _err(400, "讲义标题必填", "学生是按标题找讲义的，请填一个明确的标题")
    part = (payload.get("part") or "A").strip().upper()
    if part not in ("A", "B", "C"):
        part = "A"
    body = payload.get("body") or ""
    files = payload.get("files") if isinstance(payload.get("files"), list) else []
    hid = (payload.get("id") or "").strip()
    with db.tx() as conn:
        if hid:
            if not conn.execute("SELECT 1 FROM handout WHERE id=?", (hid,)).fetchone():
                raise _err(404, "讲义不存在", "它可能已被删除；请刷新讲课台的讲义列表后重试")
            conn.execute(
                "UPDATE handout SET title=?,part=?,body=?,files=?,updated_at=? WHERE id=?",
                (title, part, body, json.dumps(files, ensure_ascii=False), now(), hid))
        else:
            seq = _seq_of(conn, "handout")
            hid = f"ho-{seq:04d}"
            conn.execute(
                "INSERT INTO handout(id,seq,title,part,body,files,author,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (hid, seq, title, part, body, json.dumps(files, ensure_ascii=False),
                 (payload.get("author") or "指导教师").strip(), now(), now()))
    return {"ok": True, "id": hid}


def api_handout_get(hid: str):
    conn = db.connect()
    row = conn.execute("SELECT * FROM handout WHERE id=?", (hid,)).fetchone()
    if not row:
        raise _err(404, "讲义不存在", "它可能已被删除；请刷新讲课台的讲义列表后重试")
    h = handout_row(row)
    h["drafts"] = [draft_row(r) for r in conn.execute(
        "SELECT * FROM term_draft WHERE handout_id=? ORDER BY seq", (hid,))]
    h["analysis"] = _teacher.analyze(h["body"])
    return h


def api_handout_delete(hid: str):
    """删讲义。**不连带删已发布的卡**（那些已经是资料层的东西了），只删草稿。"""
    with db.tx() as conn:
        conn.execute("DELETE FROM term_draft WHERE handout_id=? AND status='draft'", (hid,))
        conn.execute("DELETE FROM handout WHERE id=?", (hid,))
    return {"ok": True}


def api_teacher_analyze(payload: dict):
    """预览：这份讲义看上去能抽出什么（不落库，边写边看）。"""
    return _teacher.analyze(payload.get("body") or payload.get("text") or "")


def api_handout_generate(hid: str):
    """跑一遍引擎，把候选术语变成草稿。重复点不会产生重复卡。

    同名检测在这里就做掉 —— 讲义里讲了学生已经学过、名词页上已有的术语时，
    不是默默再塞一张重复卡，而是把那张卡的 id 记进 `dup_with`，交给老师选：
    **合并进已有卡**（只补它空着的段落） / 另存为新卡 / 丢弃。
    """
    conn = db.connect()
    row = conn.execute("SELECT * FROM handout WHERE id=?", (hid,)).fetchone()
    if not row:
        raise _err(404, "讲义不存在", "它可能已被删除；请刷新讲课台的讲义列表后重试")
    h = handout_row(row)
    cards = _teacher.generate(h["body"], part=h["part"], handout_id=hid)
    if not cards:
        return {"ok": True, "created": 0, "skipped": 0, "dups": [],
                "hint": "这份讲义里没抽到可定义的术语。试试给小节加标题（## 术语名），"
                        "或写成「X 是 …」的完整句子 —— 引擎只搬运讲义里已经写着的话。"}
    existing = _read_json("terms.json", _seed.DEFAULT_TERMS)
    by_name = {}
    if isinstance(existing, list):
        for t in existing:
            by_name.setdefault(str(t.get("term", "")).strip(), t)

    created, dups = 0, []
    with db.tx() as c:
        exist = {r["term"] for r in c.execute(
            "SELECT term FROM term_draft WHERE handout_id=?", (hid,))}
        seq = _seq_of(c, "term_draft")
        for cd in cards:
            if cd["term"] in exist:
                continue
            dup = by_name.get(cd["term"])
            dup_id = str(dup.get("id", "")) if isinstance(dup, dict) else ""
            did = f"td-{seq:04d}"
            seq += 1
            created += 1
            if dup_id:
                dups.append({"term": cd["term"], "dup_with": dup_id,
                             "draft": did, "existing_title": dup.get("term", "")})
            c.execute(
                "INSERT INTO term_draft(id,seq,handout_id,part,grp,term,en,prereq,def,plain,analogy,"
                "formula,code,quiz,quiz_auto,evidence,coverage,needs,confidence,origin,status,"
                "dup_with,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (did, seq - 1, hid, cd["part"], cd["grp"], cd["term"], cd["en"],
                 json.dumps(cd["prereq"], ensure_ascii=False),
                 cd["def"], cd["plain"], "",
                 cd["formula"], cd["code"], cd["quiz"],
                 1 if cd["quiz_auto"] else 0,
                 json.dumps(cd["evidence"], ensure_ascii=False),
                 cd["coverage"], json.dumps(cd["needs"], ensure_ascii=False),
                 cd["confidence"], "auto", "draft", dup_id, now(), now()))
        c.execute("UPDATE handout SET gen_count=?, updated_at=? WHERE id=?", (created, now(), hid))
    return {"ok": True, "created": created, "skipped": len(cards) - created, "dups": dups}





def api_drafts(status: str = "", handout_id: str = "", part: str = ""):
    q = "SELECT * FROM term_draft WHERE 1=1"
    args: list = []
    if status:
        q += " AND status=?"
        args.append(status)
    if handout_id:
        q += " AND handout_id=?"
        args.append(handout_id)
    if part:
        q += " AND part=?"
        args.append(part)
    q += " ORDER BY seq"
    return [draft_row(r) for r in db.connect().execute(q, args)]


def api_draft_create(payload: dict):
    """老师自己手写一张卡（不靠引擎）。"""
    f = _clean_draft(payload)
    cov, needs, conf = _confidence_of(f["def"], f["plain"], f["formula"],
                                      f["code"], f["quiz"])
    hid = (payload.get("handout_id") or "").strip()
    with db.tx() as c:
        seq = _seq_of(c, "term_draft")
        did = f"td-{seq:04d}"
        c.execute(
            "INSERT INTO term_draft(id,seq,handout_id,part,grp,term,en,prereq,def,plain,analogy,"
            "formula,code,quiz,quiz_auto,evidence,coverage,needs,confidence,origin,status,"
            "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (did, seq, hid, f["part"], f["grp"], f["term"], f["en"],
             json.dumps(f["prereq"], ensure_ascii=False),
             f["def"], f["plain"], "", f["formula"], f["code"], f["quiz"], 0,
             json.dumps({"manual": True}, ensure_ascii=False),
             cov, json.dumps(needs, ensure_ascii=False), conf, "manual", "draft",
             now(), now()))
    return {"ok": True, "id": did, "coverage": cov, "confidence": conf, "needs": needs}


def api_draft_update(did: str, payload: dict):
    conn = db.connect()
    if not conn.execute("SELECT 1 FROM term_draft WHERE id=?", (did,)).fetchone():
        raise _err(404, "草稿不存在", "它可能已被删除或已发布；请刷新讲课台的草稿列表后重试")
    f = _clean_draft(payload)
    cov, needs, conf = _confidence_of(f["def"], f["plain"], f["formula"],
                                      f["code"], f["quiz"])
    with db.tx() as c:
        c.execute(
            "UPDATE term_draft SET part=?,grp=?,term=?,en=?,prereq=?,def=?,plain=?,"
            "formula=?,code=?,quiz=?,coverage=?,needs=?,confidence=?,updated_at=? WHERE id=?",
            (f["part"], f["grp"], f["term"], f["en"],
             json.dumps(f["prereq"], ensure_ascii=False),
             f["def"], f["plain"], f["formula"], f["code"], f["quiz"],
             cov, json.dumps(needs, ensure_ascii=False), conf, now(), did))
    return {"ok": True, "coverage": cov, "confidence": conf, "needs": needs}


def _merge_into(card: dict, d: dict) -> list:
    """把讲义抽到的内容，补进已有卡**空着的**段落。老师原稿已有的内容一律不动。"""
    filled = []
    for k in ("def", "plain", "formula", "code", "quiz"):
        if not (card.get(k) or "").strip() and (d.get(k) or "").strip():
            card[k] = d[k]
            filled.append(k)
    src = card.get("source")
    if not isinstance(src, dict):
        src = {}
        card["source"] = src
    lst = src.setdefault("teacher_handouts", [])
    if isinstance(lst, list):
        lst.append({"handout": d.get("handout_id") or "", "draft": d["id"],
                    "at": now(), "filled": filled})
    return filled


def _do_publish(conn, rows: list, mode: str = "rename") -> dict:
    """把草稿写进 data/terms.json。备份 → 追加（或合并）→ 台账，一步不少。

    mode：
      rename —— 默认。同名的另存为新卡「X（讲义补充）」，两份都留
      merge  —— 同名的**补进那张卡空着的段落**（已写的一律不动）
      skip   —— 同名的直接跳过
    """
    terms = _read_json("terms.json", _seed.DEFAULT_TERMS)
    if not isinstance(terms, list):
        terms = []
    by_name: dict = {}
    for t in terms:
        by_name.setdefault(str(t.get("term", "")).strip(), t)
    maxn = 0
    for t in terms:
        m = re.fullmatch(r"t(\d+)", str(t.get("id", "")))
        if m:
            maxn = max(maxn, int(m.group(1)))

    pub, merged, skipped, renamed = [], [], [], []
    for d in rows:
        name = d["term"]
        dup = by_name.get(name)
        if dup is not None and mode == "skip":
            skipped.append(name)
            continue
        if dup is not None and mode == "merge":
            filled = _merge_into(dup, d)
            conn.execute("UPDATE term_draft SET status='published', published_id=?, updated_at=?"
                         " WHERE id=?", (str(dup.get("id", "")), now(), d["id"]))
            merged.append({"draft": d["id"], "tid": str(dup.get("id", "")), "term": name,
                           "filled": filled, "handout": d.get("handout_id") or ""})
            continue
        if dup is not None:
            i = 1
            while True:
                cand = f"{name}（讲义补充）" if i == 1 else f"{name}（讲义补充{i}）"
                if cand not in by_name:
                    break
                i += 1
            renamed.append(f"{name} → {cand}")
            name = cand
        maxn += 1
        tid = f"t{maxn:02d}"
        card = {
            "id": tid, "part": d["part"], "group": d["grp"] or "讲义提取",
            "term": name, "en": d["en"], "prereq": d["prereq"],
            "def": d["def"], "plain": d["plain"], "formula": d["formula"],
            "code": d["code"], "quiz": d["quiz"],
            "source": {"from": "teacher", "handout": d.get("handout_id") or "",
                       "draft": d["id"], "at": now(),
                       "coverage": d["coverage"], "needs": d["needs"]},
        }
        terms.append(card)
        by_name[name] = card
        pub.append({"draft": d["id"], "tid": tid, "term": name,
                    "handout": d.get("handout_id") or ""})

    if not pub and not merged:
        return {"published": [], "merged": [], "skipped": skipped,
                "backup": "", "renamed": renamed}
    backup = _backup_data_file("terms.json")
    _write_json("terms.json", terms)
    for p in pub:
        conn.execute("UPDATE term_draft SET status='published', published_id=?, updated_at=?"
                     " WHERE id=?", (p["tid"], now(), p["draft"]))
        _audit(conn, "publish_term", "data/terms.json", p["tid"], p["handout"], backup,
               f"发布名词卡「{p['term']}」（{len(terms)} 条总计）")
    for m in merged:
        _audit(conn, "merge_term", "data/terms.json", m["tid"], m["handout"], backup,
               f"讲义内容并入已有卡「{m['term']}」，补了 "
               f"{'、'.join(m['filled']) if m['filled'] else '（该卡五段已齐，无可补段）'}")
    return {"published": pub, "merged": merged, "skipped": skipped,
            "backup": backup, "renamed": renamed}


def api_draft_publish(did: str, payload: Optional[dict] = None):
    mode = ((payload or {}).get("mode") or "rename").strip()
    if mode not in ("rename", "merge", "skip"):
        mode = "rename"
    conn = db.connect()
    row = conn.execute("SELECT * FROM term_draft WHERE id=?", (did,)).fetchone()
    if not row:
        raise _err(404, "草稿不存在", "它可能已被删除或已发布；请刷新讲课台的草稿列表后重试")
    if row["status"] == "published":
        raise _err(400, f"这张卡已经发布过了（{row['published_id']}）", "要改内容请去 data/terms.json 里那张卡上改，别重复发布")
    with db.tx() as c:
        r = _do_publish(c, [draft_row(row)], mode)
    if mode == "merge" and r.get("merged") and not r["merged"][0]["filled"]:
        r["hint"] = "那张卡五段已经填满了，这次没有可补的段落 —— 若讲义确实讲得不同，"\
                    "请改用「另存为新卡」。"
    return {"ok": True, "mode": mode, **r}


def api_draft_publish_batch(payload: dict):
    ids = payload.get("ids") or []
    if not isinstance(ids, list) or not ids:
        raise _err(400, "请先勾选要发布的草稿", "在草稿列表里勾上要发布的那几张，再点「发布」")
    mode = (payload.get("mode") or "rename").strip()
    if mode not in ("rename", "merge", "skip"):
        mode = "rename"
    conn = db.connect()
    marks = ",".join("?" * len(ids))
    rows = [draft_row(r) for r in conn.execute(
        f"SELECT * FROM term_draft WHERE id IN ({marks}) AND status='draft'", ids)]
    if not rows:
        raise _err(400, "选中的草稿都已发布或已丢弃", "只有「待审」状态的草稿能发布；请刷新列表后重新勾选")
    with db.tx() as c:
        r = _do_publish(c, rows, mode)
    return {"ok": True, "mode": mode, **r}


def api_draft_discard(did: str):
    with db.tx() as c:
        c.execute("UPDATE term_draft SET status='discarded', updated_at=? WHERE id=?",
                  (now(), did))
    return {"ok": True}


def api_draft_delete(did: str):
    with db.tx() as c:
        c.execute("DELETE FROM term_draft WHERE id=?", (did,))
    return {"ok": True}


def register(app) -> None:
    """把本模块的接口挂到 app 上 —— server.py 里只调用一次。"""
    app.post("/api/steps/{sid}")(api_step_set)
