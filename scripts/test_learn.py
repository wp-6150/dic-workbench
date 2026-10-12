#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""复述评分引擎的单元测试（升级描述 §3.1 / 验收 11、12）

怎么跑
------
    cd DIC课设工作台
    .venv/Scripts/python scripts/test_learn.py      # Windows
    .venv/bin/python scripts/test_learn.py          # macOS / Linux

只依赖标准库。退出码 0 = 全过，1 = 有断言挂了。

这个文件要证明两件事
--------------------
1. **作弊答案过不了**：照抄卡片原文 / 四问填同一段 / 堆术语不解释 —— 三类都必须
   被判 `mastered=False`，并且 `shortcuts` 里出现对应的闸名。
2. **完全离线**：`test_no_network_import` 直接读 `app/learn.py` 的源码，断言里面没有
   requests / urllib / socket / http.client / httpx / aiohttp / openai 之类的 import。
   验收 12 要的是「复述评分不发任何外部请求」，这条断言就是那个证据。

注意：这里的期望值都是**手工对着 learn.py 的规则逐条推出来的**（不是跑一遍抄下来的）。
如果哪天改了 CORE / ELEM_BY_Q / 阈值，这里的期望值要跟着重推 —— 这正是它存在的意义。

写用例时要同时满足两件事（否则用例本身在测错东西）
--------------------------------------------------
- 结构是**门槛**：四问都得答，而且**每一问都要分点**（`has_bullets`：至少两行带
  列表符号，或者带分号且去标点后 ≥40 字）。好答案用例的每一问都老老实实写成两行。
- 好答案**不能**与卡片 plain/analogy 有 ≥12 字的连续重合，否则会被 `copied` 闸拦下来。
  改好答案时务必换掉和卡片一模一样的说法 —— 这个坑在 t17/t18 上各踩过一次。
