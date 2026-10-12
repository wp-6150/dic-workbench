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

# ============================================================ 问与阈值
QUESTIONS = [
    ("q1", "它解决什么问题", "针对什么困难、不用它行不行"),
    ("q2", "它怎样工作", "别人按你说的能自己推一遍"),
    ("q3", "它什么时候会失败", "条件、边界、什么情况下不成立"),
    ("q4", "它怎样迁移到你的课设任务", "挂到你自己的实验 / 数据 / 记录上"),
]

# 判通过的阈值（都在 scripts/test_learn.py 里用「好答案 / 及格答案 / 解答案」三类校准过）
MIN_ANSWER_CHARS = 8        # 一问少于这么多字算没答
ACCURACY_PASS = 0.5         # 关键要素命中率
TERMS_MIN_CATS = 1          # 术语这一项：四类证据（术语名 / 英文名 / 公式符号 / 代码标识符）
#                             **至少用上一类**就算过 —— 不是「四类里中三类」。
#                             为什么把阈值改小（2026-10-07，真跑 scripts/test_learn.py 之后）：
#                             三条中文口语好答案在旧阈值（0.75 = 中三类）下**全部挂零**，
#                             因为那等于要求「逐字写标题 × 写英文名 × 写公式符号 × 写函数名」，
#                             那是默写，不是复述。判别力仍在：敷衍答案一个术语都用不上。
TRANSFER_PASS = 2           # 迁移词**不同**命中个数
COPY_RUN = 12               # 与卡片文本连续重合多少字算照抄
COPY_TOTAL = 24             # 连续片段加起来多少字算照抄
DUP_ANSWERS = 2             # 四问里出现这么多份高度相同的答案算复制粘贴

# ============================================================ 迁移词表（通用工程语境，不是卡片专属）
# 规则：只有「挂到自己的实验 / 数据 / 记录」上才算迁移，所以这里全是课设里真实存在的物件名。
TRANSFER_WORDS = [
    "我的", "我们组", "这个课设", "本次", "这次", "实验", "数据", "记录", "上传",
    "标定", "棋盘格", "散斑", "图像", "结果", "结论", "参数", "内参", "外参",
    "验收", "指标", "误差", "rms", "px", "中期", "答辩", "日志",
]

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

# ============================================================ 各问的题面（卡片里本来就有，抄过来用）
# 卡片模型是「定义 + 通俗化解释」（见 GLOSSARY.md 名词解释 条目）：
#   def   ① 定义        讲义原句（长了就截）
#   plain ② 通俗化解释   讲给 12 岁的人听的那种说法
#   formula / code       折叠区里的细节，不是独立层次
#   quiz  ⑤ 自测         术语旁的按钮
# **`analogy`（类比）已废除** —— 它和「通俗化解释」语义重复，是上一版费曼五段卡
# 让人觉得「牵强」的原因。谁要恢复它，必须连同下面这张表与 canonical() 一起复核。
FIELD_BY_Q = {"q1": "def", "q2": "plain", "q3": "code", "q4": "quiz"}


# ============================================================ 文本工具
_PUNCT = "，。；：、！？（）《》“”‘’「」【】…—,.!?;:()[]{}<>\"'·~`|/\\*#+-=_%^&$@\u3000\t\r\n"
_SPLIT_RE = re.compile(f"[{re.escape(_PUNCT)}]+")
_WS_RE = re.compile(r"\s+")


def norm(s: str) -> str:
    """归一化：只留汉字、字母、数字。用于「连续重合」判定，避免被空格标点绕过。"""
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", s or "")


def lower(s: str) -> str:
    return (s or "").lower()


def content_of(s: str) -> str:
    """去掉标点后的内容，用于长度判定与分点判定。"""
    return "".join(ch for ch in (s or "") if ch not in _PUNCT)


def has_bullets(s: str) -> bool:
    """分点信号：换行 + 列表符号，或「①/1./- 」这类行首标记。

    至少要有两个点才算分点 —— 一个符号不构成结构。
    """
    lines = [l.strip() for l in (s or "").split("\n") if l.strip()]
    marked = [l for l in lines if re.match(r"^([-*·•①-⑳]|\d+[.、)]|第[一二三四五六七八九十]|首先|然后|最后|其次)", l)]
    if len(marked) >= 2:
        return True
    return bool(re.search(r"[；;]", s or "")) and len(content_of(s)) >= 40


