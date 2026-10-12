#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""DIC 课设工作台 · 本地服务（单文件 FastAPI）

设计纪律（照抄英语工作台，理由一致）：
  · 无构建链：前端是原生 HTML/CSS/JS，不引任何 npm 依赖，十几二十年后还能跑。
  · 离线可用：不发出任何外部请求，断网照跑。
  · 资料 / 记录分离：资料在 data/*.json，记录在 dic.db。
  · 实验板块**初始为空**，内容由使用者自己添加（项目名称 / 流程 / 实验数据 / 结果）。

启动：  python app/server.py            （默认 http://127.0.0.1:8770）
        python app/server.py --port 8123
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import mimetypes
import re
import shutil
import sys
import tempfile
import uuid
from datetime import datetime
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form
from fastapi.responses import JSONResponse, FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

# 讲义配图里有 .webp（迭代20 换回正确的那份 docx 后出现的）。
# Python 的 mimetypes 认不出 webp（guess_type('a.webp') → (None, None)），
# Starlette 的 StaticFiles 会把认不出的类型发成 application/octet-stream，
# 而浏览器对 octet-stream 的 <img> 是**拒绝渲染**的 —— 图会变成裂图标。
# 一行注册，零依赖。
mimetypes.add_type("image/webp", ".webp")

import seed as _seed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402
import docx_ingest as _docx_ingest  # noqa: E402
import learn as _learn  # noqa: E402
import teacher as _teacher  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, "app", "static")
DATA = os.path.join(ROOT, "data")
UPLOADS = os.path.join(ROOT, "uploads")
HANDOUTS = os.path.join(ROOT, "handouts")
OUT = os.path.join(ROOT, "out")

# 本次进程实际监听的端口（main() 解析完 --port 后赋值）。
# 为什么要有这个变量：/api/lan 要把"同学该用哪个地址"告诉前端，
# 那个端口是**运行期事实**，不是常量 —— 写死 8770 的话，一旦用 `启动.bat --port 8123`
# 启动，页面上给同学的地址就是打不开的（迭代09 · UX-09-01）。
_LISTEN_PORT = 8770

app = FastAPI(title="DIC 课设工作台", docs_url=None, redoc_url=None)


# ---------------------------------------------------------------------------
# 统一的失败提示口径（迭代17 · P3-3）
# ---------------------------------------------------------------------------
# 规则只有一条：**说清楚出了什么事 + 下一步怎么办**，两者用「 —— 」隔开。
# 为什么非要两段：这个工作台的三个人都只见过界面、没读过代码，报错只说
# "参数引用必填" 会让人去猜"那我该填什么"；只说"请填一个路径" 又不知道刚才错在哪。
# 前端 `data.js` 把 `detail` 原样弹成 toast，所以这里写成一句人话就能直接用。
#
# 纪律：`app/server.py` 里**不许再直接 `raise HTTPException`** ——
# 一律走 `_err()`，由 `scripts/smoke_api.py` 的「错误口径」断言机器把关。
def _err(status: int, what: str, todo: str) -> HTTPException:
    """构造一条两段式错误：出了什么事 —— 下一步怎么办。"""
    return HTTPException(status, f"{what} —— {todo}")


# ---------------------------------------------------------------------------
# 资料层：data/*.json（可以随时重新生成，不含任何记录）
# ---------------------------------------------------------------------------


def _read_json(name: str, default: Any) -> Any:
    path = os.path.join(DATA, name)
    if not os.path.exists(path):
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(default, f, ensure_ascii=False, indent=2)
        except OSError:
            pass
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return default


def _write_json(name: str, obj: Any) -> None:
    path = os.path.join(DATA, name)
    os.makedirs(DATA, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _jloads(s: Any, default: Any) -> Any:
    if s in (None, ""):
        return default
    if isinstance(s, (list, dict)):
        return s
    try:
        return json.loads(s)
    except (json.JSONDecodeError, TypeError):
        return default


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VER_RE = re.compile(r"^v\d+(\.\d+)*$")


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def archive_path(lab_type: str, member: str, date: str, version: str) -> str:
    """归档路径自动拼接 —— 不许手填（② 页的硬规则）。"""
    safe = lambda s: re.sub(r"[^\w\-.\u4e00-\u9fff]+", "-", (s or "unknown")).strip("-. ")
    return f"results/{safe(lab_type)}/{safe(member)}/{safe(date)}_{safe(version)}/"


def lab_row(r) -> dict:
    d = dict(r)
    for k in ("steps", "data", "results", "tags"):
        d[k] = _jloads(d.get(k), [])
    return d


def upload_row(r) -> dict:
    d = dict(r)
    d["files"] = _jloads(d.get("files"), [])
    return d


# ---- 老师模块：行转换 + 「改资料」的安全动作 -------------------------------

def handout_row(r) -> dict:
    d = dict(r)
    d["files"] = _jloads(d.get("files"), [])
    return d


def draft_row(r) -> dict:
    d = dict(r)
    for k in ("prereq", "needs"):
        d[k] = _jloads(d.get(k), [])
    d["evidence"] = _jloads(d.get("evidence"), {})
    d["quiz_auto"] = bool(d.get("quiz_auto"))
    return d


def task_row(r) -> dict:
    d = dict(r)
    d["steps"] = _jloads(d.get("steps"), [])
    return d


def _seq_of(conn, table: str) -> int:
    """取下一序号。表名只可能是下面几处常量，不来自输入。"""
    return int(conn.execute(
        f"SELECT COALESCE(MAX(seq),0)+1 s FROM {table}").fetchone()["s"])


def _backup_data_file(name: str) -> str:
    """改资料层之前先备份 —— 这是《数据质量记录》流程的第一条铁律。"""
    src = os.path.join(DATA, name)
    if not os.path.exists(src):
        return ""
    bdir = os.path.join(DATA, "_backup")
    os.makedirs(bdir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = f"{name}.bak-{stamp}"
    shutil.copy2(src, os.path.join(bdir, dest))
    return f"_backup/{dest}"


def _audit(conn, action: str, target: str, ref: str = "", source: str = "",
           backup: str = "", detail: str = "", actor: str = "teacher") -> None:
    conn.execute(
        "INSERT INTO content_audit(action,target,ref,source,backup,detail,actor,created_at)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (action, target, ref, source, backup, detail, actor, now()))


def _clean_draft(payload: dict) -> dict:
    term = (payload.get("term") or "").strip()
    if not term:
        raise _err(400, "术语名必填", "请填一个学生能看懂的术语名，再点保存")
    part = (payload.get("part") or "A").strip().upper()
    if part not in ("A", "B", "C"):
        part = "A"
    def txt(k):
        return (payload.get(k) or "").strip()
    return {
        "part": part,
        "grp": txt("grp") or "讲义提取",
        "term": term,
        "en": txt("en"),
        "prereq": payload.get("prereq") if isinstance(payload.get("prereq"), list) else [],
        "def": txt("def"), "plain": txt("plain"),
        "formula": txt("formula"), "code": txt("code"), "quiz": txt("quiz"),
    }


def _confidence_of(d, plain, formula, code, quiz) -> tuple[int, list, str]:
    """覆盖度与缺失段 —— 抽不到的段落如实标出来，不拿模板话术填满。

    卡片模型是「定义 + 通俗化解释」（见 GLOSSARY.md 名词解释）：
    `def` 由引擎从讲义抽（`X：Y` / `X 是指 Y`），`plain` 由人手写。
    两者都进 needs/coverage —— `plain` 引擎**永远留空**，所以草稿必然带一条 needs，
    这正是"抽完必须有人工复核"的可视化信号，不是缺陷。
    `analogy` 已废除，不再参与计算。
    """
    needs = [k for k, v in (("def", d), ("plain", plain),
                            ("formula", formula), ("code", code)) if not v]
    coverage = sum(1 for v in (d, plain, formula, code, quiz) if v)
    conf = "high" if coverage >= 4 and not needs else ("mid" if coverage >= 3 else "low")
    return coverage, needs, conf


# ---------------------------------------------------------------------------
# API · 基础
# ---------------------------------------------------------------------------

@app.get("/api/health")
def api_health():
    return db.health()


@app.get("/api/bootstrap")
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


@app.get("/api/overview")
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


# ---------------------------------------------------------------------------
# API · 实验（唯一由使用者填内容的板块；初始为空）
# ---------------------------------------------------------------------------

@app.get("/api/labs")
def api_labs():
    conn = db.connect()
    return [lab_row(r) for r in conn.execute("SELECT * FROM lab ORDER BY seq, created_at")]


def _next_seq(conn) -> int:
    r = conn.execute("SELECT COALESCE(MAX(seq),0)+1 s FROM lab").fetchone()
    return int(r["s"])


def _clean_lab(payload: dict) -> dict:
    def arr(key):
        v = payload.get(key) or []
        return v if isinstance(v, list) else []

    name = (payload.get("name") or "").strip()
    if not name:
        raise _err(400, "项目名称必填", "实验列表按名称区分，请填一个能认出来的名字")
    status = payload.get("status") or "planned"
    if status not in ("planned", "running", "done", "blocked", "dropped"):
        status = "planned"
    part = (payload.get("part") or "A").strip().upper()
    if part not in ("A", "B", "C"):
        part = "A"
    return {
        "part": part,
        "name": name,
        "goal": (payload.get("goal") or "").strip(),
        "method": (payload.get("method") or "").strip(),
        "steps": arr("steps"),
        "data": arr("data"),
        "results": arr("results"),
        "status": status,
        "owner": (payload.get("owner") or "").strip(),
        "tags": arr("tags"),
    }


@app.post("/api/labs")
def api_lab_create(payload: dict):
    f = _clean_lab(payload)
    origin = (payload.get("origin") or "self").strip()
    if origin not in ("self", "teacher"):
        origin = "self"
    with db.tx() as conn:
        seq = _next_seq(conn)
        lid = f"lab-{seq:04d}"
        conn.execute(
            "INSERT INTO lab(id,seq,part,name,goal,method,steps,data,results,status,owner,tags,"
            "origin,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (lid, seq, f["part"], f["name"], f["goal"], f["method"],
             json.dumps(f["steps"], ensure_ascii=False),
             json.dumps(f["data"], ensure_ascii=False),
             json.dumps(f["results"], ensure_ascii=False),
             f["status"], f["owner"], json.dumps(f["tags"], ensure_ascii=False),
             origin, now(), now()),
        )
    return {"ok": True, "id": lid, "origin": origin}


@app.put("/api/labs/{lid}")
def api_lab_update(lid: str, payload: dict):
    conn = db.connect()
    if not conn.execute("SELECT 1 FROM lab WHERE id=?", (lid,)).fetchone():
        raise _err(404, "实验不存在", "它可能已被删除；请刷新页面后重试")
    f = _clean_lab(payload)
    with db.tx() as c:
        c.execute(
            "UPDATE lab SET part=?,name=?,goal=?,method=?,steps=?,data=?,results=?,status=?,owner=?,"
            "tags=?,updated_at=? WHERE id=?",
            (f["part"], f["name"], f["goal"], f["method"],
             json.dumps(f["steps"], ensure_ascii=False),
             json.dumps(f["data"], ensure_ascii=False),
             json.dumps(f["results"], ensure_ascii=False),
             f["status"], f["owner"], json.dumps(f["tags"], ensure_ascii=False),
             now(), lid),
        )
    return {"ok": True, "id": lid}


@app.delete("/api/labs/{lid}")
def api_lab_delete(lid: str):
    with db.tx() as conn:
        conn.execute("DELETE FROM lab WHERE id=?", (lid,))
    return {"ok": True}


@app.get("/api/labs/export")
def api_labs_export():
    """导出为可入库的 labs.json（跨机同步用）。"""
    conn = db.connect()
    labs = [lab_row(r) for r in conn.execute("SELECT * FROM lab ORDER BY seq")]
    payload = {"kind": "dic-workbench-labs", "version": 1,
               "exported_at": now(), "count": len(labs), "labs": labs}
    _write_json("labs.json", payload)
    path = os.path.join(DATA, "labs.json")
    return FileResponse(path, media_type="application/json",
                        filename="labs.json")


@app.post("/api/labs/import")
def api_labs_import(payload: dict):
    """导入：合并策略是「按 name 判重，冲突两份都留」，绝不静默覆盖。"""
    incoming = payload.get("labs") if isinstance(payload, dict) else payload
    if not isinstance(incoming, list):
        raise _err(400, "文件格式不对（需要 {labs:[...]} 或 [...]）", "请用实验页「导出 labs.json」导出的那份原样导入，不要手工改结构")
    added, skipped, conflicted = 0, 0, []
    with db.tx() as conn:
        existing = {r["name"]: r["id"] for r in conn.execute("SELECT id,name FROM lab")}
        seq = _next_seq(conn)
        for item in incoming:
            if not isinstance(item, dict):
                continue
            name = (item.get("name") or "").strip()
            if not name:
                continue
            if name in existing:
                # 同名 → 不覆盖，加后缀另存，并登记冲突
                newname = f"{name}（导入副本）"
                while newname in existing:
                    newname += "*"
                f = _clean_lab({**item, "name": newname})
                lid = f"lab-{seq:04d}"
                seq += 1
                conn.execute(
                    "INSERT INTO lab(id,seq,part,name,goal,method,steps,data,results,status,owner,"
                    "tags,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (lid, seq, f["part"], f["name"], f["goal"], f["method"],
                     json.dumps(f["steps"], ensure_ascii=False),
                     json.dumps(f["data"], ensure_ascii=False),
                     json.dumps(f["results"], ensure_ascii=False),
                     f["status"], f["owner"], json.dumps(f["tags"], ensure_ascii=False),
                     now(), now()))
                conn.execute(
                    "INSERT INTO conflict(kind,path,field,ours,theirs,members,resolution,"
                    "decided_by,decided_at,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    ("param", f"labs/{name}", "name", name, newname,
                     json.dumps(["import"]), "kept_both", "import", now(), now()))
                conflicted.append(name)
            else:
                f = _clean_lab(item)
                lid = f"lab-{seq:04d}"
                conn.execute(
                    "INSERT INTO lab(id,seq,part,name,goal,method,steps,data,results,status,owner,"
                    "tags,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (lid, seq, f["part"], f["name"], f["goal"], f["method"],
                     json.dumps(f["steps"], ensure_ascii=False),
                     json.dumps(f["data"], ensure_ascii=False),
                     json.dumps(f["results"], ensure_ascii=False),
                     f["status"], f["owner"], json.dumps(f["tags"], ensure_ascii=False),
                     now(), now()))
                existing[name] = lid
                seq += 1
                added += 1
    return {"ok": True, "added": added, "skipped": skipped, "conflicted": conflicted}


# ---------------------------------------------------------------------------
# 启动期把 data/labs.json 灌进 lab 表
# ---------------------------------------------------------------------------
# 为什么需要它：dic.db 被 .gitignore 排除（见 .gitignore 的 `dic.db`），而
# data/labs.json 是进 Git 的。没有这一步，换台机器 clone 下来实验页就是空的 ——
# 明明实验数据在仓库里躺着。这和讲义采用的规矩是同一条：
#     文件（data/labs.json）为准，数据库（dic.db）只当缓存。
#
# 与讲义不同的是它**只在首跑时执行一次**，并在 app_meta 里记下标记：
# 学生在页面上删掉一个实验，重启后不该又冒出来。想重新导入用实验页的「导入」按钮。
#
# 只在本表为空时导入 —— 表里已经有数据时导入会走「同名另存为副本」那条路，
# 等于把同一份实验灌两遍。

LABS_SEED_KEY = "labs_seeded"


def _bootstrap_labs() -> None:
    path = os.path.join(DATA, "labs.json")
    if not os.path.exists(path):
        return
    with db.tx() as conn:
        done = conn.execute("SELECT value FROM app_meta WHERE key=?",
                            (LABS_SEED_KEY,)).fetchone()
        if done:
            return
        if conn.execute("SELECT COUNT(*) n FROM lab").fetchone()["n"]:
            # 库里已有实验（比如老师手动建的）→ 不灌，但也记上标记免得以后重复判断
            conn.execute("INSERT INTO app_meta(key,value) VALUES(?,?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                         (LABS_SEED_KEY, "skipped:库中已有实验"))
            return
        try:
            with open(path, encoding="utf-8") as f:
                payload = json.load(f)
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            return
        items = payload.get("labs") if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            return
        seq, added = _next_seq(conn), 0
        for item in items:
            if not isinstance(item, dict):
                continue
            try:
                f = _clean_lab(item)
            except Exception:
                continue          # 名称缺失等脏记录跳过，不让一份坏数据挡住整个启动
            lid = f"lab-{seq:04d}"
            conn.execute(
                "INSERT INTO lab(id,seq,part,name,goal,method,steps,data,results,status,owner,"
                "tags,origin,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (lid, seq, f["part"], f["name"], f["goal"], f["method"],
                 json.dumps(f["steps"], ensure_ascii=False),
                 json.dumps(f["data"], ensure_ascii=False),
                 json.dumps(f["results"], ensure_ascii=False),
                 f["status"], f["owner"], json.dumps(f["tags"], ensure_ascii=False),
                 # 这份 labs.json 是随课程发的 3 个算例实验（三角化 / 去畸变 / 重投影误差），
                 # 所以缺 origin 时按「老师发布」算 —— 学生自己新建的走页面上那个按钮，
                 # 会被标成「我建的」，两种来源在「我的实验」页上分得开。
                 item.get("origin") or "teacher", now(), now()))
            seq += 1
            added += 1
        conn.execute("INSERT INTO app_meta(key,value) VALUES(?,?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     (LABS_SEED_KEY, f"imported:{added}"))
    if added:
        print(f"  实验引导      从 data/labs.json 导入 {added} 条（首次运行）")


# ---------------------------------------------------------------------------
# 启动期把 handouts/<日期>/*.md 灌进 handout 表
# ---------------------------------------------------------------------------
# 与 labs 完全同一条道理，而且更严重：讲义是**全班都要看的那份内容**。
# handouts/*.md 进 Git，dic.db 不进 —— 没有这一步，换台机器 clone 下来
# 「讲义与附件」页就是空的。
#
# 为什么不能只靠 scripts/build_handout.py：那个脚本要从**原始 docx** 转
# （6.3 MB 二进制，被 .gitignore 排除），clone 机器上根本没有那个文件。
# 所以这里直接读 md —— 它已经是转换结果，frontmatter 里有 title/part，
# 正文就是 frontmatter 之后的部分。
#
# 只在 handout 表为空时导入，并在 app_meta 记标记：老师在页面上改过讲义之后，
# 不该在下次重启时被仓库里的旧 md 覆盖回去。

HANDOUT_SEED_KEY = "handout_seeded"


def _bootstrap_handouts() -> None:
    folder = os.path.join(HANDOUTS, "2026-10-07")
    if not os.path.isdir(folder):
        return
    with db.tx() as conn:
        if conn.execute("SELECT value FROM app_meta WHERE key=?",
                        (HANDOUT_SEED_KEY,)).fetchone():
            return
        if conn.execute("SELECT COUNT(*) n FROM handout").fetchone()["n"]:
            conn.execute("INSERT INTO app_meta(key,value) VALUES(?,?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                         (HANDOUT_SEED_KEY, "skipped:库中已有讲义"))
            return
        added = 0
        for fn in sorted(os.listdir(folder)):
            if not fn.lower().endswith(".md"):
                continue
            try:
                with open(os.path.join(folder, fn), encoding="utf-8") as f:
                    raw = f.read()
            except OSError:
                continue
            meta, body = _parse_frontmatter(raw)
            if not body.strip():
                continue
            hid = f"ho-{added + 1:04d}"
            rel = f"handouts/2026-10-07/{fn}"
            conn.execute(
                "INSERT INTO handout(id,seq,title,part,body,files,author,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (hid, added + 1, meta.get("title") or fn.rsplit(".", 1)[0],
                 meta.get("part") or "A", body,
                 json.dumps([{"name": meta.get("source") or fn, "rel": rel,
                              "size": os.path.getsize(os.path.join(folder, fn))}],
                            ensure_ascii=False),
                 meta.get("author") or "指导教师", now(), now()))
            added += 1
        conn.execute("INSERT INTO app_meta(key,value) VALUES(?,?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                     (HANDOUT_SEED_KEY, f"imported:{added}"))
    if added:
        print(f"  讲义引导      从 handouts/ 导入 {added} 份（首次运行）")


def _parse_frontmatter(raw: str) -> tuple:
    """`---` 之间一行一个 `key: value`；返回 (meta, 正文)。

    与 scripts/build_handout.py 的 frontmatter() 是同一套极简格式（不用 YAML ——
    项目不允许引新依赖，wheels/ 里没有 PyYAML）。没有 frontmatter 时原样返回。
    """
    if not raw.startswith("---"):
        return {}, raw
    end = raw.find("\n---", 3)
    if end < 0:
        return {}, raw
    meta = {}
    for line in raw[3:end].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, raw[end + 4:].lstrip("\n")


# ---------------------------------------------------------------------------
# API · 上传 / 冲突 / 同步 / 步骤
# ---------------------------------------------------------------------------

@app.get("/api/params-refs")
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


@app.get("/api/uploads")
def api_uploads():
    conn = db.connect()
    return [upload_row(r) for r in conn.execute(
        "SELECT * FROM upload_log ORDER BY id DESC LIMIT 200")]


@app.post("/api/uploads/preview")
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


@app.post("/api/uploads")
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


@app.post("/api/uploads/file")
async def api_upload_file(file: UploadFile = File(...),
                          lab_type: str = Form("results"),
                          member: str = Form("A"),
                          date: str = Form(""),
                          version: str = Form("v1.0")):
    """真实落盘：uploads/<实验类型>/<成员>/<日期>_<版本>/<原文件名>"""
    date = date or datetime.now().strftime("%Y-%m-%d")
    if member not in ("A", "B", "C"):
        raise _err(400, "成员必须是 A / B / C", "请重新选择上传人再提交")
    folder = os.path.join(UPLOADS, archive_path(lab_type, member, date, version).rstrip("/"))
    os.makedirs(folder, exist_ok=True)
    raw = await file.read()
    sha = hashlib.sha256(raw).hexdigest()
    dest = os.path.join(folder, os.path.basename(file.filename or "unnamed.bin"))
    with open(dest, "wb") as f:
        f.write(raw)
    rel = os.path.relpath(dest, ROOT).replace("\\", "/")
    return {"ok": True, "rel": rel, "sha256": sha, "size": len(raw), "name": os.path.basename(dest)}


@app.get("/api/conflicts")
def api_conflicts():
    conn = db.connect()
    return [dict(r) for r in conn.execute("SELECT * FROM conflict ORDER BY id DESC")]


@app.post("/api/conflicts/{cid}/resolve")
def api_conflict_resolve(cid: int, payload: dict):
    res = payload.get("resolution") or "manual"
    if res not in ("kept_both", "taken_newer", "manual"):
        raise _err(400, "resolution 不合法", "只能选 kept_both（两份都留）/ taken_newer（取较新）/ manual（人工）之一")
    with db.tx() as conn:
        conn.execute(
            "UPDATE conflict SET resolution=?, decided_by=?, decided_at=? WHERE id=?",
            (res, payload.get("decided_by") or "manual", now(), cid))
    return {"ok": True}


@app.get("/api/sync")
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


@app.post("/api/feedback")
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


@app.get("/api/feedback")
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


@app.post("/api/feedback/{fid}/status")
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


@app.get("/api/lan")
def api_lan():
    """给前端展示：同一校园网的同学可以用哪些地址访问本工作台。

    端口取 `_LISTEN_PORT`（main() 里按 --port 赋的真值），不是字面量 8770 ——
    换端口启动时，页面上的地址必须跟着换，否则同学按提示连不上。
    `ifaces` 比 `ips` 多两件事：**网卡友好名**与**推荐标记**（见 `_lan_ifaces()`）。
    """
    items = _lan_ifaces()
    return {"ips": [x["ip"] for x in items], "ifaces": items, "port": _LISTEN_PORT}


@app.get("/api/export/dossier")
def api_export_dossier():
    """一键导出交付包（zip）：实验记录 JSON + 上传台账 CSV + 自动生成的交付说明。
    赶工场景：点一个按钮，拿到一个能直接交上去、也能给老师看的文件。"""
    import csv
    import io
    import zipfile
    from fastapi.responses import Response

    conn = db.connect()
    labs = [lab_row(r) for r in conn.execute(
        "SELECT * FROM lab ORDER BY seq, created_at")]
    uploads = [upload_row(r) for r in conn.execute(
        "SELECT * FROM upload_log ORDER BY id DESC")]
    course = _read_json("course.json", _seed.DEFAULT_COURSE)
    steps = [dict(r) for r in conn.execute("SELECT * FROM step_progress")]
    state_of = {s["step_id"]: s["status"] for s in steps}

    # ---- 00 交付说明（自动汇总，Markdown）----
    done = sum(1 for s in steps if s["status"] == "done")
    total_steps = sum(len(v) for v in _seed.DEFAULT_FLOWS.values())
    buf = io.StringIO()
    buf.write(f"# {course.get('title', 'DIC 课设')} · 交付摘要\n\n")
    buf.write(f"- 导出时间：{now()}\n")
    buf.write(f"- 流程完成度：{done}/{total_steps} 步\n\n")
    buf.write("## 各部分流程状态\n\n")
    for pid in ("A", "B", "C"):
        flow = _read_json(f"pipeline-{pid.lower()}.json",
                          {"part": pid, "steps": _seed.DEFAULT_FLOWS[pid]})
        buf.write(f"### {'ABC'[ord(pid)-ord('A')]}. "
                  f"{course.get('parts', [{}])[ord(pid)-ord('A')].get('name', pid) if course.get('parts') else pid}\n\n")
        for st in flow.get("steps", []):
            mark = {"done": "x", "doing": "~"}.get(state_of.get(st["id"], "todo"), " ")
            buf.write(f"- [{mark}] {st['id']} {st.get('name', '')}\n")
        buf.write("\n")
    buf.write("## 包内文件\n\n")
    buf.write("- `labs.json` —— 实验记录（流程 / 数据 / 结果，结构化）\n")
    buf.write("- `uploads.csv` —— 结果上传台账（谁、何时、哪个版本、什么指标）\n")
    buf.write("- `uploads/` —— 已通过工作台归档的成果文件（如有）\n")
    md = buf.getvalue()

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("00-交付说明.md", md)
        z.writestr("labs.json", json.dumps(labs, ensure_ascii=False, indent=2))
        csvbuf = io.StringIO()
        w = csv.writer(csvbuf)
        w.writerow(["date", "member", "lab_type", "version", "archive_path",
                    "metrics", "params_ref", "summary", "files"])
        for u in uploads:
            w.writerow([u.get("date"), u.get("member"), u.get("lab_type"),
                        u.get("version"), u.get("archive_path"),
                        u.get("metrics"), u.get("params_ref"),
                        u.get("summary"), ";".join(u.get("files") or [])])
        z.writestr("uploads.csv", "\ufeff" + csvbuf.getvalue())
        for u in uploads:
            for f in (u.get("files") or []):
                fp = f.get("path") if isinstance(f, dict) else f
                if not fp:
                    continue
                full = os.path.join(UPLOADS, fp)
                if os.path.isfile(full):
                    z.write(full, os.path.join("uploads", fp))
    fname = f"DIC交付包_{now()[:10]}.zip"
    return Response(
        content=out.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition":
                 f"attachment; filename=dic-dossier-{now()[:10]}.zip"})



@app.post("/api/sync")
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


@app.post("/api/steps/{sid}")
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

@app.get("/api/teacher/handouts")
def api_handouts():
    conn = db.connect()
    return [handout_row(r) for r in conn.execute(
        "SELECT * FROM handout ORDER BY seq DESC")]


@app.post("/api/teacher/handouts")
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


@app.get("/api/teacher/handouts/{hid}")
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


@app.delete("/api/teacher/handouts/{hid}")
def api_handout_delete(hid: str):
    """删讲义。**不连带删已发布的卡**（那些已经是资料层的东西了），只删草稿。"""
    with db.tx() as conn:
        conn.execute("DELETE FROM term_draft WHERE handout_id=? AND status='draft'", (hid,))
        conn.execute("DELETE FROM handout WHERE id=?", (hid,))
    return {"ok": True}


@app.post("/api/teacher/analyze")
def api_teacher_analyze(payload: dict):
    """预览：这份讲义看上去能抽出什么（不落库，边写边看）。"""
    return _teacher.analyze(payload.get("body") or payload.get("text") or "")


@app.post("/api/teacher/handouts/{hid}/generate")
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


@app.post("/api/teacher/handouts/file")
async def api_handout_file(file: UploadFile = File(...)):
    """讲义附件：落 handouts/<日期>/，正文仍以数据库为准。"""
    day = datetime.now().strftime("%Y-%m-%d")
    folder = os.path.join(HANDOUTS, day)
    os.makedirs(folder, exist_ok=True)
    raw = await file.read()
    sha = hashlib.sha256(raw).hexdigest()
    dest = os.path.join(folder, os.path.basename(file.filename or "unnamed.bin"))
    with open(dest, "wb") as f:
        f.write(raw)
    rel = os.path.relpath(dest, ROOT).replace("\\", "/")
    return {"ok": True, "name": os.path.basename(dest), "rel": rel,
            "sha256": sha, "size": len(raw)}


@app.post("/api/teacher/handouts/docx")
async def api_handout_docx(file: UploadFile = File(...)):
    """讲义 Word 导入：.docx → Markdown（公式由 OMML 转成 `$LaTeX$`）。

    为什么必须有这条：Word 的公式是 OMML（XML 嵌套结构），**用文本方式读会碎成
    `_tx ,_ty, _tz` 这种碎片**，看上去就是"公式乱码"。转换细节见 `app/docx_ingest.py`。

    **只转换、不落库** —— 老师看过、改过，再用「保存讲义」正式发布；
    原始 .docx 由既有的 `/api/teacher/handouts/file` 落盘留档。
    """
    name = (file.filename or "")
    if not name.lower().endswith(".docx"):
        raise _err(400, "只支持 .docx 格式（.doc 是旧格式，读不了）", "请先用 Word 打开、另存为 .docx，再重新导入")
    raw = await file.read()
    if len(raw) > 40 * 1024 * 1024:
        raise _err(400, "文件超过 40MB", "请把讲义按章拆成几份分别上传（每份都会单独保存）")

    tmp = os.path.join(tempfile.gettempdir(), "dic_ho_%s.docx" % uuid.uuid4().hex)
    try:
        with open(tmp, "wb") as f:
            f.write(raw)
        out = _docx_ingest.docx_to_markdown(tmp)
    except Exception as exc:                      # 坏 docx 不该把服务带崩
        raise _err(400, "这份 .docx 解析失败：%s" % exc, "请确认文件没损坏（能用 Word 正常打开）；也可以另存一份新的 .docx 再试")
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass

    return {"ok": True, "filename": name,
            "markdown": out["markdown"], "stats": out["stats"]}


# ---- 名词卡草稿 -----------------------------------------------------------

@app.get("/api/teacher/drafts")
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


@app.post("/api/teacher/drafts")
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


@app.put("/api/teacher/drafts/{did}")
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


@app.post("/api/teacher/drafts/{did}/publish")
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


@app.post("/api/teacher/drafts/publish-batch")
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


@app.post("/api/teacher/drafts/{did}/discard")
def api_draft_discard(did: str):
    with db.tx() as c:
        c.execute("UPDATE term_draft SET status='discarded', updated_at=? WHERE id=?",
                  (now(), did))
    return {"ok": True}


@app.delete("/api/teacher/drafts/{did}")
def api_draft_delete(did: str):
    with db.tx() as c:
        c.execute("DELETE FROM term_draft WHERE id=?", (did,))
    return {"ok": True}


# ---- 任务与实验发布 -------------------------------------------------------

@app.get("/api/teacher/tasks")
def api_tasks():
    return [task_row(r) for r in db.connect().execute(
        "SELECT * FROM task ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'doing' THEN 1"
        " WHEN 'done' THEN 2 ELSE 3 END, seq")]


@app.post("/api/teacher/tasks")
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


@app.post("/api/teacher/tasks/{tid}/status")
def api_task_status(tid: str, payload: dict):
    st = payload.get("status")
    if st not in ("open", "doing", "done", "closed"):
        raise _err(400, "status 不合法", "只能是 open（待办）/ doing（在做）/ done（做完）/ closed（关掉）之一")
    with db.tx() as c:
        c.execute("UPDATE task SET status=?, updated_at=? WHERE id=?", (st, now(), tid))
    return {"ok": True}


@app.delete("/api/teacher/tasks/{tid}")
def api_task_delete(tid: str):
    with db.tx() as c:
        c.execute("DELETE FROM task WHERE id=?", (tid,))
    return {"ok": True}


@app.get("/api/teacher/audit")
def api_audit():
    """内容台账：谁在什么时候发布了什么、改前备份在哪。"""
    return [dict(r) for r in db.connect().execute(
        "SELECT * FROM content_audit ORDER BY id DESC LIMIT 100")]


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


@app.post("/api/learn/recite")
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
        ctx = [p.get("name") for p in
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


@app.get("/api/learn/records")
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
    build_guide.py 前，谁都看不出这文件是"没生成"还是"生成坏了"。
    """
    path = os.path.join(DATA, "guide.json")
    if not os.path.exists(path):
        return {"schema": 1, "note": "data/guide.json 还没生成，请跑 scripts/build_guide.py",
                "chapters": []}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        data = None
    if isinstance(data, dict) and data.get("chapters"):
        return data
    return {"schema": 1, "note": "data/guide.json 读不出来或没有章节，请重跑 scripts/build_guide.py",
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


@app.get("/api/guide")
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


@app.post("/api/guide/read")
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


DEFAULT_UPLOAD_TYPES = [
    {"id": "calibration", "name": "标定参数", "ext": ["json"], "desc": "内参 / 畸变 / 外参"},
    {"id": "speckle", "name": "散斑图像", "ext": ["png", "jpg", "tif"], "desc": "原始散斑图"},
    {"id": "displacement", "name": "位移场", "ext": ["csv", "mat", "png"], "desc": "U / V 位移场"},
    {"id": "strain", "name": "应变场", "ext": ["csv", "mat", "png"], "desc": "Exx / Eyy / Exy"},
    {"id": "correlation", "name": "相关系数云图", "ext": ["png", "tif"], "desc": "ZNCC 相关云图"},
]


# ---------------------------------------------------------------------------
# 页面路由
# ---------------------------------------------------------------------------

def _page(name: str):
    path = os.path.join(STATIC, name)
    if not os.path.exists(path):
        raise _err(404, f"页面缺失：{name}", "请检查地址栏里的路径，或回到总览页重新进入")
    return FileResponse(path, media_type="text/html; charset=utf-8")


@app.get("/")
def page_index():
    return _page("index.html")


# 页面走单页 hash 路由：/a-flow → /#a-flow，方便分享直达链接
@app.get("/pipeline")
def page_pipeline():
    return RedirectResponse("/#a-flow")


@app.get("/labs")
def page_labs():
    return RedirectResponse("/#a-labs")


@app.get("/upload")
def page_upload():
    return RedirectResponse("/#upload")


@app.get("/sync")
def page_sync():
    return RedirectResponse("/#sync")


@app.get("/terms")
def page_terms():
    return RedirectResponse("/#a-terms")


@app.get("/teacher")
def page_teacher():
    return RedirectResponse("/#teacher")


@app.get("/favicon.ico")
def favicon():
    p = os.path.join(STATIC, "favicon.ico")
    if os.path.exists(p):
        return FileResponse(p)
    # 204 不能带 body：JSONResponse 会把 "{}" 两个字节塞进去，h11 直接
    # 报 "Too much data for declared Content-Length"（浏览器每次开页面留一条
    # 假 500 栈）。空 Response 才是 204 该有的样子。
    return Response(status_code=204)


app.mount("/static", StaticFiles(directory=STATIC), name="static")

if os.path.isdir(UPLOADS):
    app.mount("/uploads", StaticFiles(directory=UPLOADS), name="uploads")

# 讲义附件：目录可能是首次启动才建的，这里先建再挂，避免"第一次跑就 404"
os.makedirs(HANDOUTS, exist_ok=True)
app.mount("/handouts", StaticFiles(directory=HANDOUTS), name="handouts")


@app.exception_handler(404)
async def _404(request: Request, exc):
    """404 兜底。

    **这里曾经是个坑**（迭代17 · P3-3 发现）：按状态码注册的 404 处理器会把
    **接口自己 `raise` 的 404** 一起接走，于是 `_err(404, "实验不存在", "……")`
    写成的人话全被换成一句 `{"error": "not found"}` —— 前端 toast 只能显示
    "HTTP 404"。判据是 `detail`：路由没匹配到时 FastAPI 给的默认 detail 正是
    `"Not Found"`，而人写的 404 一定带着自己的话。前一种走兜底，后一种原样透出。
    """
    detail = getattr(exc, "detail", None)
    if detail and detail != "Not Found":
        return JSONResponse({"detail": detail}, status_code=404)
    return JSONResponse({"error": "not found", "path": str(request.url.path)},
                        status_code=404)


# 出现这些关键字的网卡几乎不可能是"同学该用的那个"（虚拟网卡 / 热点 / VPN）。
# 不是靠它来"判断对错"，只是用来把明显可疑的那几个标出来 —— 判据本身会降级。
_VIRT_KEYS = ("vmware", "virtualbox", "vethernet", "hyper-v", "wsl", "loopback",
              "tap", "tun", "bluetooth", "npcap", "zerotier", "tailscale",
              "radmin", "nordvpn", "openvpn", "anyconnect", "clash", "wintun")


def _iface_name_map():
    """Windows：注册表里读 网卡 GUID → **友好名**（"WLAN" / "以太网" / "VMware Network Adapter VMnet1"）。

    为什么非要有它：一台机器上常有 VMware / 虚拟网卡 / 手机热点 / VPN，
    它们全都会出现在 IP 列表里，而**同学只看得到一个光秃秃的 IP**，最容易点的就是错的那个。
    有友好名之后，页面上直接写「WLAN · 10.161.62.45」就没人会认错。

    纯 stdlib（winreg）、只读 HKLM、不需要管理员；非 Windows 或读不到时返回空 dict，
    功能自动降级成"只有 IP" —— 不因为拿不到名字就让分享功能失效。
    """
    out = {}
    if os.name != "nt":
        return out
    try:
        import winreg
        base = (r"SYSTEM\CurrentControlSet\Control\Network"
                r"\{4D36E972-E325-11CE-BFC1-08002BE10318}")
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as k:
            i = 0
            while True:
                try:
                    guid = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(k, guid + r"\Connection") as c:
                        name, _ = winreg.QueryValueEx(c, "Name")
                        out[guid.lower()] = str(name)
                except OSError:
                    pass
    except Exception:
        pass
    return out


def _ip_iface_map():
    """IP → 友好名：从 `Tcpip\\Parameters\\Interfaces\\{GUID}` 的 IPAddress / DhcpIPAddress 反查。"""
    names = _iface_name_map()
    out = {}
    if not names:
        return out
    try:
        import winreg
        base = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as k:
            i = 0
            while True:
                try:
                    guid = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(k, guid) as iface:
                        ips: list = []
                        for val in ("IPAddress", "DhcpIPAddress"):
                            try:
                                v, _ = winreg.QueryValueEx(iface, val)
                                ips.extend(v if isinstance(v, list) else [v])
                            except OSError:
                                pass
                        for ip in ips:
                            if ip and "." in str(ip):
                                out[str(ip)] = names.get(guid.lower(), "")
                except OSError:
                    pass
    except Exception:
        pass
    return out


def _lan_ifaces() -> list:
    """「分享给同学」用的地址清单（带网卡名与推荐标记）。

    排序的用意：同学的默认动作是**点第一个**。所以必须把
    **真正对外的那个网卡**排在最前并标 `recommended` ——
    VMware / 热点 / VPN 这些虚拟网卡永远不会是默认路由，一律排到最后并标 `virtual`。

    只取"默认路由出口"这个技巧是**不发包**的（UDP connect 只查路由表）；
    断网时它拿不到值，此时退化成"只列地址、不标推荐"，不报错。
    """
    import socket
    primary = ""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))   # 不发包，只取"到外网走哪张网卡"
        primary = s.getsockname()[0]
        s.close()
    except Exception:
        pass

    ips = set()
    if primary:
        ips.add(primary)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.add(ip)          # 169.254.* 是"网卡没拿到 DHCP"的自动地址，给了也连不上
    except Exception:
        pass

    ifmap = _ip_iface_map()

    def virt(ip):
        return any(k in (ifmap.get(ip) or "").lower() for k in _VIRT_KEYS)

    order = sorted(ips, key=lambda ip: (0 if ip == primary else 1, 1 if virt(ip) else 0, ip))
    return [{"ip": ip, "iface": ifmap.get(ip, ""),
             "recommended": ip == primary, "virtual": virt(ip)} for ip in order]


def _lan_ips():
    """兼容旧调用：只要 IP 字符串，顺序同 `_lan_ifaces()`"""
    return [x["ip"] for x in _lan_ifaces()]


def main():
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0",
                    help="0.0.0.0 = 校园网内同学可访问；只要自己用可改 127.0.0.1")
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--reload", action="store_true")
    args = ap.parse_args()

    global _LISTEN_PORT
    _LISTEN_PORT = args.port

    db.init_db()
    os.makedirs(UPLOADS, exist_ok=True)
    os.makedirs(HANDOUTS, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    # 首次启动把资料层落盘，方便直接改 JSON
    _read_json("course.json", _seed.DEFAULT_COURSE)
    for _pid in ("A", "B", "C"):
        _read_json(f"pipeline-{_pid.lower()}.json",
                   {"part": _pid, "steps": _seed.DEFAULT_FLOWS[_pid]})
    _read_json("terms.json", _seed.DEFAULT_TERMS)
    _read_json("animations.json", _seed.DEFAULT_ANIMATIONS)
    _read_json("upload_types.json", DEFAULT_UPLOAD_TYPES)
    _bootstrap_labs()
    _bootstrap_handouts()

    print("=" * 62)
    print("  DIC 课设工作台")
    print("  本机使用      http://127.0.0.1:%d" % args.port)
    for it in _lan_ifaces():
        tag = "★ 推荐" if it["recommended"] else ("  （虚拟网卡，别用）" if it["virtual"] else "")
        name = ("%s · " % it["iface"]) if it["iface"] else ""
        print(f"  分享给同学    http://{it['ip']}:{args.port}   {name}{tag}".rstrip())
    print("  首次被访问时 Windows 弹防火墙询问，请点「允许访问」")
    print(f"  数据库 {db.DB_PATH}")
    print("=" * 62)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
