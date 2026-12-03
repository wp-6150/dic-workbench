#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""讲义导入：Word(.docx) → Markdown（公式转成 `$LaTeX$`）。

**为什么需要它**：Word 里的公式是 OMML（`<m:oMath>`）—— 一种 XML 嵌套结构，
既不是文本也不是 LaTeX。用文本方式读，它会碎成 `_tx ,_ty, _tz` 这种碎片，
看起来就是"公式乱码"。本模块把它还原成工作台自己能渲染的 `$...$`。

三条纪律：
  1. **零第三方依赖**（红线：不许引依赖 / 不许外部请求）。只用标准库 zipfile + ElementTree。
  2. **不认识的构造原样保留**，绝不吞内容 —— 宁可留一段可疑文本，也不静默丢公式。
  3. 只覆盖本课设讲义实际出现的构造（分式 / 上下标 / 行列式 / 根号 / 重音 / 大算子 / 括号 / 函数）。

用法：
    python app/docx_ingest.py <讲义.docx> [--out x.md] [--part A]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

import paths as _paths

ROOT = _paths.APP_ROOT                      # 可写数据所在目录（打包后 = exe 旁边）

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"

# ---------------------------------------------------------------------------
# Unicode → LaTeX（讲义里真的出现过的那些）
# ---------------------------------------------------------------------------
UNI2TEX = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta",
    "ε": r"\varepsilon", "ζ": r"\zeta", "η": r"\eta", "θ": r"\theta",
    "κ": r"\kappa", "λ": r"\lambda", "μ": r"\mu", "ν": r"\nu", "ξ": r"\xi",
    "π": r"\pi", "ρ": r"\rho", "σ": r"\sigma", "τ": r"\tau", "φ": r"\varphi",
    "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega",
    "Γ": r"\Gamma", "Δ": r"\Delta", "Θ": r"\Theta", "Λ": r"\Lambda",
    "Ξ": r"\Xi", "Π": r"\Pi", "Σ": r"\Sigma", "Φ": r"\Phi", "Ψ": r"\Psi",
    "Ω": r"\Omega",
    "×": r"\times", "÷": r"\div", "·": r"\cdot", "⋅": r"\cdot",
    "±": r"\pm", "∓": r"\mp",
    "≤": r"\leq", "≥": r"\geq", "≠": r"\neq", "≈": r"\approx",
    "≡": r"\equiv", "∝": r"\propto", "∞": r"\infty",
    "∂": r"\partial", "∇": r"\nabla",
    "∑": r"\sum", "∏": r"\prod", "∫": r"\int",
    "→": r"\rightarrow", "←": r"\leftarrow", "↦": r"\mapsto", "⇒": r"\Rightarrow",
    "⊤": r"\top", "⊥": r"\perp", "⊗": r"\otimes", "∈": r"\in",
    "∥": r"\parallel", "∗": "*", "°": r"^{\circ}",
}

FUNC = {"sin", "cos", "tan", "log", "ln", "lg", "exp", "min", "max",
        "det", "arg", "diag", "tr", "rank", "lim", "sup", "inf", "gcd"}

MATH_SPECIAL = {"\\": r"\backslash", "{": r"\{", "}": r"\}", "_": r"\_",
                "^": r"\^", "&": r"\&", "%": r"\%", "#": r"\#", "$": r"\$"}

CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")


def _is_cjk(ch: str) -> bool:
    return bool(CJK.match(ch))


def text_to_latex(s: str) -> str:
    """把 OMML 里的一段可见文字转成 LaTeX 片段。
    中文/全角标点包进 \\text{}（正体，且 LaTeX 数学模式里放不下汉字）；
    希腊字母与常用符号走 Unicode 映射；其余按数学模式转义。"""
    out, buf = [], []

    def flush_cjk():
        if buf:
            out.append(r"\text{" + "".join(buf) + "}")
            buf.clear()

    i = 0
    while i < len(s):
        ch = s[i]
        if _is_cjk(ch):
            buf.append(ch)
            i += 1
            continue
        flush_cjk()
        if ch in UNI2TEX:
            out.append(UNI2TEX[ch])
        elif ch == " ":
            out.append(" ")
        elif ch in MATH_SPECIAL:
            out.append(MATH_SPECIAL[ch])
        else:
            out.append(ch)
        i += 1
    flush_cjk()

    # 整段就是一个函数名 → 用正体算子（\min_\mathbf{p} 这种写法才好看）
    res = "".join(out)
    if res in FUNC:
        return "\\" + res
    return res