def longest_common_run(a: str, b: str) -> int:
    """最长公共连续子串长度（归一化后）。答案都不会超过几千字，朴素 DP 足够。"""
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        ai = a[i - 1]
        for j in range(1, len(b) + 1):
            if ai == b[j - 1]:
                v = prev[j - 1] + 1
                cur[j] = v
                if v > best:
                    best = v
        prev = cur
    return best


def bigrams(s: str) -> set:
    t = norm(s)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def similarity(a: str, b: str) -> float:
    A, B = bigrams(a), bigrams(b)
    if not A or not B:
        return 0.0
    return len(A & B) / len(A | B)


# ============================================================ 卡片 → 关键元素（机械提取）
_EN_STOP = {
    "and", "or", "of", "the", "a", "an", "to", "in", "on", "for", "with", "by",
    "from", "at", "is", "are", "as", "vs", "into", "using", "use", "based",
}
_CODE_STOP = {"cv", "cv2", "np", "plt", "os", "sys", "json", "re", "self", "true", "false", "none"}


# 卡片英文名里的通用词：写不写都不算术语证据，去掉以免拉低命中率
EN_STOP = _EN_STOP | {
    "world", "frame", "frames", "image", "plane", "coordinates", "coordinate",
    "matrix", "rotation", "extrinsics", "normalized", "homogeneous", "pixel",
}
# 允许的变体：一个英文词根命中多条写法都算过（normalize / normalized / normalise）
EN_VARIANTS = {
    "normalize": ["normalize", "normalized", "normalise", "normalised", "normalization"],
    "homogeneous": ["homogeneous", "homogenous", "homogen"],
    "distortion": ["distortion", "distort"],
    "extrinsic": ["extrinsic", "extrinsics"],
}


def extract_en(text: str) -> list:
    """英文术语词：长度 ≥3、非通用词。用作「术语名」维度的一部分。"""
    out = []
    for tok in re.split(r"[^0-9A-Za-z]+", text or ""):
        t = tok.strip()
        if len(t) >= 3 and lower(t) not in EN_STOP and lower(t) not in _EN_STOP:
            out.append(t)
    return out


def _en_variants(word: str) -> list:
    w = lower(word)
    for root, forms in EN_VARIANTS.items():
        if w == root or w in forms or (len(w) >= 4 and w.startswith(root[:5])):
            return forms
    return [word]


# 术语标题的自然写法。学生讲的是中文口语，很少有人逐字念出卡片标题 ——
# 真跑时的原话是「归一化」「坐标系」「外参」，标题却是「归一化平面」「四个坐标系」
# 「旋转矩阵与外参」，于是术语项全挂零（2026-10-07，scripts/test_learn.py 第一次真跑）。
_TITLE_QUANT = re.compile(r"^(?:这|那|[一二三四五六七八九十两]+)[个种条类套项]")
_TITLE_SPLIT = re.compile(r"[与和、/／·]|及")
_TITLE_GENERIC = ("坐标系", "平面", "矩阵", "张量", "向量", "模型", "方法", "公式",
                  "系数", "参数", "变换", "误差", "曲线", "图像", "系统", "算法",
                  "标定", "重建")


def term_keys(term: str) -> list:
    """「术语名」这一类的取值：标题本身 + 标题的自然缩写（机械、可解释）。

    规则：
      1. 标题本身（「归一化平面」）；
      2. 去掉开头的数量词（「四个坐标系」→「坐标系」）；
      3. 按连接词切分（「旋转矩阵与外参」→「旋转矩阵」「外参」）；
      4. 片段去掉结尾的通用名词（「归一化平面」→「归一化」，「旋转矩阵」→「旋转」），
         只在剩下的部分 ≥2 字时才收。

    边界：这是**术语名**这一类，只回答「有没有用上这张卡的词」；它不等于「讲清楚了」——
    讲没讲清楚由准确性那一项的要素命中来判，两道门都过才算掌握。
    """
    t = (term or "").strip()
    if not t:
        return []
    keys = [t]
    for seg in _TITLE_SPLIT.split(t):
        seg = _TITLE_QUANT.sub("", seg.strip())
        if not seg:
            continue
        keys.append(seg)
        for g in _TITLE_GENERIC:
            if seg.endswith(g) and len(seg) - len(g) >= 2:
                keys.append(seg[: -len(g)])
                break
    out = []
    for k in keys:
        if k and k not in out:
            out.append(k)
    return out


