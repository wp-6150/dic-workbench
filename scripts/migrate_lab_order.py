#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""迭代44：把三块实验顺延为四块（实验一角点识别 → 单目 → 双目 → 轨迹）。

只做一次、可重复运行（已迁移时直接跳过）。先备份到 out/迭代44-双版本整合/migration_backup/。
改动：dic.db 的 lab 顺序/名称/标签；data/labs.json 种子；app/static/report/lab*.html；
数据/实验内容/ 下用户改过的报告文件随编号一起顺延。
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "dic.db")
DATA = os.path.join(ROOT, "data", "labs.json")
REPORT = os.path.join(ROOT, "app", "static", "report")
CUSTOM = os.path.join(ROOT, "数据", "实验内容")
BACKUP = os.path.join(ROOT, "out", "迭代44-双版本整合", "migration_backup")

CORNER = {
    "id": "lab-0001", "seq": 1, "name": "实验一：角点识别",
    "goal": "用一组棋盘格照片检出内角点（亚像素），得到每张照片的检出情况与角点像素坐标。",
    "method": "经典 findChessboardCorners + cornerSubPix 亚像素；识别失败时回退 SB 检测器；输出每张的检出状态、角点像素坐标与检出率。",
    "steps": [
        {"做什么": "选择图片", "怎么做": "选要分析的棋盘格照片（一组或单张），按文件名自然顺序排列。"},
        {"做什么": "填棋盘格规格", "怎么做": "填内角点列数、行数（不是方格数）；对比度低时勾选 CLAHE 增强。"},
        {"做什么": "开始分析", "怎么做": "逐张检出内角点并做亚像素细化，统一角点顺序（0 号靠图像左上），输出每张的检出状态、角点像素坐标与检出率。"},
        {"做什么": "保存到实验记录", "怎么做": "点“保存到实验记录”，把参与图片数、检出图片数、内角点规格与检出率写进本实验的数据与结论。"},
        {"做什么": "核对", "怎么做": "看未检出的图：棋盘格是否完整入镜、是否清晰、内角点列数和行数有没有填成方格数。"},
    ],
    "status": "planned", "owner": "", "part": "A", "tags": ["lab1", "角点识别"],
    "origin": "self",
}

CORNER_SUMMARY = "<p>暂无实测数据。</p>"
CORNER_REPORT = """<div class="exp-report">
<h2>实验一：棋盘格角点识别</h2>
<p class="exp-meta">方法：经典 findChessboardCorners + cornerSubPix（失败回退 SB）</p>

<h3>一、实验目的</h3>
<p>用一组棋盘格照片检出内角点（亚像素），确认每一张都能稳定检出，并给出每张照片的角点像素坐标与检出率，为单目标定、双目标定和轨迹追踪提供基础。</p>

<h3>二、实验原理</h3>
<p>棋盘格内角点是黑白方格交界处的内部交点。程序先用经典角点检测找到全部内角点，再用亚像素细化把位置精确到小数像素；如果经典检测失败，会尝试另一套 SB 检测器，并把它的角点顺序翻转成经典顺序。角点按行优先编号（0 起，0 号靠图像左上），坐标以像素为单位。</p>

<h3>三、实验步骤</h3>
<ol>
<li>准备要分析的棋盘格照片。</li>
<li>在“工具”页选择照片，填“内角点列数、内角点行数”（是内角点，不是方格数）。</li>
<li>对比度低时勾选 CLAHE 增强后再分析。</li>
<li>点“开始分析”，查看每张照片的检出状态、检测器、角点数与角点像素坐标；需要时导出 CSV 或查看标注图。</li>
<li>点“保存到实验记录”，把参与图片数、检出图片数、内角点规格与检出率写进本实验的“数据/结果”。</li>
</ol>

<h3>四、验收与注意事项</h3>
<p>验收口径：上传的图片全部检出角点（检出率 100%）。若某张未检出，先检查棋盘格是否完整入镜、是否清晰、光照是否合适，再确认内角点列数和行数没有填成方格数。</p>
</div>
"""


