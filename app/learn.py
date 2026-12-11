#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""DIC 课设工作台 · 复述评分（升级描述 §3.1 教学闭环）

设计纪律
--------
1. **完全离线**：本模块只有纯字符串运算，不发任何网络请求，不 import httpx/requests，
   也不 import 任何模型 SDK。断言见 scripts/test_learn.py 的 `test_no_network_import`。
2. 引擎是「规则的搬运」不是「模型的创作」（设计描述.md UX-06 决策①）：
   所有判定标准都来自卡片已有的结构化数据（术语名 / 英文名 / 公式符号 / 代码标识符 /
   自测题 / 标准表述），不凭空生成内容。
3. **无证据不写「已掌握」**：四项（准确性 / 结构 / 术语 / 迁移）全部通过才返回
   `mastered=True`；否则返回 `mastered=False` + 最关键的一处缺口 + 下一次复习问题。
4. 先指出最关键一处缺口，不做空泛夸奖（aisland-teach 教学原则）。

四项怎么算
----------
- 准确性：**四问各看各的要素**（`ELEM_BY_Q` 给每张卡指定每一问该讲到哪几条要素），
  该问至少讲到一条才算这一问过了；任一问没讲到 → 准确性不通过。写错问次不算命中
  （把「怎样工作」的答案写进「什么时候失败」记进 `evidence.cross_hits`，并单独成为一种缺口）。
  为什么不分问：把全部要素丢进一个池子时，「什么时候失败」只要泛泛提到术语就会命中
  「四段搬运链条」，等于没考边界条件。
- 结构：四问是否都答了 + 是否分点。它是**门槛**不是加分项 —— 没答全直接不通过。
- 术语：术语名 / 英文名 / 公式符号 / 代码标识符的命中与误用。
- 迁移：四问都要出现你自己的实验 / 数据 / 记录语境词（不要求四问各命中一个，算总数）。

怎么防「关键词堆砌就通过」
--------------------------
三项硬闸，任一触发即 `mastered=False`：
- `copied`：答案与卡片白话/类比文本存在 ≥12 字的连续重合（照抄卡片）。
- `all_same`：四问答案两两高度重复（复制粘贴同一段）。
- `keyword_stuffing`：结构分低（没分点或答得过短）但术语命中率很高 —— 这是把卡片上的
  术语抄成一串，不是讲明白了。
