#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""teacher.py 自检：讲义 → 名词解释草稿（本地规则引擎）

卡片模型是「① 定义 + ② 通俗化解释」（见 GLOSSARY.md 名词解释）：
`def` 由引擎从讲义抽，`plain` **引擎永远留空**（讲给没学过的人听这件事规则引擎做不了），
`formula` / `code` 抽得到就填、抽不到留空。`analogy`（类比）已废除。

跑法：  .venv\\Scripts\\python.exe scripts\\check_teacher.py

检查三件事（对应引擎的三条承诺）：
  1. 能抽出术语        —— 不该漏掉讲义里明确定义的词
  2. 抽不到就留空      —— 绝不用模板话术把缺的段落"填满"（自测题除外，它是问句）
  3. 每条都带 evidence —— 可回溯到讲义原文
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import teacher  # noqa: E402

SAMPLE = """
# 第二部分 · 2D-DIC 图像匹配引擎

## 3.1 子集（Subset）

子集是指在参考图像上以某个点为中心、取一个 (2M+1)×(2M+1) 的方形窗口。
子集大小很关键：太小则相关函数噪声大，太大则变形不均匀导致匹配失败。
就像用放大镜看报纸：放大镜太大，一格里混进了不同行的字；太小，字又数不清。
代码落点：OpenCV 里可以用 `cv2.matchTemplate`，但亚像素那一层得自己实现。

$$C_{ZNCC} = \\frac{\\sum (f - \\bar f)(g - \\bar g)}{\\sqrt{\\sum (f-\\bar f)^2 \\sum (g-\\bar g)^2}}$$

## 3.2 形函数（Shape Function）

形函数是用来描述子集内部变形模式的数学表达，一阶形函数包含 6 个参数。
一阶形函数即可描述平移、旋转、正应变与切应变。

## 3.3 IC-GN

IC-GN 指的是逆组合高斯-牛顿迭代法，它把 Hessian 矩阵固定在参考图像上算一次。
好比爬山时先看清地形再迈步，每一步的坡度都在起点就算好了，不用每步重算。
"""


def main() -> int:
    fails = []

    a = teacher.analyze(SAMPLE)
    print("=" * 60)
    print(f"讲义 {a['chars']} 字 / {a['sections']} 段 → 候选 {a['count']} 条"
          f"（高 {a['high']} · 中 {a['mid']} · 低 {a['low']}）")
    print("=" * 60)

    cards = teacher.generate(SAMPLE, part='B', handout_id='ho-test')
    for c in cards:
        print(f"\n▸ {c['term']}  [{c['confidence']} · {c['coverage']}/5]"
              f"{'  en=' + c['en'] if c['en'] else ''}")
        for k, label in (('def', '① 定义'), ('plain', '② 通俗化'),
                         ('formula', '③ 公式'), ('code', '④ 代码'), ('quiz', '⑤ 自测')):
            v = c[k]
            print(f"   {label}: {v[:90] if v else '（讲义里没写 → 留给老师补）'}")
        if c['needs']:
            print(f"   needs = {c['needs']}")
        if not c['evidence'].get('def') and not c['evidence'].get('section'):
            fails.append(f"{c['term']}: 无 evidence")

    # ---- 断言 1：三个明确定义的术语必须抽到 ----
    terms = {c['term'] for c in cards}
    for must in ('子集', '形函数', 'IC-GN'):
        if must not in terms:
            fails.append(f"漏抽术语：{must}")
    print("\n[1] 术语抽取：", "通过" if not fails else "失败")

    # ---- 断言 2：抽不到的段落必须留空（不许编） ----
    # 形函数那一节只写了定义句，没写公式；通俗化解释更是引擎永远不产出的东西。
    for c in cards:
        if c['term'] == '形函数':
            if c['plain']:
                fails.append("形函数：通俗化解释只能人写，引擎却填了内容 → 涉嫌编造")
            if c['formula']:
                fails.append("形函数：讲义没写公式，却被填了内容 → 涉嫌编造")
    # 全体：引擎产出的每张卡都不许自带 analogy（该字段已废除）
    for c in cards:
        if c.get('analogy'):
            fails.append(f"{c['term']}：产出了已废除的 analogy 字段")
    print("[2] 缺段留空：", "通过" if not [f for f in fails if '编造' in f or '废除' in f] else "失败")

    # ---- 断言 3：噪音不要太多 ----
    junk = [c['term'] for c in cards if c['term'] in teacher.STOPWORDS
            or len(c['term']) > teacher.MAX_TERM]
    if junk:
        fails.append(f"纳入停用词/超长词：{junk}")
    print(f"[3] 噪声控制：候选 {len(cards)} 条，明显噪音 {len(junk)} 条")

    print("=" * 60)
    if fails:
        print("发现 %d 个问题：" % len(fails))
        for f in fails:
            print("  ×", f)
        return 1
    print("全部通过")
    return 0


if __name__ == '__main__':
    sys.exit(main())
