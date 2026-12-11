# -*- coding: utf-8 -*-
"""讲义正文的纯文本处理：去标签、切节、交叉引用、图片路径改写。

这些函数与「怎么装配、怎么写盘」无关，单独放一个文件 —— 主脚本 build_handout_content.py
只留流程，两边都能各自留在 20 KB 以内（提交前闸门的规矩）。
"""
from __future__ import annotations

import html as _html
import os
import re

HEAD2_RE = re.compile(r'<h2\s+id="(?P<id>[^"]+)"\s+data-num="(?P<num>[^"]*)"\s*>(?P<title>.*?)</h2>', re.S)
HEAD3_RE = re.compile(r'<h3\s+id="(?P<id>[^"]+)"\s+data-num="(?P<num>[^"]*)"\s*>(?P<title>.*?)</h3>', re.S)
TAG_RE = re.compile(r"<[^>]+>")
FIGCAP_RE = re.compile(r'<figcaption[^>]*>(.*?)</figcaption>', re.S)
IMGSRC_RE = re.compile(r'<img[^>]+src="([^"]+)"', re.S)
# 正文里的交叉引用（只在文本节点替换）
XREF_SECTION_RE = re.compile(r"§\s*(\d+(?:\.\d+)+)")
XREF_FIG_RE = re.compile(r"图\s*(\d+)\s*[.．]\s*(\d+)")
XREF_ALG_RE = re.compile(r"\b(L(?:0[1-9]|10))\b")


# 正文里出现的线代概念 → 线代篇。只链**每节第一次出现**（正文里「RQ 分解」出现 365 次，
# 全链会把页面糊成一片链接）。顺序有关：长词在前，避免「奇异值分解」被「奇异值」截断。
# 2026-11-28 第二轮：线代册重写为 8 篇（去掉矩阵乘法/转置/逆/秩/零空间这类基础项），
# 映射随之改到新编号 —— 旧编号会把正文链到不存在的篇，生成时会报「指向不存在的线代篇」。
ALG_TERMS = [
    ("奇异值分解", "L02"), ("最小二乘", "L03"), ("齐次坐标", "L01"),
    ("特征值", "L05"), ("特征向量", "L05"),
    ("本质矩阵", "L06"), ("基础矩阵", "L06"), ("八点法", "L06"),
    ("RQ 分解", "L04"), ("QR 分解", "L04"), ("SVD", "L02"),
    ("三角化", "L07"), ("矩阵分解", "L08"),
]


def strip_tags(s: str) -> str:
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s, flags=re.S)
    s = TAG_RE.sub(" ", s)
    s = _html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def split_nodes(fragment: str):
    """把一节 HTML 切成 [(是否标签, 文本)] —— 只在「不是标签」的片段里做替换。"""
    out, pos = [], 0
    for m in re.finditer(r"<[^>]+>", fragment):
        if m.start() > pos:
            out.append((False, fragment[pos:m.start()]))
        out.append((True, m.group(0)))
        pos = m.end()
    if pos < len(fragment):
        out.append((False, fragment[pos:]))
    return out


# 代码与公式里的「§3.2」「图2.1」「L09」不是引用，是例子或 SVG 坐标（实测：第2章一段
# <pre> 里的 SVG 路径 L09.0,10.0 被当成了线代 L09，生成时报警）。先整块挖出来，处理完再放回。
#
# 2026-11-29 追加 <a>：自动交叉引用原来是钻进已有链接里做替换的，后果有两个 ——
# ① 生成 <a><a></a></a> 嵌套锚点（浏览器会把外层拆开，点哪儿都可能跳错）；
# ② 手写的跳转入口「线代册 L02 →」被从中间切开，文字折行错乱。
# 已有的链接一律不碰，交给作者自己写。
_PROTECT_RE = re.compile(r"<(pre|code)\b[^>]*>.*?</\1>|<a\b[^>]*>.*?</a>", re.S)


# 数学变量斜体（2026-12-07，用户报「公式里 l 像 1」）：手写层把变量直接写成
# e<sub>l</sub> 这种纯文本，正文用的是 Times 正体，小写 l 就是一竖，与数字 1 难分；
# 斜体 l 带尾，一眼能认。约定：**单个拉丁字母紧跟 <sub>/<sup>** 就是数学变量，包一层
# <i>；只动这一种形状，正文里成串的英文单词、代码、链接文字都不碰。
_VAR_BEFORE_INDEX = re.compile(r"(?<![A-Za-z0-9>])([A-Za-z])(?=<su[bp]>)")
_VAR_IN_INDEX = re.compile(r"(<su[bp]>)([A-Za-z])(</su[bp]>)")


def italic_vars(fragment: str) -> str:
    """把「变量 + 下标」里的字母包成斜体；<pre>/<code>/<a> 整块跳过。"""
    keep = []

    def stash(m):
        keep.append(m.group(0))
        return "\x00V%d\x00" % (len(keep) - 1)

    guarded = _PROTECT_RE.sub(stash, fragment)
    guarded = _VAR_BEFORE_INDEX.sub(lambda m: "<i>%s</i>" % m.group(1), guarded)
    guarded = _VAR_IN_INDEX.sub(
        lambda m: "%s<i>%s</i>%s" % (m.group(1), m.group(2), m.group(3)), guarded)
    for i, block in enumerate(keep):
        guarded = guarded.replace("\x00V%d\x00" % i, block)
    return guarded


