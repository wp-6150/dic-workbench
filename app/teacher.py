#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""讲义 → 名词解释（定义 + 通俗化解释）· 本地规则引擎

**这是规则的组装，不是模型的创作。** 三句话讲清它的边界：

  1. **离线**：零依赖、零网络调用。工作台的红线是"断网可用"，所以这里不接任何
     在线大模型 —— 不假装有一个。
  2. **不编内容**：讲义里抽不到的段落一律**留空**，并记进 `needs`，
     在界面上显示成"讲义里没写，待老师补充"。宁可缺一段，也不给一句看着像真的话。
     唯一由程序生成的是**自测题**（问句不是断言），且标记 `quiz_auto=True`。
  3. **可追溯**：每条抽到的内容都带 `evidence`（原文片段），
     老师审阅时能一眼看到"这句话是从讲义哪一句搬过来的"。

**卡片模型（2026-10 改定，见 GLOSSARY.md「名词解释」）**：

    def     ① 定义        讲义原句，长了就截 —— **这一条引擎能抽**
    plain   ② 通俗化解释  讲给没学过的人听的说法 —— **这一条引擎抽不出，留空**
    formula / code        折叠区里的细节，不是独立层次
    quiz    ⑤ 自测        引擎生成的问句

  · **`analogy`（类比）已废除**：它和「通俗化解释」语义重复，是上一版费曼五段卡
    让人觉得"牵强"的原因。本模块不再产出该字段。
  · 「通俗化解释」由人写（`content/` 手写层）。引擎只负责把讲义里的定义句搬过来、
    把缺的那一段如实标进 `needs` —— 这正是一次抽取之后必须有人工复核的原因。

产出的是**草稿**（term_draft，status=draft）：必须经老师审阅、编辑、点「发布」，
才会写进 `data/terms.json` 出现在学生的名词解释页上。

