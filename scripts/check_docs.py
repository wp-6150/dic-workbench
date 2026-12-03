#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""文档口径闸：全项目只许有一份「怎么用」的说明，任何文档都不许写「这一版和别的版本有什么不同」。

为什么要有它：说明散在好几份文件里时，改了一处忘了另一处，读的人按旧说明点不到按钮；
「本版新增 / 与上一版区别」这类对比只在发版公告里有意义，写进项目文档后只会越写越旧。
规则（用户 2026-12-03 定的）：
  1. 只有 `使用说明.md` 可以写「怎么做」。其它受管文档出现「怎么用 / 使用方法 / 操作步骤 / 快速开始」
     这类小节标题，就算违规 —— 正确做法是把那几行挪进 `使用说明.md`。
  2. 文件名里带「使用说明」的文档只许有一个（第二份说明书一律并进主手册）。
  3. 任何受管文档都不许写版本对比（「本版本 / 上一版 / 与上一版不同 / 本版新增 / 版本区别」）。

受管范围：项目根目录的 *.md 与 打包/ 下的 *.md。
**不在范围内**：文档/、docs/、.scratch/ 是设计资料与工程笔记（记的是「当初为什么这么定」），
AGENTS.md 是给 agent 的规则书 —— 这三类不写操作步骤，但也允许保留决策记录。

用法：  .venv/Scripts/python.exe scripts/check_docs.py [--quiet]
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANUAL = "使用说明.md"

USAGE_HEAD = re.compile(r"^#{1,6}[ \t]*.*(怎么用|使用方法|操作步骤|照着做|快速开始|上手步骤)")
VERSION_DIFF = re.compile(r"本版本|上一版|与上一版|本版新增|相较上一版|版本区别|本版与上一版")
MANUAL_NAME = re.compile(r"使用说明")


def other_manuals() -> list:
    """全项目里除根目录主手册之外的「使用说明 / 操作手册」类文件。

    主手册只有一份，其余地方再写一份（采集台、打包目录、某个子文件夹……）必然有一份先变旧。
    讲义正文（content/）与手写资源（handouts/）不算 —— 那是内容，不是操作手册。
    """
    skip = {"out", "数据", ".venv", "node_modules", "dist", "build", ".git", "__pycache__",
            "content", "handouts"}
    out = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in skip]
        for f in files:
            if not re.search(r"使用说明|使用指南|操作手册", f):
                continue
            if not f.lower().endswith((".md", ".txt", ".html", ".htm")):
                continue
            full = os.path.join(base, f)
            if os.path.abspath(full) == os.path.abspath(os.path.join(ROOT, MANUAL)):
                continue
            out.append(full)
    return out


def managed() -> list:
    out = []
    for name in sorted(os.listdir(ROOT)):
        p = os.path.join(ROOT, name)
        if os.path.isfile(p) and name.endswith(".md"):
            out.append(p)
    pack = os.path.join(ROOT, "打包")
    if os.path.isdir(pack):
        for base, _dirs, files in os.walk(pack):
            for f in sorted(files):
                if f.endswith(".md"):
                    out.append(os.path.join(base, f))
    return out


def main() -> int:
    quiet = "--quiet" in sys.argv
    bad = []
    manuals = []
    for p in managed():
        rel = os.path.relpath(p, ROOT).replace(os.sep, "/")
        try:
            text = open(p, encoding="utf-8").read()
        except OSError as e:
            bad.append((rel, 0, "读不出来：%s" % e))
            continue
        if MANUAL_NAME.search(os.path.basename(rel)):
            manuals.append(rel)
        # AGENTS.md 是规则书：它必须能把「不许写什么」原样引出来（「上一版 / 本版新增 / 版本区别」），
        # 所以版本对比这条规则不扫它 —— 否则规则本身会把闸门顶死（2026-12-03 实际踩到过一次）。
        RULEBOOK = "AGENTS.md"
        for i, line in enumerate(text.splitlines(), 1):
            if rel == MANUAL:
                pass  # 主手册可以有操作步骤，但同样不许写版本对比（下面继续查）
            elif USAGE_HEAD.match(line):
                bad.append((rel, i, "写「怎么用」的小节只许出现在 %s：%s" % (MANUAL, line.strip()[:40])))
            if VERSION_DIFF.search(line) and rel != RULEBOOK:
                bad.append((rel, i, "写了版本对比：%s" % line.strip()[:50]))
    for extra in other_manuals():
        rel = os.path.relpath(extra, ROOT).replace(os.sep, "/")
        bad.append((rel, 0, "这是第二份说明书 —— 内容并进 %s 后删掉这份" % MANUAL))
    if len(manuals) > 1:
        bad.append((", ".join(manuals), 0, "只能有一份使用说明，其余并进 %s" % MANUAL))
    if bad:
        print("[失败] 文档口径不合规，共 %d 处：" % len(bad))
        for rel, line, why in bad:
            print("  - %s:%s  %s" % (rel, line or "-", why))
        print("\n改法：操作步骤搬进 %s；版本对比整段删掉（历史留在 git 与设计资料里）。" % MANUAL)
        return 1
    if not quiet:
        print("[通过] 文档口径：只有一份使用说明（%s），受管文档里没有「怎么用」小节，也没有版本对比" % MANUAL)
    return 0


if __name__ == "__main__":
    sys.exit(main())