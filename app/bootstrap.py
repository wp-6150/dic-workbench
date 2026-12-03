# -*- coding: utf-8 -*-
"""启动期灌数据：data/labs.json 与 handouts/2026-10-07/*.md 只在首跑时进库一次。

标记记在 app_meta（LABS_SEED_KEY / HANDOUT_SEED_KEY）—— 学生在页面上删掉的东西，
不该在下次重启时又被仓库里的文件灌回来。
"""
from __future__ import annotations

import json
import os

import db
from common import DATA, HANDOUTS, _clean_lab, _next_seq, now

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
