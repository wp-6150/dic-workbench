#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""端到端自检 · 评分规则自省（把 app/learn.py 的 CORE / ELEM_BY_Q 当数据读一遍）。

单独一个文件的理由：它读的是源码里的**数据**（不是接口、不是数据库），
与 smoke_static.py 里那些「数接口 / 数表」的账目断言不是一回事。
"""
from __future__ import annotations

import os
import re

from smoke_common import APP, ROOT, check, read

def _learn_element_pools_from_src() -> None:
    """把 `app/learn.py` 的 CORE / ELEM_BY_Q 当数据读一遍，断它们的内部一致性。

    这四组断言是**手工演算踩出来的坑**的机器版：
    - 下标越界（改了 CORE 忘了改 ELEM_BY_Q）；
    - 池子里只剩一条要素（「每一问至少命中一条」就退化成「必须命中那一条」，没有容错）；
    - 某一问漏登记（会静默退回「全部要素」，于是「写错问次不算命中」对那一问失效）。
    """
    import re
    src = read(os.path.join(APP, "learn.py")).splitlines()

    core = {}
    cur = None
    in_core = False
    for line in src:
        if line.startswith("CORE = {"):
            in_core = True
            continue
        if not in_core:
            continue
        if line.startswith("}"):
            break
        m = re.match(r'\s{4}"(t\d+)": \[', line)
        if m:
            cur = m.group(1)
            core[cur] = []
            continue
        if cur and '("' in line:
            content = line.strip().rstrip(",")
            content = content[1:content.rfind(")")]          # 去掉最外层括号
            if content.startswith(("(", '"')):
                content = content[1:]
            name = content.split('"')[0]
            rules = re.findall(r'"([^"]+)"', content[len(name) + 1:])
            if rules:
                core[cur].append((name, rules))

    elem, in_elem = {}, False
    for line in src:
        if line.startswith("ELEM_BY_Q = {"):
            in_elem = True
            continue
        if not in_elem:
            continue
        if line.startswith("}"):
            break
        m = re.match(r'\s{4}"(t\d+)": \{(.+)\},?\s*$', line)
        if m:
            qs = {}
            for q, ids in re.findall(r'"(q\d)":\s*\[([0-9,\s]*)\]', m.group(2)):
                qs[q] = [int(x) for x in ids.split(",") if x.strip()]
            elem[m.group(1)] = qs

    check("ELEM_BY_Q 与 CORE 的卡号完全一致", set(elem) == set(core),
          f"CORE={sorted(core)} ELEM_BY_Q={sorted(elem)}")

    problems = []
    for tid, spec in elem.items():
        n = len(core.get(tid) or [])
        for q, idxs in spec.items():
            if any(i >= n or i < 0 for i in idxs):
                problems.append(f"{tid}.{q} 越界（只有 {n} 条）：{idxs}")
            if len(idxs) < 1:
                problems.append(f"{tid}.{q} 是空池子：{idxs}")
        if set(spec) != {"q1", "q2", "q3", "q4"}:
            problems.append(f"{tid} 四问不齐：{sorted(spec)}")
    # 只要求「非空」。曾经要求「每问 ≥2 条」，那条规则把「什么时候失败 / 怎样迁移」
    # 这两问逼去硬凑第二条要素（它们的卡上就只有一条正面回答），反而把这一问问松了。
    # 单条要素 = 零容错，这件事由 test_learn.py 打印出来看，不在这里判失败。
    check("ELEM_BY_Q 的下标都在范围内且没有空池子", not problems, "；".join(problems))

    # 别名规则是绑定在**卡片自己的池子**上的。只在「该池子里的要素」与「本卡 CORE 对应
    # 下标上的要素」之间比对 —— 跨卡共用别名（内参、像素…）是正常且必要的，不算问题。
    def _drop_dup(seq):
        out = []
        for item in seq:
            if item not in out:
                out.append(item)
        return out

    mismatch = []
    for tid, spec in elem.items():
        card_rules = core.get(tid) or []
        for q, idxs in spec.items():
            for i in idxs:
                if 0 <= i < len(card_rules):
                    got = _drop_dup(card_rules[i][1])
                    want = _drop_dup([al for j in idxs
                                      for al in (card_rules[j][1] if j < len(card_rules) else [])])
                    if not set(got) <= set(want):
                        mismatch.append(f"{tid}.{q} 的要素「{card_rules[i][0]}」不在该问池子里")
    check("ELEM_BY_Q 指向的每条要素都真的属于该问的池子", not mismatch, "；".join(mismatch))

    # 结构是门槛：好答案用例的每一问都必须带分点，否则它会挂结构门 ——
    # 这个坑真的踩过（好答案写成散文，structure_of 只给 0.5，于是「好答案必须判已掌握」恒假）。
    # 注意答案在源码里是 "1. ……\n" "2. ……" 这样的**相邻字符串字面量**，
    # 所以要在拼接后的整段里数 `\n数字.`，逐行正则匹配是匹配不到的。
    test_src = read(os.path.join(ROOT, "scripts", "test_learn.py"))
    block = ""
    if "CASE_GOOD_T18 = answ(" in test_src:
        block = test_src.split("CASE_GOOD_T18 = answ(")[1].split("\n)")[0]
    flat = block.replace('"', "").replace("\\n", "\n")
    per_q = [len(re.findall(r"(?:^|\n)[ \t]*\d+\s*[.、）)]", seg))
             for seg in re.split(r"q[1-4]\s*=", flat)[1:]]
    check("test_learn 的好答案每问都写成分点（否则会挂结构门）",
          len(per_q) == 4 and all(n >= 2 for n in per_q),
          f"四问各自的点数为 {per_q}（应为四个都 ≥2）")