def _copy_backup(src, name):
    if os.path.exists(src):
        dst = os.path.join(BACKUP, name)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if not os.path.exists(dst):
            shutil.copy2(src, dst)


def migrate_db() -> dict:
    out = {"db": "not-found"}
    if not os.path.isfile(DB):
        return out
    _copy_backup(DB, "dic.db")
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM lab ORDER BY seq")]
        has_corner = any("角点识别" in (r.get("name") or "") for r in rows)
        if has_corner:
            out["db"] = "already-migrated"
            return out
        def by_name(name):
            return next((r for r in rows if (r.get("name") or "").strip() == name), None)
        mono = by_name("实验一：单目标定")
        stereo = by_name("实验二：双目标定")
        track = by_name("实验三：轨迹追踪")
        if not (mono and stereo and track):
            out["db"] = "skip:not-the-3-stock-labs"
            return out
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        seqs = sorted([int(r.get("seq") or 0) for r in rows])
        new_id = "lab-%04d" % (max(seqs + [0]) + 1)
        with conn:
            conn.execute("UPDATE lab SET seq=?, name=?, tags=?, updated_at=? WHERE id=?",
                         (4, "实验四：轨迹追踪", json.dumps(["lab4", "轨迹追踪"], ensure_ascii=False), now, track["id"]))
            conn.execute("UPDATE lab SET seq=?, name=?, tags=?, updated_at=? WHERE id=?",
                         (3, "实验三：双目标定", json.dumps(["lab3", "双目标定"], ensure_ascii=False), now, stereo["id"]))
            conn.execute("UPDATE lab SET seq=?, name=?, tags=?, updated_at=? WHERE id=?",
                         (2, "实验二：单目标定", json.dumps(["lab2", "单目标定"], ensure_ascii=False), now, mono["id"]))
            conn.execute(
                "INSERT INTO lab(id,seq,part,name,goal,method,steps,data,results,status,owner,tags,"
                "origin,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (new_id, 1, "A", CORNER["name"], CORNER["goal"], CORNER["method"],
                 json.dumps(CORNER["steps"], ensure_ascii=False), "[]", "[]", "planned", "",
                 json.dumps(CORNER["tags"], ensure_ascii=False), "self", now, now))
            conn.execute("UPDATE app_meta SET value=? WHERE key='labs_seeded'",
                         ("migrated-v44:4",))
        out["db"] = {"ok": True, "new_id": new_id,
                     "renamed": {mono["id"]: "实验二：单目标定", stereo["id"]: "实验三：双目标定",
                                 track["id"]: "实验四：轨迹追踪"}}
        return out
    finally:
        conn.close()


