#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""讲义 → 毕业设计指导页的目录树（`handouts/<日期>/*.md` → `data/guide.json`）。

## 为什么要有这个脚本

「讲义与附件」页把讲义当成**一整篇正文**铺出来（658 段、49528 字），
学生看到的是"一大坨"，找不到"我现在该读哪一节、这节的名词解释在哪"。
毕业设计指导页要的是**可折叠的目录树**：章节 → 第N章 → N.N 节 → 正文 + 该节名词。

树从**讲义自己**长出来，不另写一份目录：标题行（`##` / `###` / `####`）就是树，
`####` 不单独成层（并入所属 `###` 节），因为讲义里 `####` 全是"代码对照"的子条，
单独成节会让目录碎成 48 项。

## 手写层 vs 生成层

- **真源**：`handouts/<日期>/<讲义名>.md`（由 build_handout.py 从老师的 docx 转出）
- **生成**：`data/guide.json` —— 随时可重跑，**不要手改**
- 三章的存在与否由 `CHAPTERS` 常量声明（章节二/三老师还没发讲义 → 只留标题占位）

## 用法

    .venv/Scripts/python.exe scripts/build_guide.py                 # 默认日期与文件名
    .venv/Scripts/python.exe scripts/build_guide.py --handout path  # 指定讲义
    .venv/Scripts/python.exe scripts/build_guide.py --dry-run       # 只打印，不写盘

退出码：0 成功 / 1 讲义读不到或解析不出任何小节
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_JSON = os.path.join(ROOT, "data", "guide.json")

DEFAULT_DATE = "2026-10-07"
DEFAULT_NAME = "机器视觉-讲义01.md"

# 三个毕业设计指导章节。**顺序即页面顺序。**
# `handout` 为空 = 老师还没发讲义 → 页面上只显示标题占位（可点开，里面写"老师尚未发布"）。
# `part` 决定这一章挂哪个部分的三栏入口（章节一 → A 的 A1/A2/A3）。
CHAPTERS = [
    {"id": "ch1", "title": "章节一 · 立体视觉标定与三维重建", "part": "A",
     "handout": os.path.join(DEFAULT_DATE, DEFAULT_NAME), "placeholder": ""},
    {"id": "ch2", "title": "章节二 · 2D-DIC 图像匹配引擎", "part": "B",
     "handout": "", "placeholder": "老师尚未发布讲义"},
    {"id": "ch3", "title": "章节三 · 变形后处理与系统封装", "part": "C",
     "handout": "", "placeholder": "老师尚未发布讲义"},
]

# 标题行：`## 第1章 …` / `### 1.2 相机参数` / `#### 1.6.1 …`
HEAD_RE = re.compile(r"^(?P<h>#{1,6})[ \t]*(?P<title>.+?)[ \t]*$", re.M)
# `第N章 …`（含"参考资料"这类没有编号的收尾章，不算 chapter）
BOOK_RE = re.compile(r"^第\s*(\d+)\s*章")
# `1.2 相机参数` / `2.3 内参与外参（矩阵）`
NUM_RE = re.compile(r"^(\d+(?:\.\d+)+)\s*(.*)$")


def strip_frontmatter(text: str) -> str:
    """去掉 build_handout.py 写在头部的 YAML frontmatter（11 行）。"""
    if not text.startswith("---"):
        return text
    i = text.find("\n---", 3)
    return text[i + 4:] if i >= 0 else text


def section_id(ch_no, num: str) -> str:
    """稳定的小节 id：`ch1-2-3`（第1章 2.3 节）。**不要用标题文本** —— 老师改个字就全断了。"""
    parts = [p for p in num.split(".") if p.strip()]
    return "ch%s-%s" % (ch_no, "-".join(parts)) if ch_no else "ch-x-" + "-".join(parts)


