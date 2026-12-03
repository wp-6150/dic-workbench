# -*- coding: utf-8 -*-
"""复述评分引擎的另一半：结构 / 迁移两门、捷径检测、点评与下一问。

2026-12 从 app/learn.py 纯搬家而来：被搬的代码逐字未改。
依赖方向单向：本模块 -> learn_base；learn.py 再把它 import 回去。
"""
from __future__ import annotations

# 从 learn.py 的原位置搬来，这里按原样 import 回来用（单向依赖）。
from learn_base import (
    COPY_RUN, COPY_TOTAL, DUP_ANSWERS, MIN_ANSWER_CHARS, QUESTIONS, SHORT_QN, TRANSFER_PASS,
    TRANSFER_WORDS, content_of, has_bullets, longest_common_run, lower, similarity,
)


def structure_of(answers: dict) -> tuple:
    """结构：四问都答 + 是否分点。返回 (0/0.5/1, 逐问命中, 没答的问)"""
    ok, blank = {}, []
    for qid, _title, _hint in QUESTIONS:
        a = answers.get(qid, "")
        good = len(content_of(a)) >= MIN_ANSWER_CHARS
        ok[qid] = good
        if not good:
            blank.append(qid)
    if len(blank) >= DUP_ANSWERS:
        return 0.0, ok, blank
    if blank:
        return 0.5, ok, blank
    bullets = all(has_bullets(answers.get(q, "")) for q in ok)
    return (1.0 if bullets else 0.5), ok, blank


def transfer_of(answers: dict, context_words: list) -> tuple:
    """迁移：四问里命中多少个**不同**的语境词（词表 + 你自己实验名里的词）。"""
    words = list(TRANSFER_WORDS) + [w for w in (context_words or []) if w]
    text = " ".join(answers.get(q, "") for q, _, _ in QUESTIONS)
    hit = [w for w in words if lower(w) in lower(text)]
    return len(hit), sorted(set(hit))


# ============================================================ 作弊闸
def detect_shortcuts(card: dict, answers: dict, struct_score: float, term_ratio: float) -> list:
    facts = []
    # 照抄闸的比对基准 = 卡片的两段散文（定义 + 通俗化解释）。
    # 公式与代码落点不进来：学生复述时引用公式符号是正常行为，不该被判成照抄。
    base = (card.get("def") or "") + "\n" + (card.get("plain") or "")
    runs = {q: longest_common_run(answers.get(q, ""), base) for q, _, _ in QUESTIONS}
    worst = max(runs.values()) if runs else 0
    total_run = sum(r for r in runs.values() if r >= 8)
    if worst >= COPY_RUN or total_run >= COPY_TOTAL:
        facts.append(("copied", f"与卡片原文有 {worst} 个连续字一模一样"
                                + (f"（四问加起来重合 {total_run} 字）" if total_run else "")))

    pairs = 0
    qs = [q for q, _, _ in QUESTIONS]
    for i in range(len(qs)):
        for j in range(i + 1, len(qs)):
            if similarity(answers.get(qs[i], ""), answers.get(qs[j], "")) >= 0.7:
                pairs += 1
    if pairs >= DUP_ANSWERS:
        facts.append(("all_same", f"四问里有 {pairs} 组答案高度重复 —— 复制粘贴同一段不算复述"))

    if struct_score <= 0.5 and term_ratio >= 0.7:
        facts.append(("keyword_stuffing",
                      f"术语命中率 {term_ratio:.0%} 很高，但结构分只有 {struct_score:.0%} —— "
                      "把术语抄成一串不是讲明白了"))
    return facts


def _critique(card, checks, shortcuts, blank, missed, cross, term_miss, term_ok,
              trans_words, acc, term, trans, per_q) -> tuple:
    """返回 (最关键的一处缺口, 具体反馈)。**不给空泛夸奖。**"""

    for kind, detail in shortcuts:
        if kind == "copied":
            return ("照抄了卡片原文", f"{detail}。复述要用你自己的话 —— 卡片原文在下面「对照标准表述」里，"
                                      "但不用背它。请重讲一遍，只说你自己理解到的部分。")
        if kind == "all_same":
            return ("四问答的是同一段", f"{detail}。这四问要的是四件不同的事："
                                        "解决什么问题 / 怎样工作 / 什么时候失败 / 怎样迁移。请分开写。")
        if kind == "keyword_stuffing":
            return ("术语堆砌，没有讲清楚", f"{detail}。术语用对了，但话没讲明白。"
                                            "请挑一个问题（比如「怎样工作」），用完整句子讲一遍。")

    if blank:
        names = "、".join(SHORT_QN[q] for q in blank)
        return (f"{names}没答", f"四问里少了「{names}」。这四问缺一问就构不成复述 —— "
                                "哪怕只写一两句，也要把这一问写出来。")
    if len(trans_words) < TRANSFER_PASS:
        return ("没有把它挂到你自己的任务上",
                f"迁移只命中 {len(trans_words)} 个你的语境词（需要 {TRANSFER_PASS} 个）。"
                "迁移的意思是说出「这个课设里，我在哪一步会用到它、用它看哪个数据」。"
                "写「我的实验」「这次标定」「上传的记录」这类你自己的东西即可。")

    # 准确性：先找被写错问次的要素，再找完全没提到的
    if cross:
        q, name = cross[0]
        return (f"「{SHORT_QN[q]}」里写的是别人该回答的内容",
                f"要素「{name}」出现在别的问里，不在「{SHORT_QN[q]}」里。"
                "四问各有所指，写串了说明这一问还没想清楚。")
    if missed:
        head = "、".join(missed[:3])
        return (f"没能说出「{missed[0]}」",
                f"漏掉的关键要素：{head}。空白的地方就是理解没到位的地方 —— "
                "把这几条补进去再重讲一次，不用整段重写。")
    if not term_ok:
        head = "、".join(term_miss[:4])
        return ("术语用得不准确", f"这些术语或符号没出现 / 用错了：{head}。"
                                  "名词解释要能被别人检索到，术语和符号必须指名。")

    # 兜底（四项都过时不会走到这里）
    return ("未达到掌握门槛",
            "四项里有没过的项，按上面「这次评了什么」里没过的那些补一遍再交。")


def _next_question(card, weak, trans_words, missed) -> str:
    """「下一次复习问题」：一句，盯着这次最弱的地方。"""
    term = card.get("term") or "这个术语"
    if "迁移" in weak:
        return f"你在课设的哪一步会用到「{term}」？用了之后你会看到哪个数字或哪张图变了？"
    if "术语" in weak:
        return f"不看卡片，把「{term}」的英文名和公式里出现的符号默写一遍。"
    if "结构" in weak:
        return f"用四句话分别回答：{term} 解决什么问题、怎样工作、什么时候失败、怎么迁移。每句一行。"
    if "准确性" in weak and missed:
        return f"「{missed[0]}」到底是什么？用一句话讲清楚，并说明它不成立时会怎样。"
    if trans_words:
        return f"把「{term}」的边界条件套到你自己那条实验记录上，会先在哪一步出问题？"
    return f"隔一天不看卡片，再把这个术语讲一遍 —— 这次用一句话把「什么时候会失败」说死。"
