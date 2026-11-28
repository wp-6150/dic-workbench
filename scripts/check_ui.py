#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""界面自检：专拦「导航/视图不同步」和「JS 指向已删节点」这两类真出过的事故。

两次真实事故：
  1. 删了视图忘了改侧栏 → 点进去是空白；
  2. JS 里还绑着已删元素 → 启动阶段抛 null.onclick，整页停在「读取中…」。
两者都能用静态扫描提前发现，所以不再靠收盘时想起来。

用法：  .venv/Scripts/python.exe scripts/check_ui.py
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML = os.path.join(ROOT, 'app', 'static', 'index.html')
JS_DIR = os.path.join(ROOT, 'app', 'static', 'js')
# 允许「绑定了但节点不在」的 id：这些块由 _el() 空壳兜住（历史欠账，见决策记录第六节）
ALLOW_MISSING = set()


def main() -> int:
    html = open(HTML, encoding='utf-8').read()
    nav = set(re.findall(r'data-v="([a-z0-9-]+)"', html))
    views = set(re.findall(r'<section class="view[^"]*" id="v-([a-z0-9-]+)"', html))
    ids = set(re.findall(r'id="([A-Za-z0-9_-]+)"', html))

    problems = []
    for v in sorted(nav - views):
        problems.append('侧栏有 data-v="%s"，但没有对应的 <section id="v-%s">' % (v, v))
    for v in sorted(views - nav):
        problems.append('<section id="v-%s"> 存在，但侧栏没有入口' % v)

    for name in sorted(os.listdir(JS_DIR)):
        if not name.endswith('.js'):
            continue
        src = open(os.path.join(JS_DIR, name), encoding='utf-8').read()
        # 只查「绑定」：启动阶段对已删元素赋值 onclick / 调 addEventListener 会直接抛错、
        # 把整个单页应用卡死在「读取中…」（真实事故）。函数体内读值的地方是历史欠账，
        # 不影响启动，这里不报（列在决策记录第六节的欠账里）。
        for m in re.finditer(r"\$\('#([A-Za-z0-9_-]+)'\)\.(onclick|onchange|onsubmit|oninput|addEventListener)", src):
            rid = m.group(1)
            if rid in ids or rid in ALLOW_MISSING:
                continue
            line = src[:m.start()].count(chr(10)) + 1
            problems.append('%s:%d 引用了页面上不存在的 #%s' % (name, line, rid))

    if problems:
        print('[界面自检] %d 处问题：' % len(problems))
        for p in problems:
            print('  - ' + p)
        return 1
    print('[界面自检] 导航与视图一致（%d 个入口 / %d 个视图），JS 引用的 id 全部存在' % (len(nav), len(views)))
    return 0


if __name__ == '__main__':
    sys.exit(main())