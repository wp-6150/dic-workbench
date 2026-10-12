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

# 预算分两份（2026-10 改定）：**真术语**与**标题型候选**不能共用一个上限。
#
# 上一版只有一个 MAX_CARDS = 60，而排序键是 (-score, -len, term)，于是 60 个名额里
# 混进大量「备注 / 第三步 / 数学上 / 校正后 / 理论基础」这类排版小标题（实测占掉近
# 1/3），真术语（迭代优化 / 块匹配 / 测试点 / 景深 / 视野）被挤到 rank 61–80 丢掉。
# 召回闸实测：只调这一个数就能把召回从 71% 推到 93%，但调大的同时那批标题噪声
# 也会一起灌进来（cap=120 时 heading=31 条）—— 所以**分开管**，而不是简单调大。
#
# 真术语池（定义句 / 英文括注 / 加粗引号）是产出物本身，给足额度；
# 标题型候选（score 1）只是"值得让人看一眼"，占少数名额就够。
MAX_CARDS = 120         # 真术语候选上限
MAX_HEADING_CARDS = 20  # 标题型候选上限（单独一份预算，不与真术语争名额）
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
#
# 「应」「用」**故意不在这张表里**（2026-10 实测）：它们是常见构词字，进黑名单后
# 会把真术语一起杀掉 —— 含「应」的有「自适应窗口策略 / 变形与应变计算 / 立体标定
# 对应 / 平面单应性 / 主应变 / 位移与应变 / TCPE 变形与应变」，含「用」的有
# 「去畸变调用链 / 内参矩阵K」。真正的句子（「分为」「使用」「采用」「通过」）由下面的
# FREE_BAD_PARTS 短语表和 CLAUSE_PARTS 兜住，不需要靠单字。
FREE_BAD_CHARS = set('就也都很太更再又还只才其将把被使让为于而且并则但因所从到之来过'
                     '做得起着于呢吗吧啊呀可须必带取得以是由及或和')
# 名词短语里不该出现的"泛化词"（整段包含即判为半句话，不是术语）
# 这些词本身是常用名词，但出现在术语名里就说明抓到的是句子成分：
# 「极线本质」「核心思路」「隐含假设相机」「重建阶段评估」实测都是这么漏进来的。
FREE_BAD_PARTS = ('上述', '上式', '下图', '下面', '上面', '以下', '分别', '通常', '单位',
                  '本质', '思路', '假设', '阶段', '情况', '过程', '方面', '时候',
                  '作为', '进行', '表示', '具有', '存在', '使用', '采用', '通过')

# --------------------------------------------------------------------------
# 句子/排版小标题：定义句式的**真值噪声**（2026-10 新增）
# --------------------------------------------------------------------------
# 冒号式是主力抽取规则（讲义里 `X：Y` 有 112 处），但它同时会把半句话抓进来：
#   「造成：- SIFT/SURF 等局部特征描述子失效」   ← 动词 + 冒号
#   「然后计算：$$\text{误差}=…$$」              ← 连词 + 冒号
#   「备注：」「第三步：」「数学上：」「校正后：」 ← 排版小标题
# 实测真实讲义：cap 放宽后召回能从 71% 冲到 96%，但灌进来的噪声让卡片没法用
# （60 个名额里 17 个是这类）。剔掉它们，同额度下的命中率反而更高。
#
# 判据**只用词表、不用单字黑名单**：单字版（「分 / 应 / 为 / 是 / 上 / 下」）会误杀
# 真术语「芯片分辨率 / 主应变 / 平面单应性 / 位移与应变」—— 用 71 张手写卡回归实测
# 误杀 7 条；改成纯词表后误杀 0 条。
CLAUSE_META = {'备注', '注意', '数学上', '数据来源', '输入', '输出', '前提', '算法',
               '理论基础', '收敛', '校正后', '实际镜头', '上式', '下式',
               '怎么获取', '如何获取'}
CLAUSE_ORDINAL_RE = re.compile(r'^第[一二三四五六七八九十百\d]+[步个种章节部分条点]$')
CLAUSE_PARTS = ('主要', '分为', '有以下', '如下', '包括', '例如', '可得', '改写', '代入',
                '使得', '使用', '提取', '上述', '具体', '是指', '指的是', '由上述',
                '可以通过', '需要', '对应', '表示', '意味着', '称作', '称为', '叫做',
                '等价于', '满足', '可知', '如下所示', '这几', '如何获取', '怎么获取',
                '最小化', '求解', '获得', '更新', '迭代更新', '计算', '涉及', '造成',
                '然后', '因此', '如果', '由于', '为了', '以便', '从而', '进而')