# ---------------------------------------------------------------------------
# OMML → LaTeX
# ---------------------------------------------------------------------------
def _val(node, name: str, default: str = "") -> str:
    """取 <m:xxx m:val="…"/> 的属性"""
    child = node.find(M + name)
    if child is None:
        child = node.find(W + name)
    if child is None:
        return default
    return (child.get(M + "val") or child.get(W + "val") or default)


def _kids(node) -> str:
    """渲染一个 OMML 容器的全部子节点（跳过 *Pr 属性节点）"""
    parts = []
    for ch in node:
        tag = ch.tag
        if tag.endswith("Pr"):          # m:fPr / m:dPr / m:naryPr … 属性，不产出内容
            continue
        parts.append(_node(ch))
    return "".join(parts)


def _runs(node) -> str:
    """一个 <m:r> 里的文字（可能含 <m:t> 与 <w:t>）"""
    buf = []
    for t in node:
        if t.tag in (M + "t", W + "t"):
            buf.append(t.text or "")
        elif t.tag == W + "br":
            buf.append("\n")
    return text_to_latex("".join(buf))


def _matrix(el, env: str = "bmatrix") -> str:
    rows = []
    for mr in el.findall(M + "mr"):
        rows.append(" & ".join(_kids(e) for e in mr.findall(M + "e")))
    return r"\begin{%s}%s\end{%s}" % (env, r" \\ ".join(rows), env)


DELIM_ENV = {"(": "pmatrix", "[": "bmatrix", "{": "Bmatrix", "|": "vmatrix"}


def _node(el) -> str:
    tag = el.tag
    if tag in (M + "t", W + "t"):
        return text_to_latex(el.text or "")
    if tag == M + "r":
        return _runs(el)

    # ---- 分式 ----
    if tag == M + "f":
        num = el.find(M + "num")
        den = el.find(M + "den")
        return r"\frac{%s}{%s}" % (_kids(num) if num is not None else "",
                                   _kids(den) if den is not None else "")

    # ---- 上下标 ----
    if tag == M + "sSub":
        e, sub = el.find(M + "e"), el.find(M + "sub")
        return "{%s}_{%s}" % (_kids(e) if e is not None else "",
                              _kids(sub) if sub is not None else "")
    if tag == M + "sSup":
        e, sup = el.find(M + "e"), el.find(M + "sup")
        return "{%s}^{%s}" % (_kids(e) if e is not None else "",
                              _kids(sup) if sup is not None else "")
    if tag == M + "sSubSup":
        e = el.find(M + "e"); sub = el.find(M + "sub"); sup = el.find(M + "sup")
        return "{%s}_{%s}^{%s}" % (_kids(e) if e is not None else "",
                                   _kids(sub) if sub is not None else "",
                                   _kids(sup) if sup is not None else "")

    # ---- 括号 / 定界符：起止符由 dPr 给；多个 m:e 之间按 sepChr 拼 ----
    if tag == M + "d":
        p = el.find(M + "dPr")
        beg = _val(p, "begChr", "(") if p is not None else "("
        end = _val(p, "endChr", ")") if p is not None else ")"
        sep = _val(p, "sepChr", "|") if p is not None else "|"
        if beg in ("", "\u0000"):
            beg = ""
        if end in ("", "\u0000"):
            end = ""
        # 特例：里面就是一个矩阵 → 由定界符决定 matrix 环境的括号，
        # 否则会变成 `\left[ \begin{bmatrix}…` 两层括号（[[…]]）。
        es = el.findall(M + "e")
        if len(es) == 1:
            kids = [c for c in es[0] if not c.tag.endswith("Pr")]
            if len(kids) == 1 and kids[0].tag == M + "m":
                return _matrix(kids[0], DELIM_ENV.get(beg, "matrix"))
        inner = (" " + (UNI2TEX.get(sep, sep)) + " ").join(_kids(e) for e in es)
        return r"\left%s %s \right%s" % (beg, inner, end)

    # ---- 根号 ----
    if tag == M + "rad":
        p = el.find(M + "radPr")
        hide = _val(p, "degHide", "0") if p is not None else "0"
        e = el.find(M + "e")
        deg = el.find(M + "deg")
        body = _kids(e) if e is not None else ""
        if hide in ("1", "true", "on") or deg is None:
            return r"\sqrt{%s}" % body
        return r"\sqrt[%s]{%s}" % (_kids(deg), body)

    # ---- 矩阵 / 行列式（没被 m:d 包的裸矩阵，保留 bmatrix 自带的括号）----
    if tag == M + "m":
        return _matrix(el, "bmatrix")

    # ---- 大算子（∑ ∏ ∫）----
    if tag == M + "nary":
        p = el.find(M + "naryPr")
        chr_ = _val(p, "chr", "∫") if p is not None else "∫"
        op = UNI2TEX.get(chr_, chr_)
        sub, sup, e = el.find(M + "sub"), el.find(M + "sup"), el.find(M + "e")
        return "%s_{%s}^{%s}%s" % (
            op,
            _kids(sub) if sub is not None else "",
            _kids(sup) if sup is not None else "",
            _kids(e) if e is not None else "")

    # ---- 重音：hat / bar / vec ----
    if tag == M + "acc":
        p = el.find(M + "accPr")
        chr_ = _val(p, "chr", "\u0302") if p is not None else "\u0302"
        e = el.find(M + "e")
        body = _kids(e) if e is not None else ""
        if chr_ in ("\u0302", "^", "\u02c6"):
            return r"\hat{%s}" % body
        if chr_ in ("\u0304", "\u00af", "¯", "\u0305"):
            return r"\bar{%s}" % body
        if chr_ in ("\u20d7", "\u2192", "\u20d6"):
            return r"\vec{%s}" % body
        return r"\hat{%s}" % body

    if tag == M + "bar":
        e = el.find(M + "e")
        return r"\bar{%s}" % (_kids(e) if e is not None else "")

    # ---- 函数 / 极限位置 ----
    if tag == M + "func":
        name = el.find(M + "fName")
        e = el.find(M + "e")
        return "%s{%s}" % (_kids(name) if name is not None else "",
                           _kids(e) if e is not None else "")
    if tag in (M + "limLow", M + "limUpp"):
        e, lim = el.find(M + "e"), el.find(M + "lim")
        mark = "_" if tag == M + "limLow" else "^"
        return "{%s}%s{%s}" % (_kids(e) if e is not None else "", mark,
                               _kids(lim) if lim is not None else "")

    # ---- 容器：直接透传 ----
    if tag in (M + "e", M + "num", M + "den", M + "sub", M + "sup", M + "deg",
               M + "lim", M + "fName", M + "oMath", M + "oMathPara",
               M + "groupChr", M + "box", M + "borderBox", M + "phant",
               M + "mr", M + "eqArr", M + "mPr", M + "ctrlPr"):
        return _kids(el)

    # 不认识的构造：**原样保留**内部内容，不吞
    return _kids(el)