def extract_symbols(text: str) -> list:
    """公式里值得要求学生写出来的符号。

    **只收多字符符号**（f_x / c_y / k1 / \\theta / \\det）—— 单字母变量（x、u）不收：
    它们在中文句子里会偶然命中，拿它们打分会奖励「碰巧写了这个字」，不是理解证据。
    下划线写法（f_x）与紧凑写法（f_x → fx）都算命中，因为学生手写两种都可能。
    """
    out = set()
    for m in re.finditer(r"\\([A-Za-z]+)", text or ""):
        name = m.group(1)
        if name in ("text", "quad", "qquad", "begin", "end", "cdot", "left", "right",
                    "mathrm", "mathbf", "frac", "sqrt", "bmatrix", "pmatrix", "top", "circ"):
            continue
        out.add("\\" + name)
        out.add(name)
    for m in re.finditer(r"(?<![A-Za-z])([A-Za-z]{1,2})_([A-Za-z0-9]{1,2})", text or ""):
        out.add(f"{m.group(1)}_{m.group(2)}")
        out.add(f"{m.group(1)}{m.group(2)}")          # f_x → fx
        out.add(f"{m.group(1)}_{m.group(2)}".replace("_", ""))
    for m in re.finditer(r"(?<![A-Za-z0-9])([kdp][0-9])(?![0-9])", text or ""):
        out.add(m.group(1))
    return sorted({s for s in out if len(s.strip("\\")) >= 2})


def extract_code_ids(text: str) -> list:
    """代码标识符：反引号里的内容 + functionName/camelCase 形态的 token。"""
    out = set()
    for m in re.finditer(r"`([^`]+)`", text or ""):
        for tok in re.split(r"[^0-9A-Za-z_]+", m.group(1)):
            t = tok.strip("_")
            if len(t) >= 4 and not t.isdigit() and lower(t) not in _CODE_STOP:
                out.add(t)
    for m in re.finditer(r"\b([A-Za-z_][A-Za-z0-9_]{3,})\b", text or ""):
        t = m.group(1)
        if re.search(r"[A-Z]", t[1:]) and lower(t) not in _CODE_STOP:
            out.add(t)
    return sorted(out)


def core_of(card: dict) -> list:
    """关键要素：优先用 CORE 里的人工校正表，缺表时退化为「卡片术语 + 英文名」。"""
    tid = card.get("id") or ""
    if tid in CORE:
        return CORE[tid]
    items = [(card.get("term") or "术语本身", [card.get("term") or ""])]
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


def canonical(card: dict) -> str:
    """卡片的标准表述（学生交完之后可以对照自查）。字段都是资料层已有的。"""
    return "\n".join(
        f"{label}：{(card.get(field) or '').strip()}"
        for label, field in (("定义", "def"), ("通俗化解释", "plain"),
                             ("公式", "formula"), ("代码落点", "code"))
        if (card.get(field) or "").strip()
    )


# ============================================================ 命中统计
def _hit_any(text: str, keys: list) -> bool:
    t = lower(text)
    return any(lower(k) in t for k in keys if k)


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
SHORT_QN = {"q1": "解决什么问题", "q2": "怎样工作", "q3": "什么时候失败", "q4": "怎样迁移"}
ELEM_BY_Q = {
    "t15": {"q1": [0, 1, 2], "q2": [0, 2], "q3": [3], "q4": [0, 1]},
    "t16": {"q1": [0, 1], "q2": [1, 2], "q3": [3], "q4": [0, 1, 3]},
    "t17": {"q1": [0, 1], "q2": [0, 1, 2], "q3": [3], "q4": [0, 1]},
    "t18": {"q1": [0, 2], "q2": [0, 1], "q3": [1, 2], "q4": [3]},
}
ACC_MIN_PER_Q = 1           # 每一问至少命中这么多条要素（有几条算几条）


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


# ============================================================ 主入口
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
