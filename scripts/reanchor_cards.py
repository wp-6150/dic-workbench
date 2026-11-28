#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把名词卡的「## N.N 小节名」重新挂到新讲义的小节上（2026-11-28 重构，迁移用）。

为什么要有这一步：
  名词卡（费曼解释）是手写内容，按「## N.N 小节名」挂节；节名一旦对不上 data/guide.json
  的小节，页面上就**静默挂不上**（check_content.py 的 D 项就是盯这个）。
  换讲义源后节名改了（例：3.5 DuoDIC 代码对照 → 3.6 DuoDIC 代码对照，
  4.3 立体标定方法 → 4.4 立体标定：从两幅图的 F 到相机的 R、t），
  所以按「同章内标题最相似」把旧节名映射到新节名，**卡片正文一个字不改**。

用法：
    .venv/Scripts/python.exe scripts/reanchor_cards.py --dry-run   # 只看映射表
    .venv/Scripts/python.exe scripts/reanchor_cards.py             # 落盘
"""
from __future__ import annotations

import argparse
import difflib
import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTENT = os.path.join(ROOT, "content")
DATA = os.path.join(ROOT, "data")
SEC_RE = re.compile(r"^##[ \t]+(.+?)[ \t]*$", re.M)
NUM_RE = re.compile(r"^(\d+(?:\.\d+)*)\s*")
MIN_RATIO = 0.55

# 标题相似度兜不住的两处（第4章整体后移一节，旧 4.3 讲的其实是新的 4.4）：
OVERRIDES = {
    "4.3 立体标定方法": "4.4 立体标定：从两幅图的 F 到相机的 R、t",
}


def load_sections():
    """新讲义的全部小节：(编号, 标题)。"""
    path = os.path.join(DATA, "handout.json")
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    out = []
    for ch in doc.get("chapters") or []:
        for s in ch.get("sections") or []:
            out.append((s.get("num") or "", s.get("title") or ""))
    return out


def best_match(title, secs):
    if title.strip() in OVERRIDES:
        tgt = OVERRIDES[title.strip()]
        return next((s for s in secs if s[1].strip() == tgt), (None, tgt)), 1.0
    num = NUM_RE.match(title.strip())
    num = num.group(1) if num else ""
    chap = num.split(".")[0] if num else ""
    pool = [s for s in secs if chap and (s[0].split(".")[0] == chap)] or secs
    best, ratio = None, 0.0
    for snum, stitle in pool:
        # 只按标题相似度，不给「同编号」加分：第4章整体后移了一节，
        # 加分会让「4.3 立体标定方法」错配到新 4.3（八点法）上（实测踩过）。
        r = difflib.SequenceMatcher(None, title.strip(), stitle.strip()).ratio()
        if r > ratio:
            best, ratio = (snum, stitle), r
    return best, min(ratio, 1.0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    secs = load_sections()
    known = {t.strip() for _, t in secs}
    print("[新讲义] %d 个小节" % len(secs))

    files = sorted(glob.glob(os.path.join(CONTENT, "章节*", "*.md")))
    files += sorted(glob.glob(os.path.join(CONTENT, "代码对照", "*.md")))
    changed = 0
    for path in files:
        rel = os.path.relpath(path, ROOT)
        text = io.open(path, encoding="utf-8").read()
        out, edits = [], []
        pos = 0
        is_coderef = "代码对照" in rel
        for m in SEC_RE.finditer(text):
            title = m.group(1).strip()
            out.append(text[pos:m.start()])
            pos = m.end()
            # 代码对照卡的 ## 是卡片名、不是小节名，不能改（它靠 section: 字段挂节）
            if is_coderef or title in known:
                out.append(m.group(0))
                continue
            hit, ratio = best_match(title, secs)
            if not hit or ratio < MIN_RATIO:
                edits.append((title, "（没找到像的小节，保持原样）"))
                out.append(m.group(0))
                continue
            edits.append((title, hit[1]))
            out.append("## " + hit[1])
            changed += 1
        out.append(text[pos:])
        newtext = "".join(out)
        # 代码对照卡不是按 ## 挂节，而是每张卡里写一行 section: N.N 节名 ——
        # 那 13 张卡的节名同样要跟新讲义对齐，否则静默挂不上。
        if "代码对照" in rel:
            lines = []
            for line in newtext.split("\n"):
                m2 = re.match(r"^(section:[ 	]*)(.+?)[ 	]*$", line)
                if m2 and m2.group(2).strip() not in known:
                    hit2, ratio2 = best_match(m2.group(2), secs)
                    if hit2 and ratio2 >= MIN_RATIO:
                        edits.append((m2.group(2), hit2[1]))
                        lines.append(m2.group(1) + hit2[1])
                        changed += 1
                        continue
                lines.append(line)
            newtext = "\n".join(lines)
        out = [newtext]
        if edits:
            print("[%s]" % rel)
            for old, new in edits:
                print("   %s\n     -> %s" % (old, new))
            if not args.dry_run:
                io.open(path, "w", encoding="utf-8", newline="\n").write("".join(out))
    print("[合计] 改挂 %d 处%s" % (changed, "（dry-run，未落盘）" if args.dry_run else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
