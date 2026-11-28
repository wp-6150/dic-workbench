#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把 content/讲义/ 的章节 HTML 片段装配成 data/handout.json（讲义页唯一数据源）。

真源 = content/讲义/_index.json + 各章 .html（由 scripts/convert_handout_html.py 从
01_讲义/机器视觉-相机标定与立体视觉-完善版讲义.html 切出来），手改正文只改 .html。

本脚本做四件事：
  1. 按 <h2 id="sec-…"> / <h3 id="sub-…"> 切节与子节，保留原始 HTML（公式是手搭的
     .fr/.num/.den 与 .mx 结构，转 markdown 会碎，所以正文一律原样保留）。
  2. 生成纯文本 text（去标签后压空白），供搜索与「名词卡挂节」用。
  3. 交叉引用落到锚点：§3.2 → #sec-3-2、图2.1 → #fig-2-1、L07 → #L07（线代篇）。
     只在文本节点里替换，不碰标签属性 —— 否则会把 href / class 改坏。
  4. 同时写 data/guide.json（旧 schema，chapters→books→sections），让
     scripts/check_content.py 的「section 必须命中一个小节」继续有效。

用法：
    .venv/Scripts/python.exe scripts/build_handout_content.py
    .venv/Scripts/python.exe scripts/build_handout_content.py --check   # 只校验不写盘