def omml_to_latex(el) -> str:
    """一个 <m:oMath> → LaTeX（不含 $ 定界符）"""
    s = _node(el)
    s = re.sub(r"\s+", " ", s).strip()
    return s


# ---------------------------------------------------------------------------
# docx → Markdown
# ---------------------------------------------------------------------------
def _style_level(p) -> int:
    """段落样式 → 标题层级（0 表示正文）"""
    ppr = p.find(W + "pPr")
    if ppr is not None:
        st = ppr.find(W + "pStyle")
        if st is not None:
            v = (st.get(W + "val") or "")
            m = re.search(r"(\d+)", v)
            if ("eading" in v or "标题" in v or v.isdigit()) and m:
                lv = int(m.group(1))
                if 1 <= lv <= 6:
                    return lv
    return 0


def _text_level(t: str) -> int:
    """没样式时按中文讲义的习惯认标题：第N章 / N.N / N.N.N"""
    s = t.strip()
    if re.match(r"^第\s*[0-9一二三四五六七八九十]+\s*章", s):
        return 1
    if re.match(r"^\d+\.\d+\.\d+\s", s):
        return 3
    if re.match(r"^\d+\.\d+\s", s) and len(s) < 40:
        return 2
    return 0


def _walk_p(el, rels, figmap, stats, out):
    """按**文档顺序**摊平一个段落：文字与行内公式必须保持原来的先后位置。

    迭代12 踩过：先前是把整段文字取出来、再把所有公式 push 到段尾，于是
    「其中 $f$ 为相机焦距，$(x_c,y_c,z_c)$ 为相机坐标系中的坐标」变成
    「其中为相机焦距，和为相机坐标系中的坐标」+ 末尾一串公式 ——
    变量从原来的位置上消失了，读起来就是错的。

    遇到 oMath / blip 就**不再往下递归**，避免把公式内部的文字当成正文重复取一遍。
    """
    for ch in el:
        tag = ch.tag
        if tag == M + "oMathPara":
            inner = ch.find(M + "oMath")
            if inner is not None:
                out.append("\n$$" + omml_to_latex(inner) + "$$\n")
            continue
        if tag == M + "oMath":
            out.append("$" + omml_to_latex(ch) + "$")
            continue
        if tag == A + "blip":
            base = os.path.basename(rels.get(ch.get(R + "embed"), "") or "")
            fig = figmap.get(base)
            if fig:
                out.append(f"![{fig['label']} {fig['caption']}]"
                           f"(/static/figures/{fig['file']})")
            elif base:
                out.append(f"〔图: {base}〕")
            stats["images"] += 1
            continue
        if tag == W + "t":
            out.append(ch.text or "")
            continue
        if tag == W + "tab":
            out.append(" ")
            continue
        if tag in (W + "br", W + "cr"):
            out.append("\n")
            continue
        if tag == W + "pPr":          # 段落属性，不产出内容
            continue
        _walk_p(ch, rels, figmap, stats, out)


