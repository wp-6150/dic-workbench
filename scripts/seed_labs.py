#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把工作台的记录层清空到「只剩 data/labs.json 里的默认实验」的状态（2026-12-19 起为四块实验）。

为什么是一个脚本而不是手点：
  清数据这个动作会被重复执行（换机器、重跑、演示前重置），写成脚本才能保证
  「每次清到同一个状态」。种子只从 data/labs.json 读取，不再在脚本里手抄一份。
  备份在 out/_重构前备份/<时间戳>/dic.db，随时能翻回去。

清哪些表：lab / section_read / handout / term_draft / task / upload_log / sync_log /
          conflict / sample_log / content_audit / learn_recite / step_progress
留哪张：  app_meta（库自身的版本与时间戳）

用法：
    .venv/Scripts/python.exe scripts/seed_labs.py            # 清空 + 种 data/labs.json 里的实验
    .venv/Scripts/python.exe scripts/seed_labs.py --dry-run  # 只打印会清掉什么
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "dic.db")

WIPE = ["lab", "section_read", "handout", "term_draft", "task", "upload_log",
        "sync_log", "conflict", "sample_log", "content_audit", "learn_recite",
        "step_progress"]

def load_labs():
    """实验种子只认 data/labs.json 这一处（当前为角点识别 + 单目 + 双目 + 轨迹四块）。"""
    path = os.path.join(ROOT, "data", "labs.json")
    with open(path, encoding="utf-8") as f:
        payload = json.load(f)
    return payload.get("labs") if isinstance(payload, dict) else []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not os.path.isfile(DB):
        print("[x] 找不到 dic.db：%s" % DB)
        return 1

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    report = []
    for t in WIPE:
        try:
            n = conn.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0]
        except sqlite3.OperationalError:
            continue
        report.append("%s=%d" % (t, n))
    print("[现状] " + " ".join(report))
    if args.dry_run:
        print("[dry-run] 不写盘")
        return 0

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with conn:
        for t in WIPE:
            try:
                conn.execute('DELETE FROM "%s"' % t)
            except sqlite3.OperationalError:
                pass
        for lab in load_labs():
            conn.execute(
                "INSERT INTO lab(id,seq,part,name,goal,method,steps,data,results,status,owner,tags,"
                "origin,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (lab["id"], lab["seq"], lab["part"], lab["name"], lab["goal"], lab["method"],
                 json.dumps(lab["steps"], ensure_ascii=False),
                 json.dumps(lab["data"], ensure_ascii=False),
                 json.dumps(lab["results"], ensure_ascii=False),
                 lab["status"], lab["owner"], json.dumps(lab["tags"], ensure_ascii=False),
                 "self", now, now))
    n = conn.execute("SELECT COUNT(*) FROM lab").fetchone()[0]
    print("[完成] lab 表 %d 条：%s" % (n, "、".join(l["name"] for l in LABS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