"""
from __future__ import annotations

import argparse
import datetime as _dt
import html as _html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTENT = os.path.join(ROOT, "content")
DATA = os.path.join(ROOT, "data")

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


def linkify(fragment: str, sec_ids: set, fig_ids: set, alg_ids: set,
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


def load_index(dirpath: str, key: str):
    path = os.path.join(dirpath, "_index.json")
    if not os.path.isfile(path):
        raise SystemExit("[缺失] %s" % path)
    with open(path, encoding="utf-8") as f:
        meta = json.load(f)
    items = meta.get(key) or meta.get("chapters") or meta.get("items") or []
    if not items:
        raise SystemExit("[坏] %s 里没有 %s 条目" % (path, key))
    return meta, items


def build_book(dirpath: str, meta_key: str, alg_ids: set, fig_ids: set, static_figs: set):
    meta, items = load_index(dirpath, meta_key)
    books, all_sec_ids, all_sub_ids, all_figs, missing_imgs = [], set(), set(), [], []
    hits_sum = {"sec": 0, "fig": 0, "alg": 0}
    dangling = {"sec": set(), "alg": set()}

    # 先把所有节的 id 收齐（交叉引用要能指向任意一章，包括后面的章）
    raw_files = []
    for it in items:
        path = os.path.join(dirpath, it["file"])
        if not os.path.isfile(path):
            raise SystemExit("[缺失] %s" % path)
        with open(path, encoding="utf-8") as f:
            raw = f.read()
        intro, secs = split_sections(raw)
        raw_files.append((it, intro, secs))
        for s in secs:
            all_sec_ids.add(s["id"])
            for sub in s["subs"]:
                all_sub_ids.add(sub["id"])

    for it, intro, secs in raw_files:
        sec_out = []
        # 章导语（第一个 h2 之前的正文）不能丢：第0章有 0.1/0.2 两个 h3 就落在导语区里，
        # 不生成这一节的话它们在页面上根本不出现（实测第0章只剩一节）。
        intro_text = strip_tags(linkify(intro, all_sec_ids, fig_ids, alg_ids, all_sub_ids)[0])
        if len(intro_text) > 40:
            # 导语里的图也要走同一套改写，否则会留下 assets/img/… 这种页面发不出去的路径
            # （实测：第0章与第4章的导语各有一张图是裂的）。
            intro_html = linkify(intro, all_sec_ids, fig_ids, alg_ids, all_sub_ids)[0]
            intro_html, intro_miss = fix_images(intro_html, static_figs)
            missing_imgs.extend(intro_miss)
            sec_out.append({
                "id": "intro-" + (it.get("id") or "ch"),
                "num": "", "title": "本章导语",
                "html": intro_html,
                "text": intro_text, "figures": figures_in(intro), "subs": [],
            })
        for s in secs:
            used = set()          # 一节之内每个线代术语只链第一次
            body, hits = linkify(s["html"], all_sec_ids, fig_ids, alg_ids, all_sub_ids, used)
            body, miss = fix_images(body, static_figs)
            missing_imgs.extend(miss)
            subs = []
            for sub in s["subs"]:
                sub_body, sub_hits = linkify(sub["html"], all_sec_ids, fig_ids, alg_ids, all_sub_ids, used)
                for k in hits_sum:
                    hits_sum[k] += sub_hits[k]
                dangling["sec"].update(sub_hits["dangling_sec"])
                dangling["alg"].update(sub_hits["dangling_alg"])
                subs.append({"id": sub["id"], "num": sub["num"], "title": sub["title"],
                             "html": sub_body, "text": strip_tags(sub_body)})
            for k in hits_sum:
                hits_sum[k] += hits[k]
            dangling["sec"].update(hits["dangling_sec"])
            dangling["alg"].update(hits["dangling_alg"])
            figs = figures_in(body)
            for fg in figs:
                fg["id"] = "fig-" + re.sub(r"[^\d.]", "", fg["label"]).replace(".", "-") if fg["label"] else ""
                all_figs.append(fg)
            sec_out.append({
                "id": s["id"], "num": s["num"], "title": s["title"], "html": body,
                "text": strip_tags(body), "figures": figs, "subs": subs,
            })
        books.append({
            "id": it.get("id") or it["file"], "order": it.get("order", 0), "no": it.get("no"),
            "kind": it.get("kind", "chapter"), "title": it["title"], "file": it["file"],
            # intro_html 不再单独存一份：导语已经作为「本章导语」那一节进了 sections，
            # 存两份就会出现「一份改写了一份没改写」的裂图（实测过）。
            "intro_text": strip_tags(intro), "sections": sec_out,
        })
    return {"meta": meta, "books": books, "hits": hits_sum,
            "dangling": {"sec": sorted(dangling["sec"]), "alg": sorted(dangling["alg"])},
            "missing_images": sorted(set(missing_imgs))}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只校验与打印统计，不写盘")
    ap.add_argument("--src", default="", help="讲义目录（默认 content/讲义，测试时指样例）")
    ap.add_argument("--out", default="", help="输出目录（默认 data/）")
    args = ap.parse_args()

    fig_dir = os.path.join(ROOT, "app", "static", "figures")
    static_figs = set(os.listdir(fig_dir)) if os.path.isdir(fig_dir) else set()

    # 线代篇 id（L01…L10）—— 讲义正文里的 L07 这类要被链到线代模块
    alg_dir = os.path.join(CONTENT, "线性代数")
    alg_ids = set()
    if os.path.isfile(os.path.join(alg_dir, "_index.json")):
        _, alg_items = load_index(alg_dir, "items")
        alg_ids = {it["id"] for it in alg_items}

    hd_dir = os.path.abspath(args.src) if args.src else os.path.join(CONTENT, "讲义")
    out_dir = os.path.abspath(args.out) if args.out else DATA
    # 先扫一遍所有图的 label，供 linkify 认锚点
    fig_ids = set()
    for name in sorted(os.listdir(hd_dir)) if os.path.isdir(hd_dir) else []:
        if name.endswith(".html"):
            with open(os.path.join(hd_dir, name), encoding="utf-8") as f:
                for fg in figures_in(f.read()):
                    num = re.sub(r"[^\d.]", "", fg["label"])
                    if num:
                        fig_ids.add("fig-" + num.replace(".", "-"))

    book = build_book(hd_dir, "chapters", alg_ids, fig_ids, static_figs)
    n_sec = sum(len(b["sections"]) for b in book["books"])
    n_sub = sum(len(s["subs"]) for b in book["books"] for s in b["sections"])
    chars = sum(len(s["text"]) for b in book["books"] for s in b["sections"])

    print("[讲义] %d 章 / %d 节 / %d 子节 / 正文 %d 字" % (len(book["books"]), n_sec, n_sub, chars))
    print("[交叉引用] §命中 %d · 图命中 %d · 线代命中 %d" % (
        book["hits"]["sec"], book["hits"]["fig"], book["hits"]["alg"]))
    if book["dangling"]["sec"]:
        print("[警示] 指向不存在小节的 § 引用：%s" % ", ".join(book["dangling"]["sec"][:10]))
    if book["dangling"]["alg"]:
        print("[警示] 指向不存在的线代篇：%s" % ", ".join(book["dangling"]["alg"][:10]))
    if book["missing_images"]:
        print("[缺图] %d 张图片文件不在 app/static/figures/ 下（讲义页会渲染占位）"
              % len(book["missing_images"]))

    # 线性代数：独立一册（用户要求「从讲义里独立出来，单独开设侧栏」）。
    # 结构复用同一套切片器：每个 L 篇 = 一本「书」，篇内 <h2> = 节。
    alg_payload = None
    if alg_ids:
        alg_book = build_book(alg_dir, "items", set(), fig_ids, static_figs)
        alg_payload = {
            "schema": "dic-workbench-algebra/1",
            "generated_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "book": alg_book["meta"].get("book", "线性代数工具箱"),
            "stats": {
                "chapters": len(alg_book["books"]),
                "sections": sum(len(b["sections"]) for b in alg_book["books"]),
                "chars": sum(len(s["text"]) for b in alg_book["books"] for s in b["sections"]),
            },
            "chapters": alg_book["books"],
        }
        print("[线代] %d 篇 / %d 节 / 正文 %d 字" % (
            alg_payload["stats"]["chapters"], alg_payload["stats"]["sections"],
            alg_payload["stats"]["chars"]))

    payload = {
        "schema": "dic-workbench-handout/2",
        "generated_at": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": book["meta"].get("source", ""),
        "stats": {"chapters": len(book["books"]), "sections": n_sec, "subs": n_sub, "chars": chars},
        "chapters": book["books"],
        "algebra_ids": sorted(alg_ids),
        "missing_images": book["missing_images"],
    }

    # 兼容层：data/guide.json 保持旧 schema（chapters → books → sections），
    # 让 scripts/check_content.py 的「section 必须命中一个小节」继续生效。
    guide = {
        "schema": "dic-workbench-guide/2",
        "generated_at": payload["generated_at"],
        "chapters": [{
            "id": "handout", "title": "讲义", "part": "A", "placeholder": "",
            "source": payload["source"],
            "books": [{
                "no": b["no"], "title": b["title"], "intro": b["intro_text"],
                "sections": [{
                    "id": s["id"], "num": s["num"], "title": s["title"],
                    "body": s["text"], "subs": [{"title": x["title"]} for x in s["subs"]],
                    "figures": len(s["figures"]),
                } for s in b["sections"]],
            } for b in book["books"]],
        }],
    }

    if args.check:
        print("[check] 不写盘")
        return 0 if n_sec else 1

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "handout.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(out_dir, "guide.json"), "w", encoding="utf-8") as f:
        json.dump(guide, f, ensure_ascii=False, separators=(",", ":"))
    if alg_payload:
        with open(os.path.join(out_dir, "algebra.json"), "w", encoding="utf-8") as f:
            json.dump(alg_payload, f, ensure_ascii=False, separators=(",", ":"))
    # 图注清单：**只增不删**。旧条目对应 app/static/figures 里真实存在的图，删掉会让
    # 「讲义配图」页与 check_content 的图注检查一起失效；新讲义缺图的条目记 missing=true
    # 补进去，页面据此渲染占位。
    fig_path = os.path.join(out_dir, "figures.json")
    figs = {"schema": 1, "items": []}
    if os.path.isfile(fig_path):
        try:
            with open(fig_path, encoding="utf-8") as f:
                figs = json.load(f)
        except Exception:
            pass
    have = {str(it.get("label") or "").strip() for it in figs.get("items") or []}
    added = 0
    for b in book["books"]:
        for s in b["sections"]:
            for fg in s["figures"]:
                label = (fg.get("label") or "").strip()
                if not label or label in have:
                    continue
                figs.setdefault("items", []).append({
                    "id": "gap-" + re.sub(r"[^0-9]+", "-", label).strip("-"),
                    "label": label, "caption": "", "file": "", "src": fg.get("src", ""),
                    "chapter": b.get("no"), "section": s.get("num"), "missing": True,
                })
                have.add(label)
                added += 1
    with open(fig_path, "w", encoding="utf-8") as f:
        json.dump(figs, f, ensure_ascii=False, separators=(",", ":"))
    if added:
        print("[图注] 新增 %d 条缺图记录到 data/figures.json（共 %d 条）"
              % (added, len(figs.get("items") or [])))

    print("[写盘] data/handout.json + data/guide.json" + (" + data/algebra.json" if alg_payload else ""))
    return 0 if n_sec else 1


if __name__ == "__main__":
    sys.exit(main())
