#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""手写层 content/** 的格式闸 —— 解析失败必须大声报错，绝不静默返回空。

**为什么要有这个脚本（而不是只靠 build_terms.py / build_code_refs.py）：**
那两个脚本是**生成器**，它们的失败姿态是「产出少几张卡」，页面上看起来只是内容
变少、不会报错。这个闸把同一套解析规则再跑一遍，专门盯三件会静默出事的情况：

  1. frontmatter 解析不出来 → 整份文件的卡片全丢（最危险：页面上是空白，不报错）
  2. 卡片缺「定义」或「通俗化解释」→ 渲染出一张只有术语名的空壳卡
  3. 讲义正文里写了「图N.M」但 data/figures.json 里没有对应图注 → 图片位置缺口

第 1 条是这个脚本存在的首要理由。`build_*` 那一步如果 frontmatter 写坏，
`read_front()` 返回空 dict，`chapter`/`part` 悄悄变成默认值，卡片照样生成 ——
只有内容少了一半是看得出来的，而没人会去数。

检查项（R4-Q4 用户指定的三条 + 两条顺带）：
  A. 每个 content/*.md 的 frontmatter 都能解析，且必需键存在
  B. 每个术语卡的 `定义`/`通俗化解释` 都非空（且长度 ≥ 8 字，空壳卡不算数）
  C. 讲义正文里每个 `图N.M` 都能在 data/figures.json 里找到
  D. 每张卡片的 section 能挂到 data/guide.json 的小节上（挂不上 = 页面上看不见）
  E. 卡片 id 不重复（重复会让 learn_recite.term_id 指错卡）

用法：
    python scripts/check_content.py            # 全量体检，有问题 exit 1
    python scripts/check_content.py --quiet    # 只打印结论
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTENT = os.path.join(ROOT, "content")
DATA = os.path.join(ROOT, "data")

# 与 build_terms.py / build_code_refs.py 保持一致的解析规则。
# 故意**不复用**那两个脚本的函数：这是进程外的复核闸，如果直接 import 生成器的
# 正则，哪天生成器把某条规则删掉，闸门会跟着一起变、永远是绿的 —— 那就废了。
TERM_RE = re.compile(r"^###[ \t]+(t\d+)[ \t]+(.+?)[ \t]*$")
CARD_RE = re.compile(r"^##[ \t]+(.+?)[ \t]*$")
FIELD_RE = re.compile(r"^([A-Za-z\u4e00-\u9fff]+)[ \t]*[:：][ \t]*(.*)$")

# 正面模式：`图1.2` / `图 1.2`（讲义里两种都出现过）
FIG_REF_RE = re.compile(r"图\s*(\d+)\s*[.．]\s*(\d+)")

MIN_FIELD_CHARS = 8     # 「定义」「通俗化解释」短于这个长度就当空壳卡

HANDOUT_DIR = os.path.join(ROOT, "handouts")


def read_front(text: str):
    """`---` 之间的 key: value。**解析不出来就报错**，这是本脚本的头号职责。"""
    if not text.startswith("---"):
        return None, text          # None = 没有 frontmatter（与「有但解析失败」区分开）
    end = text.find("\n---", 3)
    if end < 0:
        return None, text          # 开了头却没有收尾 —— 也是坏
    meta = {}
    for line in text[3:end].splitlines():
        if not line.strip():
            continue
        if ":" not in line:
            return None, text      # 有一行不是 key: value —— frontmatter 坏了
        k, v = line.split(":", 1)
        meta[k.strip()] = v.strip()
    return meta, text[end + 4:]


def load_json(rel: str):
    p = os.path.join(DATA, rel)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def guide_sections() -> set:
    g = load_json("guide.json")
    if not g:
        return set()
    out = set()
    for ch in g.get("chapters") or []:
        for bk in ch.get("books") or []:
            for s in bk.get("sections") or []:
                t = (s.get("title") or "").strip()
                if t:
                    out.add(t)
    return out


def figure_labels() -> set:
    f = load_json("figures.json")
    if not f:
        return set()
    return {it.get("label") for it in (f.get("items") or []) if it.get("label")}


def parse_terms(path: str):
    """术语文件 → ([卡片…], [问题…])"""
    rel = os.path.relpath(path, ROOT)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    meta, body = read_front(text)
    cards, problems = [], []

    if meta is None:
        problems.append(f"{rel}: frontmatter 读不出来（开头不是 `---`，或中间有行不是 "
                        f"`key: value`，或忘了收尾的 `---`）—— **整份文件的卡片会全部丢失**")
        return [], problems
    if not meta.get("chapter"):
        problems.append(f"{rel}: frontmatter 缺 `chapter`（章节一 用 1~4，章节二/三 用 B/C）")

    cur_sec, cur = "", None
    for raw in body.splitlines():
        m = TERM_RE.match(raw)
        if m:
            if cur:
                cards.append(cur)
            cur = {"id": m.group(1), "term": m.group(2).strip(),
                   "section": cur_sec, "_file": rel}
            continue
        if raw.startswith("###"):
            continue                # `### 1.2 相机参数` 这类小节标题
        m = CARD_RE.match(raw)
        if m:
            cur_sec = m.group(1).strip()
            continue
        if cur is not None:
            fm = FIELD_RE.match(raw)
            if fm:
                key, val = fm.group(1), fm.group(2).strip()
                cur[key] = (cur.get(key, "") + " " + val).strip() if key in cur else val
            elif raw.strip():
                for k in ("公式", "代码落点", "通俗化解释", "定义", "自测"):
                    if k in cur:
                        cur[k] = (cur[k] + " " + raw.strip()).strip()
                        break
    if cur:
        cards.append(cur)

    if not cards:
        problems.append(f"{rel}: 一张卡片都没解析出来（`### tNN 术语名` 的标题写法写错了？）")
    return cards, problems


def parse_code_refs(path: str):
    """代码对照文件 → ([卡片…], [问题…])。字段名与术语卡不同。"""
    rel = os.path.relpath(path, ROOT)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    meta, body = read_front(text)
    cards, problems, cur = [], [], None
    if meta is None:
        problems.append(f"{rel}: frontmatter 读不出来 —— **整份文件的卡片会全部丢失**")

    for raw in body.splitlines():
        m = CARD_RE.match(raw)
        if m:
            if cur:
                cards.append(cur)
            cur = {"name": m.group(1).strip(), "_file": rel}
            continue
        if cur is None:
            continue
        fm = FIELD_RE.match(raw)
        if fm:
            key, val = fm.group(1), fm.group(2).strip()
            cur[key] = (cur.get(key, "") + " " + val).strip() if key in cur else val
        elif raw.strip():
            for k in ("代码", "公式", "作用", "数据文件", "出处"):
                if k in cur:
                    cur[k] = (cur[k] + " " + raw.strip()).strip()
                    break
    if cur:
        cards.append(cur)
    if not cards:
        problems.append(f"{rel}: 一张代码对照卡都没解析出来")
    return cards, problems


def check_handout(problems: list, notes: list) -> int:
    """讲义正文里的 `图N.M` 必须都能在 figures.json 里找到。"""
    labels = figure_labels()
    checked = 0
    for path in sorted(glob.glob(os.path.join(HANDOUT_DIR, "*", "*.md"))):
        rel = os.path.relpath(path, ROOT)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        meta, body = read_front(text)
        if meta is None:
            problems.append(f"{rel}: frontmatter 读不出来 —— 讲义页会是空的")
            continue
        for key in ("title", "part"):
            if not meta.get(key):
                problems.append(f"{rel}: frontmatter 缺 `{key}`（讲义页标题/部分筛选会不对）")
        refs = sorted({f"图{a}.{b}" for a, b in FIG_REF_RE.findall(body)})
        checked += len(refs)
        missing = [r for r in refs if r not in labels]
        if missing:
            problems.append(f"{rel}: 正文提到 {len(missing)} 个图注在 data/figures.json 里"
                            f"找不到：{', '.join(missing[:8])}"
                            + ("…" if len(missing) > 8 else ""))
        notes.append(f"{rel} 图注引用 {len(refs)} 个，全部命中")
    return checked


def main() -> int:
    ap = argparse.ArgumentParser(description="手写层 content/** 的格式闸")
    ap.add_argument("--quiet", action="store_true", help="只打印结论")
    args = ap.parse_args()

    if not os.path.isdir(CONTENT):
        print(f"[x] 找不到手写层目录：{CONTENT}")
        return 1

    problems, notes = [], []
    terms, refs = [], []

    # ---- A/B/E：术语卡 ----
    term_files = sorted(glob.glob(os.path.join(CONTENT, "章节*", "*.md")))
    for path in term_files:
        cards, probs = parse_terms(path)
        problems += probs
        terms += cards

    seen = {}
    for c in terms:
        tid = c["id"]
        if tid in seen:
            problems.append(f"{c['_file']}: 卡片 id `{tid}` 重复（{seen[tid]} 也用了）"
                            f"—— learn_recite.term_id 会指错卡")
        else:
            seen[tid] = c["_file"]
        for field in ("定义", "通俗化解释"):
            val = (c.get(field) or "").strip()
            if len(val) < MIN_FIELD_CHARS:
                problems.append(f"{c['_file']}:「{c.get('term') or tid}」的 `{field}` "
                                f"{'是空的' if not val else f'只有 {len(val)} 字（<{MIN_FIELD_CHARS}）'}"
                                f" —— 会渲染成空壳卡")

    # ---- 代码对照卡 ----
    for path in sorted(glob.glob(os.path.join(CONTENT, "代码对照", "*.md"))):
        cards, probs = parse_code_refs(path)
        problems += probs
        refs += cards
    for c in refs:
        for field in ("函数", "作用", "数据文件"):
            if len((c.get(field) or "").strip()) < 2:
                problems.append(f"{c['_file']}:「{c.get('name')}」缺 `{field}`")

    # ---- D：挂在讲义目录树下的卡片，section 必须逐字命中一个小节 ----
    # 只排除章节二/三：它们没有讲义（老师尚未发布），`section` 是旧的分组轴
    # （匹配基础 / 力学基础 / 相关函数 …），只用于 B2/C2 名词页的分组筛选，
    # 不挂在任何小节下 —— 拿 guide 的 25 个小节去套它们必然全错。
    #
    # 注意不能写成「只查章节一」：content/代码对照/ 不在章节一目录下，
    # 但它的 13 张卡**确实**挂在 1.6/2.7/3.5/4.7 四个小节上，必须一起查。
    # （这个错犯过一次：漏查导致坏 section 静默通过。）
    secs = guide_sections()
    if not secs:
        notes.append("data/guide.json 不在或没有小节 —— 跳过 section 挂靠检查"
                     "（先跑 scripts/build_handout_content.py）")
    else:
        for c in terms + refs:
            f = c.get("_file", "")
            if "章节二" in f or "章节三" in f:
                continue
            name = c.get("term") or c.get("name") or c.get("id")
            sec = (c.get("section") or "").strip()
            if not sec:
                problems.append(f"{c['_file']}:「{name}」没有 section"
                                f"（应当写在 `## N.N 小节名` 下）")
                continue
            if sec not in secs:
                problems.append(f"{c['_file']}:「{name}」的 section `{sec}` 对不上"
                                f" data/guide.json 里的任何小节 —— 页面上会静默挂不上")

    # ---- C：讲义图注 ----
    fig_n = check_handout(problems, notes)

    if not args.quiet:
        print(f"[手写层] {len(term_files)} 个术语文件 → {len(terms)} 张卡"
              f"（A {sum(1 for c in terms if c['_file'].find('章节一') >= 0)}"
              f" · B {sum(1 for c in terms if c['_file'].find('章节二') >= 0)}"
              f" · C {sum(1 for c in terms if c['_file'].find('章节三') >= 0)}）"
              f" + {len(refs)} 张代码对照卡")
        print(f"[必填] 定义/通俗化解释 齐全："
              f"{sum(1 for c in terms if len((c.get('定义') or '').strip()) >= MIN_FIELD_CHARS and len((c.get('通俗化解释') or '').strip()) >= MIN_FIELD_CHARS)}/{len(terms)}")
        print(f"[图注] 讲义小节里引用 {fig_n} 个 `图N.M`，figures.json 共 {len(figure_labels())} 个图注")
        if secs:
            print(f"[挂靠] 可挂靠小节 {len(secs)} 个")
        for n in notes:
            print(f"  · {n}")

    if problems:
        print(f"\n[不合格] {len(problems)} 处：")
        for p in problems:
            print("  -", p)
        return 1
    print("\n[通过] 手写层格式完好")
    return 0


if __name__ == "__main__":
    sys.exit(main())
