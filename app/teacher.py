#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""讲义 → 名词解释（费曼五段卡）· 本地规则引擎

**这是规则的组装，不是模型的创作。** 三句话讲清它的边界：

  1. **离线**：零依赖、零网络调用。工作台的红线是"断网可用"，所以这里不接任何
     在线大模型 —— 不假装有一个。
  2. **不编内容**：讲义里抽不到的段落一律**留空**，并记进 `needs`，
     在界面上显示成"讲义里没写，待老师补充"。宁可缺一段，也不给一句看着像真的话。
     唯一由程序生成的是**自测题**（问句不是断言），且标记 `quiz_auto=True`。
  3. **可追溯**：每条抽到的内容都带 `evidence`（原文片段），
     老师审阅时能一眼看到"这句话是从讲义哪一句搬过来的"。

产出的是**草稿**（term_draft，status=draft）：必须经老师审阅、编辑、点「发布」，
才会写进 `data/terms.json` 出现在学生的名词解释页上。

对应《agent小组-体验反馈迭代.md》§5 的三条红线：
不许发外部请求 / 不许编内容 / 不许静默改资料（发布走备份 + 台账）。
"""
from __future__ import annotations

import re

MAX_CARDS = 60          # 单份讲义的候选上限，防止长讲义产出几百条噪声
MIN_TERM, MAX_TERM = 2, 24
MAX_TEXT = 220          # 单段内容截断长度

# --------------------------------------------------------------------------
# 过滤：哪些"看起来像术语"的东西其实不是
# --------------------------------------------------------------------------
STOPWORDS = {
    '这项', '这个', '那个', '这些', '那些', '这里', '那里', '以下', '下面', '上面', '上述',
    '如下', '例如', '比如', '注意', '说明', '小结', '练习', '作业', '参考', '目标', '要求',
    '内容', '问题', '答案', '定义', '原理', '方法', '步骤', '本节', '本章', '目的', '结果',
    '结论', '原因', '条件', '情况', '过程', '部分', '时候', '地方', '东西', '事情', '方面',
    '什么', '为什么', '怎么', '如何', '其中', '然后', '同时', '另外', '此外', '因此',
    '一句话', '一句话说', '总之', '换句话说', '也就是说', '值得', '需要', '可以', '应该',
}
# 术语里不该出现的字（出现即判定不是术语）
BAD_CHARS = '的了吗呢吧啊。，、；：？！“”‘’（）()《》【】「」 \t\r\n=+/\\<>|*#`~^$%@&'
# 术语不该以这些字开头（代词、连词、虚词）。
# 「对」原先也在这张表里，迭代17 实测它误杀了真术语「对极几何」——
# 「对」不像这/那/它/我 那样是封闭代词类，它还能构成「对极几何 / 对极约束 / 对称性」，
# 故从表中移出；它开头的句子碎片（"对于图像…"）仍会被 FREE_BAD_CHARS 的「于」挡住。
BAD_HEADS = ('这', '那', '它', '我', '你', '他', '她', '们', '此', '其', '本',
             '如', '若', '则', '但', '而', '并', '且', '因', '所', '把', '被')
# 术语不该以这些字结尾（动词、助词）
BAD_TAILS = ('的', '了', '是', '在', '和', '与', '或', '把', '被', '让', '使', '为',
             '能', '会', '要', '可', '需', '有', '无', '不', '很', '更', '最')

# --------------------------------------------------------------------------
# 句子里"猜"出来的候选（定义句 / 英文括注）额外要过的一道门
# --------------------------------------------------------------------------
# 为什么要分两档：**标题是作者亲手写的小节名，本身就是"这是术语"的最强证据**；
# 而定义句、英文括注是从**句子片段**里猜的 —— 同一个词在标题里合法，落在句子中部
# 往往只是半句话。迭代17 实测：真实讲义 54 条候选里 44 条噪声，**全部**出自这两条猜词规则，
# 而 10 条标题型候选零噪声（证据：out/迭代19-抽取降噪/evidence/噪声来源-降噪前.txt）。
# 所以标题型照旧宽进，猜出来的这档要"像名词短语"才放行。
FREE_MAX_TERM = 14                       # 猜出来的候选再短一档：真术语很少超过 14 字
# 不该作为名词短语开头的定义动词 / 量词
FREE_BAD_HEADS = ('定义', '称为', '叫做', '又称', '表示', '意味', '包括',
                  '一种', '一个', '一类', '一些', '每个', '各种')
# 名词短语里不该出现的"句子用字"：连词 / 助词 / 能愿动词 / 趋向动词 / 介词
# （标题型不受此限 —— 「四大坐标系定义及其关系」里就有「其」）
FREE_BAD_CHARS = set('就也都很太更再又还只才其将把被使让为于而且并则但因所从到之来过'
                     '做得起着于呢吗吧啊呀可用须应必带取得以是由及或和')
# 名词短语里不该出现的"泛化词"（整段包含即判为半句话，不是术语）
# 这些词本身是常用名词，但出现在术语名里就说明抓到的是句子成分：
# 「极线本质」「核心思路」「隐含假设相机」「重建阶段评估」实测都是这么漏进来的。
FREE_BAD_PARTS = ('上述', '上式', '下图', '下面', '上面', '以下', '分别', '通常', '单位',
                  '本质', '思路', '假设', '阶段', '情况', '过程', '方面', '时候',
                  '作为', '进行', '表示', '具有', '存在', '使用', '采用', '通过')

# 定义句型：抽"X 是/指/称为 Y"
DEF_PATTERNS = [
    re.compile(r'(?P<t>[\u4e00-\u9fffA-Za-z0-9\-]{2,24}?)\s*(?:指的是|是指|定义为|是|指)\s*(?P<d>[^。；\n]{4,220})'),
    re.compile(r'(?P<t>[\u4e00-\u9fffA-Za-z0-9\-]{2,24}?)\s*(?:称为|叫做|又称|也称作|即为)\s*(?P<d>[^。；\n]{2,220})'),
    re.compile(r'(?P<t>[\u4e00-\u9fffA-Za-z0-9\-]{2,24}?)\s*(?:表示|意味着|描述的是)\s*(?P<d>[^。；\n]{4,220})'),
]
# 标题：## 1.2 针孔模型（Pinhole Model）
HEAD_RE = re.compile(r'^(?P<h>#{1,6})[ \t]*(?P<title>.+?)[ \t]*$', re.M)
# 标题里的编号前缀：只吃"3.3 "「一、」「(2) 」这类，且编号后必须有分隔符 ——
# 否则 "3D-DIC 原理" 会被啃掉开头的 3。
# 注意分支顺序：多级编号（3.1 ）必须排在单级（3、）前面，
# 否则 "3.1 子集" 会先被 "3." 吃掉一半，留下 "1 子集"。
HEAD_NUM_RE = re.compile(
    r'^(?:\d+(?:\.\d+)+\s+'
    r'|(?:第[一二三四五六七八九十百\d]+[章节部分])[、.：:]?\s*'
    r'|(?:[一二三四五六七八九十]+|\d+)[、.)）]\s*)')
# 括注英文名
EN_PAREN_RE = re.compile(r'[（(]\s*(?P<en>[A-Za-z][A-Za-z0-9 \-\'/&+.]{1,44}?)\s*[)）]')
# 标记型术语
MARK_RE = re.compile(r'\*\*(?P<t>[^*\n]{2,24})\*\*|「(?P<q>[^」\n]{2,24})」|【(?P<b>[^】\n]{2,24})】')

# 类比线索
ANALOGY_RE = re.compile(
    r'[^。；\n]*(?:就像|好比|相当于|可以理解为|可以看成|类比|如同|仿佛|类似|打个比方|如同于)[^。；\n]*')
# 公式线索
TEX_INLINE_RE = re.compile(r'\$\$?(?P<tex>.+?)\$\$?', re.S)
TEX_CMD_RE = re.compile(r'\\[a-zA-Z]+')
EQ_LINE_RE = re.compile(r'^[^\n]{0,120}?=[^\n]{1,120}$', re.M)
# 代码线索
INLINE_CODE_RE = re.compile(r'`(?P<c>[^`\n]{1,80})`')
API_RE = re.compile(r'\b(?:cv2|np|numpy|scipy|cameraParams|calibrateCamera|stereoCalibrate|'
                    r'triangulatePoints|projectPoints|solvePnP|map_coordinates|pyplot)'
                    r'(?:\.\w+)+')
FILE_RE = re.compile(r'\b[\w\-]+\.(?:py|m|json|npy|npz|csv|mat|png|tif|exe)\b')

# 自测题模板（这是唯一由程序生成的文本 —— 它是个**问句**，不是断言）
QUIZ_TEMPLATE = '合上讲义，用自己的话把「{term}」讲给没学过的人听 —— 讲不顺的地方就是没懂的地方。'


def _clean_term(t: str) -> str:
    """术语规整。

    · 去编号前缀（"3.1 子集" → "子集"）
    · "中文（English）" 形式的英文括注**整体摘掉**，只留中文 ——
      英文名由 `_find_en()` 单独填进 en 字段，术语名干净才好做重名比对。
      注意：只摘**成对的英文括注**，不要见括号就剥（"子集（Subset）" 曾被啃成
      "子集（Subset"，再被 BAD_CHARS 直接判死）。
    · 冒号按"标题 / 副标题"的分隔处理：取冒号前的部分
      （「外参：旋转矩阵 R 和平移向量 t」→「外参」，「标定原理：DLT…」→「标定原理」）。
      迭代17 有两个真标题栽在冒号上 —— 术语名带冒号不合惯例，也会被 BAD_CHARS 判死。
    · 中日韩与拉丁之间的单个空格是排版习惯（「内参矩阵 K」），不是术语的一部分。
    """
    t = (t or '').strip()
    t = HEAD_NUM_RE.sub('', t)
    t = re.sub(r'[（(]\s*[A-Za-z][A-Za-z0-9 \-\'/&+.]*?\s*[)）]$', '', t).strip()
    if '：' in t or ':' in t:
        head = re.split(r'[：:]', t, maxsplit=1)[0].strip()
        if len(head) >= MIN_TERM:
            t = head
    t = re.sub(r'(?<=[\u4e00-\u9fff])[ \t]+(?=[A-Za-z0-9])', '', t)
    t = re.sub(r'(?<=[A-Za-z0-9])[ \t]+(?=[\u4e00-\u9fff])', '', t)
    return t.strip()


def _is_term(t: str, guessed: bool = False) -> bool:
    """`guessed=True` = 从句子里**猜**出来的候选（定义句 / 英文括注）。

    猜出来的要多过一道"像名词短语"的门（FREE_*）—— 判据与理由见文件头那组常量的注释。
    作者亲手写的候选（节标题 / `**加粗**` / 「引号」）不进这道门：作者已经替我们声明过
    "这是个术语"，再拿字符规则去二次审判，只会误杀（"对极几何" 就是这么被杀的）。
    """
    if not t or not (MIN_TERM <= len(t) <= MAX_TERM):
        return False
    if t in STOPWORDS:
        return False
    if any(c in BAD_CHARS for c in t):
        return False
    if t.startswith(BAD_HEADS) or t.endswith(BAD_TAILS):
        return False
    if guessed:
        if len(t) > FREE_MAX_TERM:
            return False
        if t.startswith(FREE_BAD_HEADS):
            return False
        if any(c in FREE_BAD_CHARS for c in t):
            return False
        if any(p in t for p in FREE_BAD_PARTS):
            return False
    if re.fullmatch(r'[\d.\-]+', t):
        return False
    if not re.search(r'[\u4e00-\u9fff]', t):
        # 纯英文：只收全大写缩写（IC-GN / ZNCC / SIFT / DIC），不收普通英文单词
        if not re.fullmatch(r'[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*', t):
            return False
    return True


def _split_sections(text: str) -> list[dict]:
    """按 markdown 标题切段；没有标题就整篇当一段。"""
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    marks = list(HEAD_RE.finditer(text))
    if not marks:
        return [{'title': '', 'body': text}]
    out = []
    if marks[0].start() > 0:
        head = text[:marks[0].start()].strip()
        if head:
            out.append({'title': '', 'body': head})
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        title = _clean_term(m.group('title'))
        body = text[m.end():end].strip()
        if len(m.group('h')) >= 3 and out and m.group('h') == (marks[i - 1].group('h') if i else '#'):
            # 同级别连排的小标题：并到上一条，避免切得太碎
            out[-1]['body'] = (out[-1]['body'] + '\n\n' + title + '\n' + body).strip()
            continue
        out.append({'title': title, 'body': body})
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


def _pick_analogy(body: str) -> tuple[str, str]:
    m = ANALOGY_RE.search(body or '')
    if m:
        s = m.group(0).strip()
        return (s[:MAX_TEXT], s[:160])
    return '', ''


def _pick_quiz(body: str) -> tuple[str, bool]:
    for s in _sents(body or ''):
        if s.endswith('？') or s.endswith('?'):
            return s[:MAX_TEXT], False
    return '', True


def _pick_plain(term: str, body: str, defs: dict) -> tuple[str, str]:
    """白话：优先用讲义里正规定义过的那句话，其次用该术语所在的那一句。"""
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
        full = (title + '\n' + body) if title else body
        defs: dict[str, str] = {}

        # 1) 定义句（先收集，供所有候选共用）
        for pat in DEF_PATTERNS:
            for m in pat.finditer(body):
                t = _clean_term(m.group('t'))
                if _is_term(t) and t not in defs:
                    defs[t] = m.group('d').strip()

        # 2) 标题型（最可信）
        if title:
            add(title, 4, full, defs, title)
        # 3) 标记型：**加粗** / 「引号」 / 【方头】
        for m in MARK_RE.finditer(body):
            add(m.group('t') or m.group('q') or m.group('b'), 3, full, defs, title)
        # 4) 定义句型
        for t, d in defs.items():
            add(t, 2, full, defs, title, guessed=True)
        # 5) 后面紧跟英文名的中文短语（"针孔模型（Pinhole Model）"）
        for m in re.finditer(r'([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9\-]{1,20})\s*[（(]'
                             r'[A-Za-z][A-Za-z0-9 \-\'/&+.]{1,44}?[)）]', body):
            add(m.group(1), 3, full, defs, title, guessed=True)

    cards = []
    for item in sorted(cands.values(), key=lambda x: (-x['score'], -len(x['term']), x['term'])):
        term, body = item['term'], item['body']
        # 分组名带「讲义」前缀：学生一眼看出这张卡是老师讲义来的，
        # 也避免出现「子集 / 子集」（术语名与小节名一样，看着像 bug）
        sec = (item['sec'] or '').strip()
        grpname = (f"讲义 · {sec[:16]}" if sec else grp)
        plain, ev_plain = _pick_plain(term, body, item['defs'])
        analogy, ev_an = _pick_analogy(body)
        formula, ev_fx = _pick_formula(body)
        code, ev_code = _pick_code(body)
        quiz, quiz_auto = _pick_quiz(body)
        if quiz_auto:
            quiz = QUIZ_TEMPLATE.format(term=term)

        needs = [k for k, v in (('plain', plain), ('analogy', analogy),
                                ('formula', formula), ('code', code)) if not v]
        coverage = sum(1 for v in (plain, analogy, formula, code, quiz) if v)
        conf = 'high' if coverage >= 4 and not needs else ('mid' if coverage >= 3 else 'low')

        cards.append({
            'part': part,
            'handout_id': handout_id,
            'grp': grpname,
            'term': term,
            'en': _find_en(body, term),
            'prereq': [],
            'plain': plain, 'analogy': analogy, 'formula': formula,
            'code': code, 'quiz': quiz,
            'evidence': {'plain': ev_plain, 'analogy': ev_an, 'formula': ev_fx,
                         'code': ev_code, 'section': item['sec']},
            'coverage': coverage,
            'needs': needs,
            'confidence': conf,
            'quiz_auto': quiz_auto,
            'origin': 'auto',
        })
        if len(cards) >= MAX_CARDS:
            break
    return cards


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
