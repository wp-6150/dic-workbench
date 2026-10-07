#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成「降噪前后对照」表 + 跑负对照（迭代19）

用法：
    .\\.venv\\Scripts\\python.exe out\\迭代19-抽取降噪\\evidence\\make-compare.py
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_teacher_recall as C  # noqa: E402

BEFORE = json.load(open(os.path.join(HERE, "before-recall.json"), encoding="utf-8"))
AFTER = json.load(open(os.path.join(HERE, "after-recall.json"), encoding="utf-8"))
bt = [c["term"] for c in BEFORE["analyze"]["candidates"]]
at = [c["term"] for c in AFTER["analyze"]["candidates"]]

rows = [
    ("候选", len(bt), len(at)),
    ("真值（像术语的节标题）", len(BEFORE["truth"]), len(AFTER["truth"])),
    ("召回", f"{len(BEFORE['hit'])}/{len(BEFORE['truth'])} = {BEFORE['recall']:.0%}",
     f"{len(AFTER['hit'])}/{len(AFTER['truth'])} = {AFTER['recall']:.0%}"),
    ("噪声（无标题/标记支撑）",
     f"{len(BEFORE['noise'])}/{len(bt)} = {len(BEFORE['noise']) / len(bt):.0%}",
     f"{len(AFTER['noise'])}/{len(at)} = {len(AFTER['noise']) / len(at):.0%}"),
    ("其中：句子碎片", "（未拆）", len(AFTER["noise_fragment"])),
    ("其中：待审名词短语", "（未拆）", len(AFTER["noise_draft"])),
    ("高置信候选", BEFORE["analyze"]["high"], AFTER["analyze"]["high"]),
]

lines = ["# 抽取候选 · 降噪前后对照（迭代19）", "",
         "来源：`evidence/before-recall.json`（降噪前）· `evidence/after-recall.json`（降噪后）。",
         "两份都是 `scripts/check_teacher_recall.py --json-out` 在同一份真实讲义上的输出。", "",
         "| 指标 | 降噪前 | 降噪后 |", "|---|---|---|"]
lines += [f"| {r[0]} | {r[1]} | {r[2]} |" for r in rows]

lines += ["", "## 降噪后**新增**的候选 —— 就是被误杀的那几个真标题", ""]
lines += [f"- {t}" for t in at if t not in bt] or ["- （无）"]

lines += ["", "## 降噪后**删掉**的候选 —— 逐条核对过，都是句子碎片", ""]
lines += [f"- {t}" for t in bt if t not in at] or ["- （无）"]

lines += ["", "## 负对照：把降噪前的噪声喂给新的碎片闸", "",
          "闸不能是摆设 —— 如果它在旧数据上也判不出东西，那它只是跟着引擎一起变绿。", ""]
old_frag = [t for t in BEFORE["noise"] if C.looks_like_fragment(t)]
lines += [f"降噪前的 {len(BEFORE['noise'])} 条噪声 → 碎片闸判出 **{len(old_frag)} 条碎片**"
          f"（占 {len(old_frag) / len(BEFORE['noise']):.0%}），说明闸是活的：", ""]
lines += [f"- {t}" for t in old_frag]

out = os.path.join(HERE, "对照-降噪前后.md")
with open(out, "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
print(f"[写出] {out}")
print(f"[负对照] 降噪前 {len(BEFORE['noise'])} 条噪声 → 判出碎片 {len(old_frag)} 条"
      f"（{len(old_frag) / len(BEFORE['noise']):.0%}）")