def parse(md: str) -> dict:
    """把讲义 markdown 切成 `books`（第N章）→ `sections`（N.N 节）。

    正文区间 = **本标题行的末尾** → **下一个任意级标题的起始**。
    注意这里必须用 `m.end()`（本行结束）而不是下一行的 start —— 后者会让每一节的
    正文都从下一节标题处才起算，整棵树只剩标题、正文全丢（实测覆盖率 24%）。

    每章在第一个 `###` 之前还有一段**章导语**（第3章开头那段"标定：确定仪器或测量
    系统的输入--输出关系"就属于它），单独存进 `book['intro']`，不能丢 ——
    R4-Q4 的硬指标是"讲义段落零丢失"，实测丢掉这段会让覆盖率掉到 98.9%。
    「参考资料」不是"第N章"但同样是正文，`no` 记 `None` 保留它。
    """
    body = strip_frontmatter(md)
    marks = list(HEAD_RE.finditer(body))
    books, cur_book, cur_sec = [], None, None

    def close_sec(stop: int):
        if cur_sec is not None:
            cur_sec["body"] = body[cur_sec.pop("_start"):stop].strip()

    def close_book(stop: int):
        if cur_book is not None:
            start = cur_book.pop("_start")
            if not cur_book["sections"]:          # 整章还没有小节 → 全是导语
                cur_book["intro"] = body[start:stop].strip()
            books.append(cur_book)

    for m in marks:
        level = len(m.group("h"))
        title = m.group("title").strip()

        if level == 2:                       # `## 第N章 …`
            close_sec(m.start())
            close_book(m.start())
            bm = BOOK_RE.match(title)
            cur_book = {"no": int(bm.group(1)) if bm else None, "title": title,
                        "sections": [], "intro": "", "_start": m.end()}
            cur_sec = None
        elif level == 3 and cur_book is not None:   # `### 1.2 …`
            if not cur_book["sections"]:      # 第一个小节开始 → 之前的是章导语
                cur_book["intro"] = body[cur_book["_start"]:m.start()].strip()
            close_sec(m.start())
            nm = NUM_RE.match(title)
            num = nm.group(1) if nm else ""
            cur_sec = {
                "id": section_id(cur_book["no"], num or str(len(cur_book["sections"]) + 1)),
                "num": num, "title": title, "body": "", "subs": [], "_start": m.end(),
            }
            cur_book["sections"].append(cur_sec)
        elif level >= 4 and cur_sec is not None:    # `#### 1.6.1 …` 并入所属节
            cur_sec["subs"].append({"title": title, "_start": m.end()})

    close_sec(len(body))
    close_book(len(body))

    # `####` 子条目的正文：只为**统计与导航**用（前端把子条目标题做成节内的锚点）；
    # **不要**把它拼进 `section['body']` —— 节的区间本来就跨过 `####`，再拼一次正文
    # 就翻倍了（实测覆盖率会算成 120%）。
    all4 = [s for b in books for s in b["sections"] for s in s["subs"]]
    for j, sub in enumerate(all4):
        nxt = all4[j + 1]["_start"] if j + 1 < len(all4) else len(body)
        sub["body"] = body[sub.pop("_start"):nxt].strip()
    return {"books": books}


def figure_terms(books) -> list:
    """每个小节里出现过的 `图N.M` —— 供前端把配图挂到节下（配图真源仍是 figures.json）。"""
    fig_re = re.compile(r"!\[[^\]]*\]\([^)]*\)")
    for b in books:
        for s in b["sections"]:
            s["figures"] = len(fig_re.findall(s["body"]))
    return books


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--handout", default="", help="讲义 .md（默认 handouts/<日期>/<讲义名>.md）")
    ap.add_argument("--out", default=OUT_JSON)
    ap.add_argument("--dry-run", action="store_true", help="只打印统计，不写盘")
    args = ap.parse_args()

    chapters = []
    for ch in CHAPTERS:
        item = {"id": ch["id"], "title": ch["title"], "part": ch["part"],
                "placeholder": ch["placeholder"], "books": [], "source": ""}
        if ch["handout"]:
            path = os.path.join(ROOT, "handouts", ch["handout"])
            if not os.path.isfile(path):
                print("[缺失] %s 不存在 —— 这一章按占位处理" % path)
                item["placeholder"] = item["placeholder"] or "讲义文件缺失"
            else:
                md = io.open(path, encoding="utf-8").read()
                parsed = parse(md)
                item["books"] = figure_terms(parsed["books"])
                item["source"] = "handouts/" + ch["handout"].replace(os.sep, "/")
        chapters.append(item)

    total_books = sum(len(c["books"]) for c in chapters)
    total_secs = sum(len(b["sections"]) for c in chapters for b in c["books"])
    print("[解析] %d 章 / %d 本 / %d 节" % (len(chapters), total_books, total_secs))
    for c in chapters:
        if c["books"]:
            print("  %s ← %s" % (c["title"], c["source"]))
            for b in c["books"]:
                print("     %s：%d 节，%d 字" % (
                    b["title"], len(b["sections"]),
                    sum(len(s["body"]) for s in b["sections"])))
        else:
            print("  %s ← 占位（%s）" % (c["title"], c["placeholder"] or "无讲义"))

    if total_secs == 0:
        print("[FAIL] 一节都没解析出来 —— 讲义格式是不是变了？")
        return 1

    payload = {
        "schema": 1,
        "note": "毕业设计指导页的目录树。【生成层】由 scripts/build_guide.py 从 "
                "handouts/<日期>/*.md 生成，可重跑；手改会被下次重跑覆盖。"
                "章节二/三的手讲义未发布，只留标题占位。",
        "generated_from": [c["source"] for c in chapters if c["source"]],
        "chapters": chapters,
    }
    if args.dry_run:
        print("[dry-run] 不写盘。目标：%s" % args.out)
        return 0
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with io.open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print("[写出] %s（%d 字节）" % (args.out, os.path.getsize(args.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
