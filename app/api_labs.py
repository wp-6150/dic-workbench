# -*- coding: utf-8 -*-
"""API · 实验：增删改查 + 导出 / 导入（唯一由使用者填内容的板块，初始为空）。
"""
from __future__ import annotations

import json
import os

from fastapi.responses import FileResponse

import db
from common import DATA, _clean_lab, _err, _next_seq, lab_row, now

# ---------------------------------------------------------------------------
# API · 实验（唯一由使用者填内容的板块；初始为空）
# ---------------------------------------------------------------------------

def api_labs():
    conn = db.connect()
    # 2026-11-29：删除＝归档，列表只出没归档的；归档的在 /api/labs/deleted 里
    return [lab_row(r) for r in conn.execute(
        "SELECT * FROM lab WHERE deleted_at IS NULL ORDER BY seq, created_at")]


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


def api_lab_delete(lid: str):
    """删除＝归档（决策 13）：打 deleted_at，页面可恢复；数据库不做真删。"""
    with db.tx() as conn:
        row = conn.execute("SELECT 1 FROM lab WHERE id=?", (lid,)).fetchone()
        if not row:
            raise _err(404, "实验不存在", "刷新页面后重试")
        conn.execute("UPDATE lab SET deleted_at=?, updated_at=? WHERE id=?",
                     (now(), now(), lid))
    return {"ok": True, "archived": True}


def api_labs_export():
    """导出为可入库的 labs.json（跨机同步用）。"""
    conn = db.connect()
    labs = [lab_row(r) for r in conn.execute("SELECT * FROM lab ORDER BY seq")]
    payload = {"kind": "dic-workbench-labs", "version": 1,
               "exported_at": now(), "count": len(labs), "labs": labs}
    # 自检脚本用 DIC_DB_PATH 指到临时库时，导出文件写进临时库旁边的那份 data/，
    # 不能覆盖仓库里作为种子的 data/labs.json（否则下次打包会少实验）。
    out_dir = DATA
    tmp_db = os.environ.get("DIC_DB_PATH")
    if tmp_db:
        out_dir = os.path.join(os.path.dirname(os.path.abspath(tmp_db)), "data")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "labs.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return FileResponse(path, media_type="application/json",
                        filename="labs.json")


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


def register(app) -> None:
    """把本模块的接口挂到 app 上 —— server.py 里只调用一次。"""
    app.get("/api/labs")(api_labs)
    app.post("/api/labs")(api_lab_create)
    app.put("/api/labs/{lid}")(api_lab_update)
    app.delete("/api/labs/{lid}")(api_lab_delete)
    app.get("/api/labs/export")(api_labs_export)
    app.post("/api/labs/import")(api_labs_import)
