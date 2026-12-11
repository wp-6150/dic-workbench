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

from handout_text import (  # noqa: E402  纯文本处理放在旁边，主脚本只留装配流程
    ALG_TERMS, fix_images, figures_in, italic_vars, linkify, split_sections, strip_tags,
)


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
            intro_html = italic_vars(intro_html)
            missing_imgs.extend(intro_miss)
            sec_out.append({
                "id": "intro-" + (it.get("id") or "ch"),
                # 2026-11-30：原来拼成「章名 · 本章导语」，页面上章标题下面又重复一遍章名（评审 P1-5）
                "num": "", "title": "本章导语",
                "html": intro_html,
                "text": intro_text, "figures": figures_in(intro), "subs": [],
            })
        for s in secs:
            used = set()          # 一节之内每个线代术语只链第一次
            body, hits = linkify(s["html"], all_sec_ids, fig_ids, alg_ids, all_sub_ids, used)
            body, miss = fix_images(body, static_figs)
            body = italic_vars(body)
            missing_imgs.extend(miss)
            subs = []
            for sub in s["subs"]:
                sub_body, sub_hits = linkify(sub["html"], all_sec_ids, fig_ids, alg_ids, all_sub_ids, used)
                sub_body = italic_vars(sub_body)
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
            # 六分卷（2026-11-29）：一本书的六个分卷由 _index.json 的 volume 字段决定，
            # 前端目录树按它分组；缺省 text，老数据不会炸。
            "volume": it.get("volume", "text"),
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

    # 线代篇 id（L01…L08）—— 讲义正文里的 L07 这类要被链到线代模块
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

    # 2026-11-29 闸门：生成稿里不许出现嵌套锚点。自动交叉引用曾经钻进手写链接里，
    # 后果是 <a><a></a></a>（浏览器会把外层拆开，点哪儿都可能跳错）＋ 手写的
    # 「线代册 L02 →」被从中间切开、折行错乱。修在 handout_text.py，这里守住。
    _blob = json.dumps(payload, ensure_ascii=False)
    _nested = re.findall(r"<a\b[^>]*>(?:(?!</a>).){0,600}?<a\b", _blob, re.S)
    if _nested:
        print("[失败] 生成稿里有 %d 处嵌套 <a>，例如：%s" % (len(_nested), _nested[0][:90]))
        return 1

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
