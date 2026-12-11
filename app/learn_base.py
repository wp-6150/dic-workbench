# -*- coding: utf-8 -*-
"""复述评分引擎的底座：题库常量、判定阈值与文本 / 术语抽取工具。

2026-12 从 app/learn.py 纯搬家而来：被搬的代码逐字未改。
learn.py 会把这些名字 import 回去，所以 import learn 之后对外名字照旧可用。
CORE 与 ELEM_BY_Q 两张表是例外 —— scripts/smoke_src_scan.py 按源码文本读它们，
两本必须留在 learn.py 里，所以读这两张表的判定也跟着留下了。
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


SHORT_QN = {"q1": "解决什么问题", "q2": "怎样工作", "q3": "什么时候失败", "q4": "怎样迁移"}
ACC_MIN_PER_Q = 1           # 每一问至少命中这么多条要素（有几条算几条）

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
    # 2026-12-07：卡片标题常带一个符号（「焦距 f」「内参矩阵 K」「视野 FOV」），
    # 学生讲中文时只说「焦距」。不去掉尾符号就成了必须逐字念全称，
    # 实测「焦距」写三遍仍判「没能说出「焦距 f」」—— 这是术语项的全假阴性。
    base = re.sub(r"[\s（(]*[A-Za-z][）)]?$", "", t).strip()
    if base and base != t and len(base) >= 2:
        keys.append(base)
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