对应《agent小组-体验反馈迭代.md》§5 的三条红线：
不许发外部请求 / 不许编内容 / 不许静默改资料（发布走备份 + 台账）。
"""
from __future__ import annotations

import re

# 兼容搬运：这些名字住在 teacher_terms.py，老的 import 之后照旧可用。
from teacher_terms import (  # noqa: F401 对外名字必须留在本模块
    ACRONYM_RE, API_RE, BAD_CHARS, BAD_HEADS, BAD_TAILS, CLAUSE_META, CLAUSE_ORDINAL_RE,
    CLAUSE_PARTS, DEF_PATTERNS, EN_PAREN_RE, EN_TERM_RE, EQ_LINE_RE, FILE_RE, FREE_BAD_CHARS,
    FREE_BAD_HEADS, FREE_BAD_PARTS, FREE_MAX_TERM, HEAD_NUM_RE, HEAD_RE, INLINE_CODE_RE,
    MARK_RE, MAX_CARDS, MAX_HEADING_CARDS, MAX_TERM, MAX_TEXT, MIN_TERM, QUIZ_TEMPLATE,
    STOPWORDS, TEX_CMD_RE, TEX_INLINE_RE, _clean_term, _is_term, _looks_like_clause,
)


def _split_sections(text: str) -> list[dict]:
    """按 markdown 标题切段；没有标题就整篇当一段。

    同级连排的小标题会**并进上一条的正文**，免得切得太碎（一张卡只挂得住一小段）。
    并掉的那个标题不丢 —— 它记在 `heads` 里，`generate()` 会把它当**候选**（score 1）。
    不记会怎样：真实讲义里 `### 3.1 标定原理：…` / `### 3.2 …` 连着排，
    只有第一个留下当段落标题，后面全被并走；于是「标定原理」「标定评估」
    这些**讲义明确写了定义的词**连候选池都进不去 —— 召回闸实测漏抽的就是它们。
    """
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    marks = list(HEAD_RE.finditer(text))
    if not marks:
        return [{'title': '', 'raw': '', 'body': text, 'heads': []}]
    out = []
    if marks[0].start() > 0:
        head = text[:marks[0].start()].strip()
        if head:
            out.append({'title': '', 'raw': '', 'body': head, 'heads': []})
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        title = _clean_term(m.group('title'))
        # 原始标题（含冒号）也要留一份：`_clean_term` 会把「标定评估：重投影误差」
        # 截成「标定评估」，截掉的冒号后面还写着定义，正文里得能再匹配到一次。
        raw_title = m.group('title').strip()
        body = text[m.end():end].strip()
        if len(m.group('h')) >= 3 and out and m.group('h') == (marks[i - 1].group('h') if i else '#'):
            # 同级别连排的小标题：并到上一条，避免切得太碎
            out[-1]['body'] = (out[-1]['body'] + '\n\n' + raw_title + '\n' + body).strip()
            out[-1]['heads'].append(raw_title)
            continue
        out.append({'title': title, 'raw': raw_title, 'body': body, 'heads': []})
    return out


def _sents(body: str) -> list[str]:
    parts = re.split(r'(?<=[。；!?！？])|\n', body or '')
    return [s.strip() for s in parts if s and s.strip()]


def _find_en(body: str, term: str) -> str:
    """术语后面紧跟的括号英文名。"""
    for m in re.finditer(re.escape(term), body):
        tail = body[m.end():m.end() + 60]
        em = EN_PAREN_RE.match(tail.strip()[:50])
        if em:
            return em.group('en').strip()
    return ''


def _pick_formula(body: str) -> tuple[str, str]:
    m = TEX_INLINE_RE.search(body or '')
    if m:
        return m.group('tex').strip(), m.group(0)
    for line in (body or '').split('\n'):
        s = line.strip()
        if s and len(s) <= 140 and TEX_CMD_RE.search(s):
            return s, s
    m = EQ_LINE_RE.search(body or '')
    if m:
        return m.group(0).strip(), m.group(0).strip()
    return '', ''


def _pick_code(body: str) -> tuple[str, str]:
    codes = [c.strip() for c in INLINE_CODE_RE.findall(body or '') if c.strip()]
    funcs = [c for c in codes if re.search(r'[.(]', c)]
    if funcs:
        return '、'.join(dict.fromkeys(funcs))[:200], funcs[0]
    m = API_RE.search(body or '')
    if m:
        return m.group(0), m.group(0)
    m = FILE_RE.search(body or '')
    if m:
        return m.group(0), m.group(0)
    if codes:
        return '、'.join(dict.fromkeys(codes))[:200], codes[0]
    return '', ''


def _pick_quiz(body: str) -> tuple[str, bool]:
    for s in _sents(body or ''):
        if s.endswith('？') or s.endswith('?'):
            return s[:MAX_TEXT], False
    return '', True


def _pick_def(term: str, body: str, defs: dict) -> tuple[str, str]:
    """定义：**优先用讲义里正规定义过的那句话**（`X：Y` / `X 是指 Y`），
    其次退化为"该术语出现在其中的那一句"。

    退化那一档只保证"讲义里真的提到过它"，不保证那句话是在下定义 ——
    所以两条证据（`defs` 命中 / 只是同句）在 `evidence` 里都记下原文，
    老师审阅时能分辨。

    注意：**不产出「通俗化解释」**。那是要求把话说得让没学过的人听懂，
    规则引擎做不了这件事；硬用模板拼一句出来，就是文件头第 2 条禁止的"编内容"。
    引擎把它留空并记进 `needs`，由人在 `content/` 手写层补齐。
    """
    if term in defs:
        return defs[term][:MAX_TEXT], defs[term][:160]
    for s in _sents(body or ''):
        if term in s:
            return s[:MAX_TEXT], s[:160]
    return '', ''


def generate(text: str, part: str = 'A', handout_id: str = '', grp: str = '讲义提取') -> list[dict]:
    """讲义正文 → 费曼五段卡草稿列表。抽不到的段落留空，不改写、不补写。"""
    sections = _split_sections(text)
    cands: dict[str, dict] = {}

    def add(term: str, score: int, body: str, defs: dict, sec_title: str,
            guessed: bool = False):
        t = _clean_term(term)
        if not _is_term(t, guessed=guessed):
            return
        cur = cands.get(t)
        if cur is None or score > cur['score']:
            cands[t] = {'term': t, 'score': score, 'body': body,
                        'defs': defs, 'sec': sec_title}

    for sec in sections:
        title, body = sec['title'], sec['body']
        # body 用**原始标题**开头：`_clean_term` 会把「标定原理：DLT求解投影矩阵P」
        # 截成「标定原理」，截掉的冒号后面正是定义句。用截过的标题拼 body，
        # 这条定义句就永远扫不到 —— 召回闸实测漏抽的「标定原理」就是这么丢的。
        # 候选池里**留着原始标题**（_split_sections 的 raw）：别改回 title。
        raw = sec.get('raw') or title
        full = ((raw + "\n" + body) if raw else body)
        defs: dict[str, str] = {}

        # 1) 定义句（先收集，供所有候选共用）
        #    扫的是 `full`（原始标题 + 正文），不是 `body`：`_split_sections` 把标题
        #    从正文里摘走了，而标题里恰恰带定义句（「3.1 标定原理：DLT求解投影矩阵P」
        #    「2.7.1 外参：旋转矩阵 R 和平移向量 t」）。只扫 body 的话这两条定义
        #    永远扫不到 —— 召回闸实测漏抽的「标定原理 / 外参」就是这么丢的。
        for pat in DEF_PATTERNS:
            for m in pat.finditer(full):
                t = _clean_term(m.group('t'))
                if _is_term(t) and t not in defs:
                    defs[t] = m.group('d').strip()

        # 2) 标题型：**降级为候选**（2026-10 改定）。
        #    上一版把它当"最可信的真值"（score 4），依据是 scripts/check_teacher_recall.py
        #    里那条"「## 术语名」形式的节标题就是术语"。实测真实讲义后这条站不住：
        #    讲义**根本没有"名词解释"小节**（`名词解释`/`术语` 在正文里出现 0 次），
        #    48 个标题里绝大多数是章/节名（「单目相机成像模型」「对极几何」），
        #    于是 25 张卡里 14 张是标题原样复读、11 张的 def 只是把术语名抄回去。
        #    标题仍是**值得让人看一眼的候选**，但不再是"已经是术语"的证据，故 score 1。
        if title:
            add(title, 1, full, defs, title)
        # 被并进上一条的同级标题：**不丢**，一并当候选（理由见 _split_sections）。
        for h in sec.get('heads') or []:
            if h:
                add(h, 1, full, defs, h)
        # 3) 标记型：**加粗** / 「引号」 / 【方头】—— 作者亲手标出来的，次强证据
        for m in MARK_RE.finditer(body):
            add(m.group('t') or m.group('q') or m.group('b'), 3, full, defs, title)
        # 4) 定义句型（`X：Y` / `X 是指 Y`）—— **现在的最强证据**，讲义真的在定义它
        for t, d in defs.items():
            add(t, 4, full, defs, title, guessed=True)
        # 5) 后面紧跟英文名的中文短语（"针孔模型（Pinhole Model）"）
        #    括注里允许出现中日韩字：讲义写的是「光轴（Z 轴）」「深度（z）」
        #    「传感器尺寸（Sensor Size）」，只配 `[A-Za-z]` 开头、正文纯拉丁的话，
        #    这三类全抓不到（召回闸实测「光轴 / 深度」漏抽就是这个）。
        for m in EN_TERM_RE.finditer(body):
            add(m.group(1), 3, full, defs, title, guessed=True)
        # 6) 反过来：**英文缩写写在括号里**（"Direct Linear Transform（DLT）"）。
        #    第 5 条只管「中文（英文）」，方向反过来的一个都抓不到 —— 「DLT」这么丢的。
        #    只收全大写缩写（DLT / FOV / LM / SVD），不收普通单词。
        for m in ACRONYM_RE.finditer(body):
            add(m.group('ac'), 3, full, defs, title, guessed=True)

    cards = []
    for item in sorted(cands.values(), key=lambda x: (-x['score'], -len(x['term']), x['term'])):
        term, body = item['term'], item['body']
        # 分组名带「讲义」前缀：学生一眼看出这张卡是老师讲义来的，
        # 也避免出现「子集 / 子集」（术语名与小节名一样，看着像 bug）
        sec = (item['sec'] or '').strip()
        grpname = (f"讲义 · {sec[:16]}" if sec else grp)
        d, ev_def = _pick_def(term, body, item['defs'])
        formula, ev_fx = _pick_formula(body)
        code, ev_code = _pick_code(body)
        quiz, quiz_auto = _pick_quiz(body)
        if quiz_auto:
            quiz = QUIZ_TEMPLATE.format(term=term)

        # 「通俗化解释」引擎**永远留空** —— 见 _pick_def 的说明。它必然出现在 needs 里，
        # 这正是"抽完必须有人工复核"的可视化：一条不缺的草稿反而可疑。
        plain = ''
        needs = [k for k, v in (('def', d), ('plain', plain),
                                ('formula', formula), ('code', code)) if not v]
        coverage = sum(1 for v in (d, plain, formula, code, quiz) if v)
        conf = 'high' if coverage >= 4 and not needs else ('mid' if coverage >= 3 else 'low')

        cards.append({
            'part': part,
            'handout_id': handout_id,
            'grp': grpname,
            'term': term,
            'en': _find_en(body, term),
            'prereq': [],
            # 不再产出 analogy。注意 term_draft 表仍有该列（老库升级靠 ADDED_COLUMNS），
            # 写入时留空即可；这一字段的废除见 GLOSSARY.md「名词解释」。
            'def': d, 'plain': plain, 'formula': formula,
            'code': code, 'quiz': quiz,
            'evidence': {'def': ev_def, 'formula': ev_fx,
                         'code': ev_code, 'section': item['sec'],
                         'from_heading': item['score'] == 1},
            'coverage': coverage,
            'needs': needs,
            'confidence': conf,
            'quiz_auto': quiz_auto,
            'origin': 'auto',
        })
    # 两份预算各算各的：标题型不占真术语的名额（理由见文件头 MAX_CARDS 的注释）。
    # 先全收再裁 —— 中途 break 会因为标题型排前面而提前掐断真术语的收集。
    real = [c for c in cards if not c['evidence'].get('from_heading')]
    head = [c for c in cards if c['evidence'].get('from_heading')]
    return real[:MAX_CARDS] + head[:MAX_HEADING_CARDS]


def analyze(text: str) -> dict:
    """保存讲义前的预览：这份讲义看上去能抽出什么。"""
    text = text or ''
    sections = _split_sections(text)
    cards = generate(text)
    return {
        'chars': len(text),
        'sections': len(sections),
        'section_titles': [s['title'] for s in sections if s['title']][:20],
        'candidates': [{'term': c['term'], 'confidence': c['confidence'],
                        'coverage': c['coverage']} for c in cards[:MAX_CARDS]],
        'count': len(cards),
        'high': sum(1 for c in cards if c['confidence'] == 'high'),
        'mid': sum(1 for c in cards if c['confidence'] == 'mid'),
        'low': sum(1 for c in cards if c['confidence'] == 'low'),
    }


if __name__ == '__main__':
    import json
    import sys
    demo = sys.stdin.read() if not sys.stdin.isatty() else ''
    if demo:
        print(json.dumps(analyze(demo), ensure_ascii=False, indent=2))