def _looks_like_clause(t: str) -> bool:
    """看着像"半句话 / 步骤指针 / 排版小标题"而不是名词短语。

    只用于**猜出来的**候选（guessed=True）；作者亲手写的标题/加粗不进这道门。
    """
    if t in CLAUSE_META or CLAUSE_ORDINAL_RE.match(t):
        return True
    if t.startswith('的') or t.endswith('的'):
        return True
    return any(p in t for p in CLAUSE_PARTS)


# 定义句型：抽"X 是/指/称为 Y"
# 顺序即优先级 —— 讲义里最常用来**下定义**的写法排前面。
# 2026-10 实测真实讲义：`X：Y` 冒号式 112 处 / 105 个不同名字，`X（英文）` 22 处，
# 而 `是指` 只出现 3 次、`称为` 4 次、`定义为` **0 次** —— 所以冒号式必须进这张表，
# 否则引擎会去啃那几个稀有的句式，把大量真定义漏掉。
DEF_PATTERNS = [
    # 冒号式：「焦距：镜头中心到成像平面的距离」
    # 冒号前的名字要求是**紧凑的名词短语**（不含标点、≤24 字），避免把整句话当术语。
    re.compile(r'(?P<t>[\u4e00-\u9fffA-Za-z0-9\-]{2,24}?)\s*[：:]\s*(?P<d>[^。；\n]{4,220})'),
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
# 「中文（英文）」—— 括注里允许中日韩字（光轴（Z 轴）、深度（z）、传感器尺寸（Sensor Size））
EN_TERM_RE = re.compile(r'([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9\-]{1,20})\s*[（(]'
                        r'[A-Za-z][A-Za-z0-9 \-\'/&+.\u4e00-\u9fff]{0,44}?[)）]')
# 英文缩写写在括号里（Direct Linear Transform（DLT））—— 与上一条方向相反
ACRONYM_RE = re.compile(r'[（(]\s*(?P<ac>[A-Z][A-Z0-9]{1,9}(?:-[A-Z0-9]+)*)\s*[)）]')
# 标记型术语
MARK_RE = re.compile(r'\*\*(?P<t>[^*\n]{2,24})\*\*|「(?P<q>[^」\n]{2,24})」|【(?P<b>[^】\n]{2,24})】')

# 说明：这里曾有一个 ANALOGY_RE（抓「就像/好比/相当于…」的句子）用于产出 ②类比。
# 2026-10 随「费曼五段卡」一并废除 —— 「类比」与「通俗化解释」语义重复，
# 是用户反馈里"有点牵强"的直接来源；且抓出来的多半是无关段落（实测「工业相机」的
# 类比段是讲小孔成像的整句）。恢复它之前请先读 GLOSSARY.md「名词解释」。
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
    # 尾部括注整体摘掉。**中英都一样摘** —— 早先只配 `[A-Za-z]` 开头的那种，
    # 于是「刚体运动消除（STEP4第56行）」摘不掉（`STEP4` 后面紧跟着中文「第」，
    # 匹配不上），带括号的术语名被 BAD_CHARS 直接判死，整条丢。
    # 实测代价：4.7.3 那一段的三个小节（刚体运动消除 / 变形与应变计算 / 立体三角化）
    # 全部进不了候选池，召回闸报的就是它们。
    # 摘完要留够长度，避免「（矩阵）」这种把术语本身啃没。
    _stripped = re.sub(r'[（(][^（()）]{0,40}?[)）]$', '', t).strip()
    if len(_stripped) >= MIN_TERM:
        t = _stripped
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
        # 半句话 / 步骤指针 / 排版小标题（判据与理由见 _looks_like_clause）
        if _looks_like_clause(t):
            return False
    if re.fullmatch(r'[\d.\-]+', t):
        return False
    if not re.search(r'[\u4e00-\u9fff]', t):
        # 纯英文：只收全大写缩写（IC-GN / ZNCC / SIFT / DIC），不收普通英文单词
        if not re.fullmatch(r'[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*', t):
            return False
    return True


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