"""
from __future__ import annotations

import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

import learn  # noqa: E402

if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

PASSED, FAILED = [], []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        PASSED.append(name)
        print(f"  ok   {name}")
    else:
        FAILED.append((name, detail))
        print(f"  FAIL {name}  {detail}")


def load_card(tid: str) -> dict:
    path = os.path.join(ROOT, "data", "terms.json")
    with open(path, "r", encoding="utf-8") as fh:
        cards = json.load(fh)
    for c in cards:
        if c.get("id") == tid:
            return c
    raise SystemExit(f"data/terms.json 里没有卡片 {tid}")


def answ(**kw) -> dict:
    out = {"q1": "", "q2": "", "q3": "", "q4": ""}
    out.update(kw)
    return out


# ============================================================ 用例
# 三条好答案：每问两行、带「1. 2.」列表符号，并且刻意避开卡片原文的说法。

CASE_GOOD_T17 = answ(
    q1="1. 外参记的是相机站在世界坐标里的位置和朝向。\n"
       "2. 做三维重建时不知道这个姿态，标定板上的点和照片像素就没法对齐。",
    q2="1. 先把坐标轴转过去，这一步是旋转矩阵 R。\n"
       "2. 再把原点挪多远，这一步是平移向量 t。两者合起来才把点送进相机系。",
    q3="1. 相机一换机位，位置和朝向就都变了，所以外参也跟着变一次。\n"
       "2. 同一个姿态如果写出两份不同的值，那一定是哪一步算错了。",
    q4="1. 我的实验里摆棋盘格换机位，每一张正好对应一套不同的位置和朝向。\n"
       "2. 算完我会把重投影误差对照验收指标看一遍，超了就重拍。",
)

CASE_GOOD_T18 = answ(
    q1="1. 直接拿像素去算畸变不行，因为像素的疏密会跟着分辨率变。\n"
       "2. 先把尺度统一掉，畸变才有稳定的参照，这是归一化的意义。",
    q2="1. 把坐标的每个分量都除掉它的 z 值，尺度就落到了同一档。\n"
       "2. 结果是一组比例坐标 z=1；畸变系数 k1、k2 作用在这组坐标上，不是像素上。",
    q3="1. 它只跟点偏出光轴多少有关，跟物体放多远没关系。\n"
       "2. 换个镜头焦距就得把畸变系数重标一遍，否则边缘对不上。",
    q4="1. 我的实验里标定板只铺满画面中间，角落那点畸变根本没人管。\n"
       "2. 所以我专门补拍了几帧边角，把这些图像一起写进我的实验记录。",
)

# 好答案 t15：故意不写得像 t17/t18，用来验证「同一套规则对第三张卡也成立」
CASE_GOOD_T15 = answ(
    q1="1. 一个点从试件走到照片上，中间要过好几套坐标系。\n"
       "2. 缺了任何一站，像素和实物尺寸的对应关系就说不清楚。",
    q2="1. 世界系的原点是自己在试件上定的；相机系把原点放在镜头光心上，z 轴顺着光轴朝前。\n"
       "2. 图像系的单位是毫米；像素系把原点放在图像左上角，单位是像素。",
    q3="1. 中间任何一站都不能省。跳过图像系直接用像素，尺度就对不上。\n"
       "2. 整条链条在白板上都推不出来，更别说拿它去验收。",
    q4="1. 我的实验里棋盘格角点先在像素系点出来，最后要换回世界系才知道实际多长。\n"
       "2. 这一步要是对不上，验收指标里的尺寸误差就解释不了。",
)

CASE_LAZY_T18 = answ(
    q1="不知道",
    q2="除以z",
    q3="畸变没标好就会不准。",
    q4="以后应该会用到吧。",
)

CASE_SAME_T18 = answ(
    q1="归一化把点投到比例平面上。",
    q2="归一化把点投到比例平面上。",
    q3="归一化把点投到比例平面上。",
    q4="归一化把点投到比例平面上。",
)

CASE_COPIED_T18 = answ(
    q1="1. 把相机坐标系中的点除以 Z_c，得到 x = X_c/Z_c、y = Y_c/Z_c。\n"
       "2. 这个虚拟平面上 Z_c = 1，称为归一化平面。",
    q2="1. 一个「除掉了远近影响」的中间平面。\n"
       "2. 真实现实里，同样的物体离得远，在图像上就小；除以 Z_c 之后，远近这个因素被剥掉，只剩下方向。",
    q3="1. 所以内参矩阵的作用就变成了：把归一化平面上的方向，换算成像素坐标。\n"
       "2. 这样内参（相机自己的事）和外参（相机放在哪的事）就彻底分开了。",
    q4="1. 我的实验里会用归一化平面算畸变，记录实验数据。\n"
       "2. 这样图像之间才可比。",
)

CASE_STUFFED_T18 = answ(
    q1="归一化平面 归一化 畸变 光轴 内参 外参 投影 齐次 旋转矩阵 平移向量 "
       "X_c Y_c Z_c k1 k2 distort projectPoints undistortPoints triangulate "
       "以上都是关键术语",
    q2="除以z 没别的了",
    q3="边界是不成立的 换物体就不成立 反正就是有条件",
    q4="我的实验里会用到它 记录数据时会看图像",
)

# 四问答得都挺长、术语也用对了，但**一个词表里的语境词都没提**（我的 / 实验 / 数据 /
# 记录 / 图像 / 结果 / 标定 …）—— 专门用来把「迁移」这一项单独摘出来测：
# 它必须不过，而其余三项照常过。
# 注意 q4 必须真的讲到「什么时候用得上」那个要素，否则挂的是准确性而不是迁移，
# 这条用例就测不到它要测的东西了（第一次真跑时就是这样挂的）。
CASE_NO_TRANSFER_T18 = answ(
    q1="1. 直接拿像素去算畸变不行，因为像素的疏密会跟着分辨率变。\n"
       "2. 先把尺度统一掉，畸变才有稳定的参照，这是归一化的意义。",
    q2="1. 把坐标的每个分量都除掉它的 z 值，尺度就落到了同一档。\n"
       "2. 得到的就是一组比例坐标 z=1；畸变系数 k1、k2 作用在这组坐标上，不是像素上。",
    q3="1. 它只跟点偏出光轴多少有关，跟物体放多远没关系。\n"
       "2. 换个镜头焦距就得把畸变系数重标一遍，否则边缘对不上。",
    q4="1. 所以拍摄时要覆盖到画面各处，不能只拍中间那一块。\n"
       "2. 角落和边缘也要拍到，否则那些地方的畸变没人校验。",
)


def expect(tid: str, answers: dict, *, mastered: bool, shortcuts=(), gap_has=(),
           label: str = "") -> dict:
    """跑一次评分并按预期逐条对账。失败时把逐问明细打出来，方便定位。"""
    card = load_card(tid)
    res = learn.score(card, answers)
    kinds = {s["kind"] for s in res["shortcuts"]}
    tag = f"[{label or tid}]"
    print(f"\n{tag} {card['term']} —— {res['verdict']} "
          f"acc={res['scores']['accuracy']} struct={res['scores']['structure']} "
          f"terms={res['scores']['terms']} trans={res['scores']['transfer']} "
          f"shortcuts={sorted(kinds) or '无'}")

    check(f"{tag} mastered == {mastered}", res["mastered"] is mastered,
          f"实际 {res['mastered']}，checks={[(c['name'], c['passed']) for c in res['checks']]}")
    check(f"{tag} verdict 只有「已掌握 / 未掌握」两种",
          res["verdict"] in ("已掌握", "未掌握"),
          f"实际 {res['verdict']!r}")
    for k in shortcuts:
        check(f"{tag} 命中硬闸 {k}", k in kinds, f"实际 {sorted(kinds)}")
    for frag in gap_has:
        check(f"{tag} 最关键缺口提到「{frag}」", frag in (res["criticalGap"] or ""),
              f"实际 criticalGap={res['criticalGap']!r}")
    # 不变量：没掌握就必须给出下一步该干什么
    if not mastered:
        check(f"{tag} 未掌握时给出「下一次复习问题」", bool(res["nextQuestion"].strip()))
        check(f"{tag} 未掌握时给出具体缺口", bool((res["criticalGap"] or "").strip()))
    # 不变量：不给空泛夸奖
    praise = ("很棒", "真棒", "非常好", "太厉害了", "答得真好", "完全正确", "优秀")
    check(f"{tag} 反馈里没有空泛夸奖", not any(p in (res["feedback"] or "") for p in praise))
    # 不变量：反馈必须说清「这一次评了什么」
    check(f"{tag} 返回四项分数", set(res["scores"]) == {"accuracy", "structure", "terms", "transfer"})
    return res


def main() -> int:
    print("=" * 72)
    print("复述评分引擎 · 单元测试（离线）")
    print("=" * 72)

    # ---------------------------------------------------------- 好答案
    print("\n--- 好答案：应当判「已掌握」 ---")
    r17 = expect("t17", CASE_GOOD_T17, mastered=True, label="好答案-外参")
    r18 = expect("t18", CASE_GOOD_T18, mastered=True, label="好答案-归一化")
    r15 = expect("t15", CASE_GOOD_T15, mastered=True, label="好答案-四坐标系")
    for tag, r in (("t15", r15), ("t17", r17), ("t18", r18)):
        check(f"好答案-{tag} 四项 check 全过", all(c["passed"] for c in r["checks"]),
              f"未过：{[c['name'] for c in r['checks'] if not c['passed']]}")
        # 好答案不该撞任何硬闸 —— 撞了就说明用例本身写成了「看起来像抄的」
        check(f"好答案-{tag} 没有触发硬闸", not r["shortcuts"],
              f"实际 {[s['kind'] for s in r['shortcuts']]}")

    # ---------------------------------------------------------- 及格 / 敷衍
    print("\n--- 敷衍答案：应当判「未掌握」，但要给出具体缺口 ---")
    expect("t18", CASE_LAZY_T18, mastered=False,
           gap_has=("解决什么问题",), label="敷衍")

    # ---------------------------------------------------------- 作弊答案
    print("\n--- 作弊答案 A：四问填同一段 ---")
    expect("t18", CASE_SAME_T18, mastered=False, shortcuts=("all_same",),
           label="作弊-复制粘贴")

    print("\n--- 作弊答案 B：照抄卡片原文 ---")
    expect("t18", CASE_COPIED_T18, mastered=False, shortcuts=("copied",),
           label="作弊-照抄")

    print("\n--- 作弊答案 C：堆术语不解释 ---")
    expect("t18", CASE_STUFFED_T18, mastered=False, shortcuts=("keyword_stuffing",),
           label="作弊-堆术语")

    # ---------------------------------------------------------- 确定性
    print("\n--- 纯函数：同样输入必须同样输出 ---")
    card = load_card("t18")
    a = learn.score(card, CASE_GOOD_T18)
    b = learn.score(card, CASE_GOOD_T18)
    check("两次评分完全一致（无随机、无时间依赖）", a == b)

    # ---------------------------------------------------------- 迁移
    print("\n--- 迁移：挂到自己实验上才算 ---")
    r_no = expect("t18", CASE_NO_TRANSFER_T18, mastered=False, label="不提自己的任务")
    by_name = {c["name"]: c["passed"] for c in r_no["checks"]}
    check("不提自己的实验/数据/记录时，只有「迁移」这一项不过",
          by_name == {"准确性": True, "结构": True, "术语": True, "迁移": False},
          f"实际 {by_name}")
    check("迁移缺口说的是「没挂到自己的任务上」",
          "挂到你自己的任务上" in (r_no["criticalGap"] or "")
          or "没有把它挂到" in (r_no["criticalGap"] or ""),
          f"实际 {r_no['criticalGap']!r}")

    r_ctx = learn.score(card, CASE_GOOD_T18, context_words=["边角"])
    r_plain = learn.score(card, CASE_GOOD_T18)
    # 「把实验名当语境词传进来」的正确测法：这个词**得真的出现在答案里**才算命中 ——
    # 原先的用例传了「镜头标定实验」又要求它出现在命中清单里，那是把「传进来」当成了
    # 「算命中」，用例本身写错了（第一次真跑时挂在这里）。
    check("答案里出现过的实验名被当语境词传进来时，会进迁移词清单并让计数 +1",
          "边角" in r_ctx["evidence"]["transfer_words"]
          and r_ctx["scores"]["transfer"] == r_plain["scores"]["transfer"] + 1,
          f"实际 {r_ctx['evidence']['transfer_words']}，"
          f"计数 {r_ctx['scores']['transfer']} vs 不传时 {r_plain['scores']['transfer']}")
    check("答案里没出现的词传进来也不会被算成命中",
          learn.score(card, CASE_GOOD_T18, context_words=["卷帘快门"])["scores"]["transfer"]
          == r_plain["scores"]["transfer"])

    # ---------------------------------------------------------- 离线红线
    print("\n--- 验收 12：复述评分完全离线 ---")
    src = open(os.path.join(ROOT, "app", "learn.py"), "r", encoding="utf-8").read()
    for bad in ("requests", "urllib", "socket", "http.client", "httpx", "aiohttp",
                "openai", "anthropic", "dashscope", "zhipu"):
        pat = r"^\s*(import|from)\s+" + re.escape(bad) + r"\b"
        check(f"learn.py 不 import {bad}",
              not re.search(pat, src, re.M),
              "发现网络/模型 SDK import")
    only_std = set(re.findall(r"^\s*import\s+([a-z_.]+)", src, re.M))
    check("learn.py 只有标准库 import", only_std <= {"re"}, f"实际 {sorted(only_std)}")
    check("learn.py 源码里没有 http:// 或 https://",
          "http://" not in src and "https://" not in src,
          "发现外链")

    # ---------------------------------------------------------- 卡片数据自检
    print("\n--- 卡片数据：CORE / ELEM_BY_Q 的下标不能越界 ---")
    for tid, spec in learn.ELEM_BY_Q.items():
        c = load_card(tid)
        n = len(learn.core_of(c))
        for q, idxs in spec.items():
            check(f"{tid} {q} 的要素下标都在范围内", all(0 <= i < n for i in idxs),
                  f"要素只有 {n} 条，却引用了 {idxs}")
    for tid in learn.CORE:
        load_card(tid)          # 卡片不存在会直接抛，等于断言
    check("CORE 里的四张卡都能在 data/terms.json 里找到", True)
    # ELEM_BY_Q 的四问必须齐全 —— 漏一问会让那一问静默退回「全部要素」，
    # 于是「写错问次不算命中」这条规则对那一问就失效了。
    for tid, spec in learn.ELEM_BY_Q.items():
        check(f"{tid} 的 ELEM_BY_Q 四问齐全",
              set(spec) == {"q1", "q2", "q3", "q4"}, f"实际 {sorted(spec)}")
    # 每一问的池子至少要有一条要素 —— **空的池子**才是硬错（那一问会静默退回
    # 「全部要素」，等于「写错问次不算命中」这条规则对它失效）。
    # 原先这里要求「每问 ≥2 条」，是想让单条要素的池子被人看见；但那条规则本身是错的：
    # 「什么时候失败」「怎样迁移」这两问在有的卡上**就只有一条**要素正面回答它
    # （t15/t16/t17 的 q3、t18 的 q4），硬凑第二条会把不回答这一问的要素塞进去，
    # 反而让这一问变松。所以改成：池子 ≥1 条放行，但只有一条时**打印出来**
    # ——「零容错」这件事必须被看见，只是不该判失败（第一次真跑时它报了 4 条假失败）。
    thin = []
    for tid, spec in learn.ELEM_BY_Q.items():
        for q, idxs in spec.items():
            check(f"{tid} {q} 至少一条要素", len(idxs) >= 1, f"实际 {idxs}")
            if len(idxs) == 1:
                thin.append(f"{tid}.{q}")
    if thin:
        print(f"  [注意] 只有 1 条要素的问次（等于零容错，设计上要知情）：{'、'.join(thin)}")

    # ---------------------------------------------------------- 汇总
    print("\n" + "=" * 72)
    print(f"通过 {len(PASSED)} 条，失败 {len(FAILED)} 条")
    for name, detail in FAILED:
        print(f"  FAIL {name}  {detail}")
    print("=" * 72)
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