def linkify(fragment: str, sec_ids: set, fig_ids: set, alg_ids: set,
            sub_ids: set = frozenset(), used: set = None) -> tuple:
    """包一层：把 <pre>/<code> 整块保护起来，避免把代码里的编号误当交叉引用。"""
    keep = []

    def stash(m):
        keep.append(m.group(0))
        return "\x00K%d\x00" % (len(keep) - 1)

    guarded = _PROTECT_RE.sub(stash, fragment)
    out, hits = _linkify_core(guarded, sec_ids, fig_ids, alg_ids, sub_ids, used)
    for i, block in enumerate(keep):
        out = out.replace("\x00K%d\x00" % i, block)
    return out, hits


def _linkify_core(fragment: str, sec_ids: set, fig_ids: set, alg_ids: set,
                  sub_ids: set = frozenset(), used: set = None) -> tuple:
    """文本节点里把 §3.2 / 图2.1 / L07 换成交叉引用锚点。返回 (新片段, 命中统计)。"""
    hits = {"sec": 0, "fig": 0, "alg": 0, "dangling_sec": [], "dangling_alg": []}

    def sub_text(t: str) -> str:
        def s_repl(m):
            # §3.2 → 节（sec-3.2）；§3.2.1 → 子节（sub-3.2.1）。两级都链，否则
            # 讲义里最常见的「见 §3.1.4」会全部变成死引用（实测 40+ 处）。
            num = m.group(1)
            key = ("sub-" if num.count(".") >= 2 else "sec-") + num
            pool = sub_ids if num.count(".") >= 2 else sec_ids
            if key not in pool:
                hits["dangling_sec"].append(num)
                return m.group(0)
            hits["sec"] += 1
            return '<a class="xref" href="#%s">%s</a>' % (key, m.group(0))

        def f_repl(m):
            key = "fig-%s-%s" % (m.group(1), m.group(2))
            hits["fig"] += 1
            return '<a class="xref xref-fig" href="#%s">%s</a>' % (key, m.group(0))

        def a_repl(m):
            key = m.group(1)
            if key not in alg_ids:
                hits["dangling_alg"].append(key)
                return m.group(0)
            hits["alg"] += 1
            return '<a class="xref xref-alg" href="#%s">%s</a>' % (key, key)

        t = XREF_SECTION_RE.sub(s_repl, t)
        t = XREF_FIG_RE.sub(f_repl, t)
        t = XREF_ALG_RE.sub(a_repl, t)
        # 术语首次出现时链到线代篇（used 由调用方按「节」共享）
        for term, lid in ALG_TERMS:
            if lid not in alg_ids or term in used:
                continue
            pos = t.find(term)
            if pos < 0:
                continue
            used.add(term)
            t = (t[:pos] + '<a class="xref xref-alg" href="#%s">%s</a>' % (lid, term)
                 + t[pos + len(term):])
            hits["alg"] += 1
        return t

    if used is None:
        used = set()
    parts = []
    for is_tag, chunk in split_nodes(fragment):
        parts.append(chunk if is_tag else sub_text(chunk))
    return "".join(parts), hits


def split_sections(raw: str):
    """一章 HTML → (intro_html, [section…])。

    节的正文区间 = **本 h2 结束 → 下一个 h2 开始**（含中间所有 h3）。
    这一点踩过坑：早先让区间停在下一个任意级标题，结果子节里的图与公式全被算进子节、
    节的 figures 只统计到一半（实测 32 张图只收到 17 张）。子节另存一份自己的区间，
    只为做锚点跳转。
    """
    h2s = [(m.start(), m.end(), m) for m in HEAD2_RE.finditer(raw)]
    h3s = [(m.start(), m.end(), m) for m in HEAD3_RE.finditer(raw)]
    if not h2s:
        return raw, []
    intro = raw[: h2s[0][0]]
    sections = []
    for i, (start, end, m) in enumerate(h2s):
        sec_end = h2s[i + 1][0] if i + 1 < len(h2s) else len(raw)
        subs = []
        my_h3 = [x for x in h3s if start < x[0] < sec_end]
        for j, (hs, he, hm) in enumerate(my_h3):
            sub_end = my_h3[j + 1][0] if j + 1 < len(my_h3) else sec_end
            subs.append({
                "id": hm.group("id"),
                "num": hm.group("num") or "",
                "title": strip_tags(hm.group("title")),
                "html": raw[he:sub_end],
            })
        sections.append({
            "id": m.group("id"),
            "num": m.group("num") or "",
            "title": strip_tags(m.group("title")),
            "html": raw[end:sec_end],
            "subs": subs,
        })
    return intro, sections


IMG_SRC_RE = re.compile(r'src="assets/img/([^"]+)"')


def fix_images(fragment: str, static_figs: set) -> tuple:
    """把正文里的 src="assets/img/x.webp" 改写成工作台能发的 /static/figures/x.webp。

    为什么在生成阶段改而不是运行时：图片与讲义文本一一对应，路径写死在一处才好核对；
    缺图则原样保留并在 missing_images 里登记，页面渲染成占位（不偷偷换图）。
    """
    missing = []

    def repl(m):
        name = m.group(1)
        if name in static_figs:
            return 'src="/static/figures/%s"' % name
        missing.append(name)
        return m.group(0)

    return IMG_SRC_RE.sub(repl, fragment), missing


def figures_in(fragment: str) -> list:
    out = []
    for m in re.finditer(r"<figure.*?</figure>", fragment, re.S):
        cap = FIGCAP_RE.search(m.group(0))
        src = IMGSRC_RE.search(m.group(0))
        out.append({
            "label": strip_tags(cap.group(1)) if cap else "",
            "src": src.group(1) if src else "",
        })
    return out


