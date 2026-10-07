#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""机械改动：给 14 个侧栏项的纯文本套上 <span class="lbl">。

为什么需要：升级描述 §3.4 要求宽屏可把侧栏折成图标条。折起时靠 CSS 隐藏 .lbl，
但原来标签是裸文本节点（`<span class="idx">①</span>总览流程<span class="dot">`），
CSS 选不中裸文本，只能连图标一起隐藏 —— 那就没有图标条了。

规则（严格字面匹配，不猜）：
  1. 只处理 index.html 里 `<div class="nav-i"...>` 开头、`</div>` 结尾的单行；
  2. 把 `<span class="idx">X</span>` 之后、`<span class="dot"` 之前的裸文本
     包成 `<span class="lbl">…</span>`；
  3. 已经包过的跳过 —— 重复运行结果一致（幂等）。

跑法：python scripts/fix_content_02.py
"""
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, "app", "static", "index.html")

LINE_RE = re.compile(
    r'^(?P<head>\s*<div class="nav-i[^"]*"[^>]*>)(?P<idx><span class="idx">[^<]*</span>)'
    r'(?P<lbl>[^<]+)(?P<tail><span class="dot".*)$'
)


def fix_line(line: str):
    """返回 (新行, 是否改动)。"""
    m = LINE_RE.match(line)
    if not m:
        return line, False
    lbl = m.group("lbl")
    if lbl.startswith('<span class="lbl">') or not lbl.strip():
        return line, False
    new = (m.group("head") + m.group("idx")
           + '<span class="lbl">' + lbl + "</span>" + m.group("tail"))
    return new, True


def main() -> int:
    with io.open(TARGET, encoding="utf-8") as f:
        lines = f.read().split("\n")

    changed = 0
    out = []
    for i, line in enumerate(lines, 1):
        new, did = fix_line(line)
        if did:
            changed += 1
            print(f"line {i}: {line.strip()}")
            print(f"      -> {new.strip()}")
        out.append(new)

    if changed:
        with io.open(TARGET, "w", encoding="utf-8", newline="") as f:
            f.write("\n".join(out))
    print(f"\n{'改了' if changed else '无需改动'} {changed} 行 -> {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
