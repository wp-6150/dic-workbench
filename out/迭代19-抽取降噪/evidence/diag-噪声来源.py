#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""诊断：54 条候选里，每条是哪条规则产出的？（迭代19 · 降噪前）

为什么要有它：`check_teacher_recall.py` 只报"噪声占比 81%"，报不出**是谁产出的**。
不定位到规则就只能凭感觉收紧，改完也不知道收紧了哪一条。

用法：
    .\\.venv\\Scripts\\python.exe out\\迭代19-抽取降噪\\evidence\\diag-噪声来源.py <讲义.md|.docx>
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(ROOT, "app"))
import teacher as T  # noqa: E402

SRC = sys.argv[1] if len(sys.argv) > 1 else \
    r"d:\1119106656\文件\机器视觉-讲义01-重排版-加图注-代码对照版.docx"


def load(p: str) -> str:
    if p.lower().endswith(".docx"):
        import docx_ingest
        return docx_ingest.docx_to_markdown(p).get("markdown", "")
    with open(p, encoding="utf-8") as f:
        return f.read()


def main() -> None:
    text = load(SRC)
    sections = T._split_sections(text)
    cards = {c["term"] for c in T.generate(text)}

    titles, marks, paren = set(), set(), set()
    for m in T.MARK_RE.finditer(text):
        marks.add(T._clean_term(m.group("t") or m.group("q") or m.group("b")))
    for m in re.finditer(r'([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9\-]{1,20})\s*[（(]'
                         r'[A-Za-z][A-Za-z0-9 \-\'/&+.]{1,44}?[)）]', text):
        paren.add(T._clean_term(m.group(1)))

    defs: dict[str, str] = {}          # 术语 → 那半句定义（用于回看原文）
    title_of: set = set()
    for sec in sections:
        if sec["title"]:
            title_of.add(sec["title"])
        for pat in T.DEF_PATTERNS:
            for m in pat.finditer(sec["body"]):
                t = T._clean_term(m.group("t"))
                if T._is_term(t) and t not in defs:
                    defs[t] = m.group("d").strip()

    # 逐条判产出规则（优先级同 generate：标题 > 标记 > 定义句 > 英文括注）
    origin: dict[str, str] = {}
    for t in cards:
        if t in title_of:
            origin[t] = "标题型"
        elif t in marks:
            origin[t] = "标记型"
        elif t in defs:
            origin[t] = "定义句"
        elif t in paren:
            origin[t] = "英文括注"
        else:
            origin[t] = "？未知"

    order = ["标题型", "标记型", "定义句", "英文括注", "？未知"]
    print(f"候选 {len(cards)} 条，按产出规则分组：\n")
    for o in order:
        group = sorted(t for t in cards if origin[t] == o)
        if not group:
            continue
        noise_n = sum(1 for t in group if t not in title_of and t not in marks)
        print(f"── {o}：{len(group)} 条（其中无标题/标记支撑 {noise_n} 条）")
        for t in group:
            tag = "  " if (t in title_of or t in marks) else "~ "
            extra = ""
            if origin[t] == "定义句":
                extra = f"   ← 定义句「…{t}…是 {defs[t][:26]}」"
            print(f"   {tag}{t}{extra}")
        print()

    print("（`~` = 计入噪声的候选；无标记 = 有标题/加粗/引号支撑）")


if __name__ == "__main__":
    main()