"""
from __future__ import annotations

import re

# 兼容搬运：这些名字住在 learn_base.py，老的 import 之后照旧可用。
from learn_base import (  # noqa: F401 对外名字必须留在本模块
    ACCURACY_PASS, ACC_MIN_PER_Q, COPY_RUN, COPY_TOTAL, DUP_ANSWERS, EN_STOP, EN_VARIANTS,
    FIELD_BY_Q, MIN_ANSWER_CHARS, QUESTIONS, SHORT_QN, TERMS_MIN_CATS, TRANSFER_PASS,
    TRANSFER_WORDS, _CODE_STOP, _EN_STOP, _PUNCT, _SPLIT_RE, _TITLE_GENERIC, _TITLE_QUANT,
    _TITLE_SPLIT, _WS_RE, _en_variants, _hit_any, bigrams, canonical, content_of,
    extract_code_ids, extract_en, extract_symbols, has_bullets, longest_common_run, lower,
    norm, similarity, term_keys,
)

# 兼容搬运：这些名字住在 learn_checks.py，老的 import 之后照旧可用。
from learn_checks import _critique, _next_question, detect_shortcuts, structure_of, transfer_of

# ============================================================ 关键要素（核心概念的别名）
# key 是写给人看的要素名，value 是「命中任一即算命中」的别名列表。
# 这些别名**全部来自卡片已有的结构化数据**或其直接同义说法，不是自由创作。
CORE = {
    "t15": [
        ("四段搬运链条", ["世界系", "相机系", "图像系", "像素系", "world", "camera", "image", "pixel"]),
        ("标定求的是链条上的未知数", ["标定", "未知数", "内参", "外参", "求"]),
        ("各系的单位与原点不同", ["原点", "单位", "毫米", "像素", "mm"]),
        ("谁也不能跳过中间某一站", ["跳过", "链条", "依次", "逐级", "直达", "不能省"]),
    ],
    "t16": [
        ("末尾补一个 1", ["补一个 1", "多补", "(x,y,1)", "x,y,1", "齐次", "homogeneous"]),
        ("平移变成矩阵乘法", ["矩阵乘法", "乘法", "乘一个矩阵", "相乘", "统一成"]),
        ("多步变换可以连乘", ["连乘", "叠", "一口气", "一长串", "复合", "叠加"]),
        ("差一个倍数表示同一点", ["倍数", "同一个点", "等价", "差一个", "缩放不变", "同一"]),
    ],
    "t17": [
        ("外参 = 站位与朝向", ["站位", "朝向", "位置", "姿态", "position", "orientation"]),
        ("R 管朝向 t 管平移", ["r ", "旋转", "平移到", "平移量", "t 管", "rotation", "translation", "tvec", "rvec"]),
        ("正交感与行列式为 1", ["正交", "det", "行列式", "单位", "i", "镜像"]),
        ("每换一个拍摄角度外参就变", ["每换", "每个姿态", "不同姿态", "每张", "角度就变", "变一次"]),
    ],
    "t18": [
        ("整体除以 z", ["除以 z", "除以z", "除 z", "/z", "z = 1", "z=1", "归一化"]),
        ("畸变加在这一层", ["畸变", "distort", "k1", "k2", "p1", "p2", "边界", "不成立", "换物体"]),
        ("与远近无关只与偏离光轴有关", ["远近", "偏离光轴", "光轴", "无关", "离轴", "半径"]),
        ("因此标定要拍不同位置", ["不同位置", "覆盖", "多帧", "角落", "边缘", "铺满", "画面各处"]),
    ],
}


def core_of(card: dict) -> list:
    """关键要素：优先用 CORE 里的人工校正表，缺表时退化为「卡片术语 + 英文名」。"""
    tid = card.get("id") or ""
    if tid in CORE:
        return CORE[tid]
    # 用 term_keys 而不是标题原文：标题带符号（「焦距 f」）时，
    # 只写「焦距」也该算用上了这张卡的词。术语项与准确性共用同一套键。
    _term = card.get("term") or "术语本身"
    items = [(_term, term_keys(_term) or [_term])]
    en = extract_en(card.get("en") or "")
    if en:
        items.append(("英文表达", en))
    return items


def key_elements(card: dict) -> dict:
    """卡片的结构化关键元素 —— 评分与「下一次复习问题」都从这里取。"""
    return {
        "term": card.get("term") or "",
        "en": card.get("en") or "",
        "group": card.get("group") or "",
        "core": core_of(card),
        "en_words": extract_en(card.get("en") or ""),
        "symbols": extract_symbols(card.get("formula") or ""),
        "code_ids": extract_code_ids(card.get("code") or ""),
    }


# ============================================================ 各问要回答的要素（标签）
# 每问只认属于它自己的那几条要素：把「什么时候失败」的答案写进「怎样工作」不算命中。
# 表里的下标对应 CORE 里各卡要素的序号，**机械、可解释、可复查**。
#
# 一个要素能进某一问的池子，必须同时满足两条：
#   ① 它正面回答这一问（次序语义对得上）；
#   ② 它是**学生讲自己那一摊事时自然会写出来的那种话**。
# 立这两条是因为下表真踩过坑（逐条演算 t15–t18 的答案时发现的，不是想当然）：
# t18 的 q4 原来把要素「与远近无关只与偏离光轴有关」也放了进去 —— 那是一条物理事实，
# 学生答「它怎样迁移到你的课设任务」时会说「我的记录里只拍了画面中间，看不到边缘」，
# 根本不会复述这条事实。它留在 q4 的池子里就制造了一个**谁都不该踩、也没打算让人踩的坑**：
# 讲得再对也过不了，因为那一条永远判 miss。所以 t18 的 q4 只留要素③（因此标定要拍不同位置）。
# 注意「池子非空但要素不可达」没有任何兜底（accuracy_of 里的 if not pool 只防空池），
# 也不会报错 —— 加新卡或改池子之后，必须回跑 scripts/test_learn.py 的三条「好答案」用例。
ELEM_BY_Q = {
    "t15": {"q1": [0, 1, 2], "q2": [0, 2], "q3": [3], "q4": [0, 1]},
    "t16": {"q1": [0, 1], "q2": [1, 2], "q3": [3], "q4": [0, 1, 3]},
    "t17": {"q1": [0, 1], "q2": [0, 1, 2], "q3": [3], "q4": [0, 1]},
    "t18": {"q1": [0, 2], "q2": [0, 1], "q3": [1, 2], "q4": [3]},
}


def accuracy_of(card: dict, answers: dict) -> tuple:
    """准确性：四问**各看各的要素**，写错问次不算命中。

    为什么分问而不是把全部要素丢进一个池子：如果不分问，「什么时候失败」这一问只要
    泛泛提到术语就能命中「四段搬运链条」，等于没考边界条件。分问之后每一问都必须
    讲出属于它的那几件事，才算这一问讲清楚了。

    返回 `(每问比例列表, 逐问明细, 漏掉的要素, 查串)`；每问比例只可能是
    0 / 1/3 / 2/3 / 1 这样跟该问要素条数对齐的值。
    """
    elements = key_elements(card)["core"]
    tid = card.get("id") or ""
    spec = ELEM_BY_Q.get(tid)
    # 没有人工要素表的卡（71 张里 67 张如此），fallback 里除了术语名还塞了「英文表达」。
    # 准确性是「讲没讲对」，不该逼中文口语的初学者在每一问都写英文；英文只在「术语」
    # 那一项作为四类证据之一计分。这里把英文从 fallback 的准确性要素里去掉。
    if tid not in CORE:
        elements = [el for el in elements if el[0] != "英文表达"]

    per_q, missed, cross, ratios = {}, [], [], []
    for qid, _title, _hint in QUESTIONS:
        pool = elements
        if spec and qid in spec:
            pool = [elements[i] for i in spec[qid] if 0 <= i < len(elements)]
        if not pool:
            pool = elements
        hit = [name for name, keys in pool if _hit_any(answers.get(qid, ""), keys)]
        per_q[qid] = {"pool": len(pool), "hit": hit}
        ratios.append(len(hit) / len(pool) if pool else 0.0)
        others = [other for other, _, _ in QUESTIONS if other != qid]
        for name, keys in pool:
            if name in hit:
                continue
            missed.append(name)
            if _hit_any(" ".join(answers.get(k, "") for k in others), keys):
                cross.append((qid, name))
    return ratios, per_q, missed, cross


def terminology_of(card: dict, all_text: str) -> tuple:
    """术语：**按四类算**（术语名 / 英文名 / 公式符号 / 代码标识符），不是每个符号一项。

    按类算的理由：一张卡可能带五六个符号，逐个计会逼学生为凑命中率去堆符号 ——
    那正是「术语堆砌」，是要挡的东西。四类之间是**同一个要求的四种证据通道**，
    所以判过看的是 `TERMS_MIN_CATS`（至少用上一类），返回的比例只用于展示与堆砌闸。

    返回 (比例, 命中类清单, 未命中类清单)。比例只会是 0 / .25 / .5 / .75 / 1。
    """
    el = key_elements(card)
    cats = []
    if el["term"]:
        cats.append(("术语名", term_keys(el["term"])))
    en_keys = []
    for w in el["en_words"]:
        en_keys.extend(_en_variants(w))
    if en_keys:
        cats.append(("英文名", en_keys))
    if el["symbols"]:
        cats.append(("公式符号", el["symbols"]))
    if el["code_ids"]:
        cats.append(("代码标识符", el["code_ids"]))
    if not cats:
        return 1.0, [], []
    hit = [name for name, keys in cats if _hit_any(all_text, keys)]
    miss = [name for name, keys in cats if not _hit_any(all_text, keys)]
    return len(hit) / len(cats), hit, miss


def score(card: dict, answers: dict, context_words=None) -> dict:
    """给一次复述打分。纯函数：给同样的输入永远给同样的输出。"""
    answers = {q: (answers.get(q) or "").strip() for q, _, _ in QUESTIONS}
    struct, struct_ok, blank = structure_of(answers)
    acc_q, per_q, missed, cross = accuracy_of(card, answers)
    all_text = " ".join(answers.values())
    term, term_hit, term_miss = terminology_of(card, all_text)
    trans, trans_words = transfer_of(answers, context_words or [])
    shortcuts = detect_shortcuts(card, answers, struct, term)
    shortcut_kinds = {k for k, _ in shortcuts}

    # 准确性：**每一问**都要讲到属于它的那几条要素（至少一条）。
    # 只看总命中率会让「四问里有三问讲得一样好、剩下一问空着」也算过 —— 那正是要挡的。
    weak_q = [(q, per_q[q]["hit"], per_q[q]["pool"])
              for q, _t, _h in QUESTIONS
              if len(per_q[q]["hit"]) < min(ACC_MIN_PER_Q, per_q[q]["pool"])]
    acc = sum(acc_q) / len(acc_q) if acc_q else 0.0
    acc_ok = not weak_q
    term_ok = len(term_hit) >= TERMS_MIN_CATS

    checks = [
        ("准确性", acc_ok,
         f"{acc:.0%}（{len(QUESTIONS) - len(weak_q)}/{len(QUESTIONS)} 问讲到）",
         f"每一问都讲到属于它的要素"),
        ("结构", struct >= 1.0 and not blank,
         f"{struct:.0%}" if not blank else f"缺 {len(blank)} 问",
         "四问都答 + 分点"),
        ("术语", term_ok and "keyword_stuffing" not in shortcut_kinds,
         f"{term:.0%}", "至少用上一类：术语名 / 英文名 / 公式符号 / 代码标识符"),
        ("迁移", trans >= TRANSFER_PASS, f"{trans} 个", f"≥{TRANSFER_PASS} 个你自己的语境词"),
    ]
    weak = [name for name, ok, _a, _b in checks if not ok]
    mastered = not weak and not shortcuts

    # ---- 先指出最关键一处缺口（顺序：抄写类 > 结构 > 准确性 > 术语 > 迁移）
    gap, feedback = _critique(
        card=card, checks=checks, shortcuts=shortcuts, blank=blank, missed=missed,
        cross=cross, term_miss=term_miss, term_ok=term_ok, term=term,
        trans_words=trans_words, acc=acc, trans=trans, per_q=per_q,
    )
    # 四项全过时不该再报「最关键的一处缺口：未达到掌握门槛」——
    # 2026-12-07 实测把这条显示在「已掌握」下面，自相矛盾。
    if mastered:
        gap = ""
        feedback = "四项都过，而且没有照抄或堆砌术语 —— 这次记「已掌握」，可以换下一张卡。"

    return {
        "term_id": card.get("id") or "",
        "term": card.get("term") or "",
        "mastered": mastered,
        "verdict": "已掌握" if mastered else "未掌握",
        "scores": {"accuracy": round(acc, 3), "structure": round(struct, 3),
                   "terms": round(term, 3), "transfer": trans},
        "checks": [{"name": n, "passed": ok, "got": got, "need": need}
                   for n, ok, got, need in checks],
        "weak": weak,
        "shortcuts": [{"kind": k, "detail": d} for k, d in shortcuts],
        "criticalGap": gap,
        "feedback": feedback,
        "nextQuestion": _next_question(card, weak, trans_words, missed),
        "evidence": {
            "term_hit": term_hit, "term_miss": term_miss,
            "transfer_words": trans_words, "accuracy_by_q": per_q,
            "cross_hits": [f"{q}：{name}" for q, name in cross],
        },
    }