def migrate_seed() -> dict:
    if not os.path.isfile(DATA):
        return {"seed": "missing"}
    _copy_backup(DATA, "data-labs.json")
    with open(DATA, encoding="utf-8") as f:
        payload = json.load(f)
    labs = payload.get("labs") if isinstance(payload, dict) else None
    if not isinstance(labs, list):
        return {"seed": "bad-json"}
    if any("角点识别" in (x.get("name") or "") for x in labs):
        return {"seed": "already-migrated"}
    names = {(x.get("name") or "").strip() for x in labs}
    if not {"实验一：单目标定", "实验二：双目标定", "实验三：轨迹追踪"}.issubset(names):
        return {"seed": "skip:unexpected-labs"}
    renamed = []
    for i, x in enumerate(labs):
        nm = (x.get("name") or "").strip()
        if nm == "实验一：单目标定":
            x["name"] = "实验二：单目标定"; x["seq"] = 2; x["tags"] = ["lab2", "单目标定"]
        elif nm == "实验二：双目标定":
            x["name"] = "实验三：双目标定"; x["seq"] = 3; x["tags"] = ["lab3", "双目标定"]
        elif nm == "实验三：轨迹追踪":
            x["name"] = "实验四：轨迹追踪"; x["seq"] = 4; x["tags"] = ["lab4", "轨迹追踪"]
        x["id"] = "lab-%04d" % (i + 2)
        renamed.append(x)
    corner = dict(CORNER)
    corner["created_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    corner["updated_at"] = corner["created_at"]
    corner["data"] = []
    corner["results"] = []
    corner["deleted_at"] = None
    corner["origin"] = "self"
    new_payload = {
        "kind": "dic-workbench-labs", "version": 1,
        "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "count": len(renamed) + 1, "labs": [corner] + renamed,
    }
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(new_payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return {"seed": "migrated", "count": new_payload["count"]}


def _backup_report_file(path):
    name = os.path.basename(path)
    _copy_backup(path, "report/" + name)


def migrate_reports() -> dict:
    if not os.path.isdir(REPORT):
        return {"reports": "missing-dir"}
    old1 = os.path.join(REPORT, "lab1.html")
    text1 = open(old1, encoding="utf-8").read() if os.path.isfile(old1) else ""
    if "不同棋盘格对单目标定结果的影响" not in text1:
        return {"reports": "already-migrated"}
    for fn in ("lab1.html", "lab1-summary.html", "lab2.html", "lab2-summary.html",
               "lab3.html", "lab3-summary.html"):
        p = os.path.join(REPORT, fn)
        if os.path.isfile(p):
            _backup_report_file(p)
    # 先搬远号，避免覆盖
    for src_n, dst_n in (("lab3", "lab4"), ("lab2", "lab3"), ("lab1", "lab2")):
        for suffix in (".html", "-summary.html"):
            src = os.path.join(REPORT, src_n + suffix)
            dst = os.path.join(REPORT, dst_n + suffix)
            if not os.path.isfile(src):
                continue
            text = open(src, encoding="utf-8").read()
            if src_n == "lab1" and suffix == ".html":
                text = text.replace("实验一：不同棋盘格对单目标定结果的影响", "实验二：不同棋盘格对单目标定结果的影响")
                text = text.replace("图 1-", "图 2-")
                text = text.replace("实验三的轨迹追踪", "实验四的轨迹追踪")
            elif src_n == "lab2" and suffix == ".html":
                text = text.replace("实验二：直接双目与“先单目标定、再求双目”的对比", "实验三：直接双目与“先单目标定、再求双目”的对比")
                text = text.replace("图 2-", "图 3-")
            elif src_n == "lab3" and suffix == ".html":
                text = text.replace("实验三：基于平板棋盘格的轨迹追踪", "实验四：基于平板棋盘格的轨迹追踪")
                text = text.replace("图 3-", "图 4-")
                text = text.replace("（见实验一）", "（见实验二）")
                text = text.replace("实验三", "实验四")
            with open(dst, "w", encoding="utf-8") as f:
                f.write(text)
            os.remove(src)
    with open(os.path.join(REPORT, "lab1.html"), "w", encoding="utf-8") as f:
        f.write(CORNER_REPORT)
    with open(os.path.join(REPORT, "lab1-summary.html"), "w", encoding="utf-8") as f:
        f.write(CORNER_SUMMARY)
    return {"reports": "migrated"}


def migrate_custom() -> dict:
    if not os.path.isdir(CUSTOM):
        return {"custom": "none"}
    moved = []
    for suffix in ("-report.html", "-summary.html"):
        for src_n, dst_n in (("lab3", "lab4"), ("lab2", "lab3"), ("lab1", "lab2")):
            src = os.path.join(CUSTOM, src_n + suffix)
            dst = os.path.join(CUSTOM, dst_n + suffix)
            if os.path.isfile(src):
                _copy_backup(src, "custom/" + os.path.basename(src))
                if os.path.exists(dst):
                    os.remove(dst)
                os.replace(src, dst)
                moved.append(os.path.basename(src) + " -> " + os.path.basename(dst))
    return {"custom": moved}


def main():
    os.makedirs(BACKUP, exist_ok=True)
    summary = {"db": migrate_db(), "seed": migrate_seed(), "reports": migrate_reports(),
               "custom": migrate_custom(), "backup": BACKUP}
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