def _para_md(p, rels, figmap, stats) -> str:
    """一个 <w:p> → markdown"""
    parts = []
    _walk_p(p, rels, figmap, stats, parts)
    line = "".join(parts).strip()
    text = "".join(t.text or "" for t in p.iter(W + "t")).strip()
    if not line:
        return ""

    # 整段就是一个行内公式（没有文字）→ 提升成独立公式
    if not text and re.fullmatch(r"\$[^$]+\$", line):
        return "\n" + line.replace("$", "$$") + "\n"

    lv = _style_level(p) or _text_level(text)
    if lv:
        stats["headings"] += 1
        return "\n" + "#" * lv + " " + line + "\n"

    ppr = p.find(W + "pPr")
    if ppr is not None and ppr.find(W + "numPr") is not None:
        return "- " + line
    if re.match(r"^\d+[、.)]\s*", line):
        return "- " + re.sub(r"^\d+[、.)]\s*", "", line)
    return line + "\n"


def load_figures() -> dict:
    """data/figures.json 的 src(原始图片名) → 那张配图。讲义里的插图靠它反查。"""
    path = os.path.join(ROOT, "data", "figures.json")
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            items = (json.load(f).get("items") or [])
    except Exception:
        return {}
    return {it.get("src"): it for it in items if it.get("src")}


def docx_to_markdown(path: str) -> dict:
    z = zipfile.ZipFile(path)
    rels = {}
    root = ET.fromstring(z.read("word/_rels/document.xml.rels"))
    for r in root.findall(PR + "Relationship"):
        rels[r.get("Id")] = r.get("Target")

    figmap = load_figures()
    stats = {"paras": 0, "headings": 0, "math": 0, "images": 0}
    doc = ET.fromstring(z.read("word/document.xml"))
    body = doc.find(W + "body")

    out = []
    for child in body:
        if child.tag == W + "p":
            stats["paras"] += 1
            stats["math"] += sum(1 for _ in child.iter(M + "oMath"))
            md = _para_md(child, rels, figmap, stats)
            if md:
                out.append(md)
        elif child.tag == W + "tbl":
            # 表格：先按"每行一列"兜底，避免直接丢掉内容
            for tr in child.findall(W + "tr"):
                cells = []
                for tc in tr.findall(W + "tc"):
                    cells.append("".join(t.text or "" for t in tc.iter(W + "t")).strip())
                if any(cells):
                    out.append("| " + " | ".join(cells) + " |")

    md = "\n".join(out)
    md = re.sub(r"\n{3,}", "\n\n", md).strip() + "\n"
    return {"markdown": md, "stats": stats}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("docx")
    ap.add_argument("--out", default="")
    ap.add_argument("--show", type=int, default=0, help="打印前 N 个公式，用来肉眼验收")
    args = ap.parse_args()

    r = docx_to_markdown(args.docx)
    print("[统计]", json.dumps(r["stats"], ensure_ascii=False))
    md = r["markdown"]
    print(f"[Markdown] {len(md)} 字符，{md.count(chr(10))} 行")
    if args.show:
        formulas = re.findall(r"\$\$?(.+?)\$\$?", md)
        for s in formulas[:args.show]:
            print("  $", s[:130])
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(md)
        print("[写出]", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())