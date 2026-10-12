#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从 content/ 手写层生成 data/terms.json 生成层。

铁律：`content/**` 是手写层（唯一真源），`data/*.json` 是生成层（可重新生成）。
本脚本只做一件事方向的搬运：content/ → data/terms.json。
**绝不反向写回 content/** —— 抽取器只能喂给人看、由人确认后手写进 content/。

用法：
    python scripts/build_terms.py              # 生成 data/terms.json
    python scripts/build_terms.py --dry-run    # 只体检，不写盘
    python scripts/build_terms.py --check      # 只校验（CI/闸门用），有任何问题 exit 1

卡片字段（对应「定义 + 通俗化解释」模型，见 GLOSSARY.md 名词解释条目）：
    id       tNN，稳定标识；figures.json 的 terms 关联、learn_recite.term_id 都指向它
    term     术语名
    en       英文名（可空）
    group    分组（可空，用于旧的分组筛选）
    part     A/B/C，由文件所在的章节目录与 frontmatter 决定
    chapter  所属讲义章（如「第1章 相机与图像基础」）；章节二/三 用 B/C
    section  所属小节标题（如「1.3 镜头参数」）
    def      ① 定义
    plain    ② 通俗化解释
    formula  ③ 公式（折叠区）
    code     ④ 代码落点（折叠区）
    quiz     ⑤ 自测（按钮，不是第五层卡片）
    prereq   前置术语 id 列表

**已废弃：`analogy`（类比）。** 它和「通俗化解释」语义重复，是上一版费曼五段卡让人
觉得「牵强」的原因。旧字段一律不再输出；`app/learn.py` 的四问映射已相应改为
q1→def、q4→plain。如果哪天要恢复类比，请连同 learn.py 的字段映射与 CORE 表一起复核。
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTENT = os.path.join(ROOT, "content")
OUT = os.path.join(ROOT, "data", "terms.json")

# 章节目录 → part。章节一 是讲义正文（含第1~4章），章节二/三 目前只有既有词条。
PART_BY_DIR = {"章节一": "A", "章节二": "B", "章节三": "C"}

# 讲义第N章 → chapter 字段
CHAPTER_FULL = {
    1: "第1章 相机与图像基础",
    2: "第2章 单目相机成像模型",
    3: "第3章 单目标定方法",
    4: "第4章 双目立体视觉",
}

# 卡片里允许出现的字段（其余一律报错，防止手滑写错字段名导致内容静默丢失）
FIELDS = ("en", "group", "定义", "通俗化解释", "公式", "代码落点", "自测", "prereq")
REQUIRED = ("定义", "通俗化解释")

TERM_RE = re.compile(r"^###[ \t]+(t\d+)[ \t]+(.+?)[ \t]*$")
SEC_RE = re.compile(r"^##[ \t]+(.+?)[ \t]*$")
SUB_RE = re.compile(r"^###[ \t]+(\d+\.\d+)[ \t]+")
FIELD_RE = re.compile(r"^([A-Za-z\u4e00-\u9fff]+)[ \t]*[:：][ \t]*(.*)$")


def read_front(text: str) -> tuple:
    """读出 `---` 之间的 key: value。不用 YAML —— 项目不许引新依赖、wheels/ 无 PyYAML。"""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    meta = {}
    for line in text[3:end].strip().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, text[end + 4:]


def strip_bullet(s: str) -> str:
    """`prereq: t19` 与 `prereq: [t19, t02]` 都吃。"""
    return s.strip().strip("[]").replace("'", "").replace('"', "")


def parse_file(path: str) -> tuple:
    """一个 content 文件 → (frontmatter, [卡片…], [问题…])。任何格式错误都进 problems。"""
    rel = os.path.relpath(path, ROOT)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    meta, body = read_front(text)
    cards, problems = [], []
    chapter = meta.get("chapter") or ""
    cur_sec = ""
    cur = None

    for raw in body.splitlines():
        m = TERM_RE.match(raw)
        if m:
            if cur:
                cards.append(cur)
            cur = {"id": m.group(1), "term": m.group(2).strip(), "section": cur_sec,
                   "_file": rel, "_line": cards and 0 or 0}
            continue
        if raw.startswith("###"):
            # `### 1.2 相机参数` 这类小节标题（不是卡片）
            sm = SUB_RE.match(raw)
            if sm:
                cur_sec = raw.lstrip("#").strip()
            continue
        m = SEC_RE.match(raw)
        if m:
            cur_sec = m.group(1).strip()
            continue
        if cur is not None:
            fm = FIELD_RE.match(raw)
            if fm:
                key, val = fm.group(1), fm.group(2).strip()
                if key not in FIELDS:
                    # 既不是已知字段、又长得像字段 —— 多半是写错了；正文段落不匹配 FIELD_RE
                    problems.append(f"{rel}:{cur['id']} 未知字段 `{key}`")
                    continue
                cur[key] = (cur.get(key, "") + " " + val).strip() if key in cur else val
                continue
            if raw.strip() and not raw.startswith("#") and not raw.startswith("---"):
                # 卡片下的自由说明段落：并进上一个出现的字段（通常是「自测」之后的补充）
                for k in ("自测", "代码落点", "通俗化解释", "定义"):
                    if k in cur:
                        cur[k] = (cur[k] + " " + raw.strip()).strip()
                        break
    if cur:
        cards.append(cur)
    return meta, cards, problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只体检，不写盘")
    ap.add_argument("--check", action="store_true", help="只校验，exit 1 表示不合格")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(CONTENT, "章节*", "*.md")))
    if not files:
        print(f"[错] content/ 下没有任何 章节*/*.md —— 生成层没有真源，拒绝写盘")
        return 1

    problems, cards, seen = [], [], {}
    for path in files:
        rel = os.path.relpath(path, ROOT)
        dirname = os.path.basename(os.path.dirname(path))
        part = PART_BY_DIR.get(dirname)
        if part is None:
            problems.append(f"{rel}: 目录名不在 {sorted(PART_BY_DIR)} 里，不知道该归到哪个 part")
            continue
        meta, items, probs = parse_file(path)
        problems += probs
        if not items:
            problems.append(f"{rel}: 一张卡片都没解析出来（字段名或标题写错了？）")

        # chapter 字段：章程一按 frontmatter 的 chapter 号映射成完整章名；B/C 用 frontmatter 原文
        ch = str(meta.get("chapter") or "").strip()
        if part == "A":
            try:
                chapter = CHAPTER_FULL[int(ch)]
            except (ValueError, KeyError):
                problems.append(f"{rel}: frontmatter 的 chapter=`{ch}` 不是 1~4")
                chapter = ch
        else:
            chapter = ch

        for c in items:
            for k in REQUIRED:
                v = (c.get(k) or "").strip()
                if not v:
                    problems.append(f"{rel}:{c['id']} `{c['term']}` 缺 `{k}`")
                elif len(v) < 8:
                    problems.append(f"{rel}:{c['id']} `{c['term']}` 的 `{k}` 只有 {len(v)} 字，像是占位")
            if c["id"] in seen:
                problems.append(f"{rel}:{c['id']} 与 {seen[c['id']]} 的 id 撞车")
            seen[c["id"]] = rel
            prereq = c.get("prereq") or ""
            cards.append({
                "id": c["id"], "term": c["term"], "en": (c.get("en") or "").strip(),
                "group": (c.get("group") or "").strip(), "part": part,
                "chapter": chapter, "section": c.get("section") or "",
                "def": (c.get("定义") or "").strip(),
                "plain": (c.get("通俗化解释") or "").strip(),
                "formula": (c.get("公式") or "").strip(),
                "code": (c.get("代码落点") or "").strip(),
                "quiz": (c.get("自测") or "").strip(),
                "prereq": [x.strip() for x in strip_bullet(prereq).split(",") if x.strip()],
            })

    # 交叉校验：prereq 指向的 id 必须存在（否则前端点不出来）
    ids = {c["id"] for c in cards}
    for c in cards:
        for p in c["prereq"]:
            if p not in ids:
                problems.append(f"{c['id']} 的 prereq 指向不存在的 {p}")

    cards.sort(key=lambda c: (c["part"], int(c["id"][1:])))
    by_part = {}
    for c in cards:
        by_part[c["part"]] = by_part.get(c["part"], 0) + 1

    print(f"[解析] {len(files)} 个手写文件 → {len(cards)} 张卡（A {by_part.get('A',0)} / "
          f"B {by_part.get('B',0)} / C {by_part.get('C',0)}）")
    print(f"[字段] def {sum(1 for c in cards if c['def'])} · plain {sum(1 for c in cards if c['plain'])} · "
          f"formula {sum(1 for c in cards if c['formula'])} · code {sum(1 for c in cards if c['code'])} · "
          f"quiz {sum(1 for c in cards if c['quiz'])}")
    if problems:
        print(f"[不合格] {len(problems)} 处：")
        for p in problems:
            print("  -", p)
        return 1
    if args.check:
        print("[校验] 通过")
        return 0

    payload = json.dumps(cards, ensure_ascii=False, indent=2) + "\n"
    if args.dry_run:
        print(f"[dry-run] 未写盘（{len(payload)} 字符）")
        return 0
    old = ""
    if os.path.exists(OUT):
        with open(OUT, encoding="utf-8") as f:
            old = f.read()
    if old == payload:
        print(f"[跳过] data/terms.json 无变化")
        return 0
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(payload)
    print(f"[写出] data/terms.json（{len(cards)} 张卡 / {len(payload)} 字符）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
