#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从 content/代码对照/ 手写层生成 data/code_refs.json 生成层。

铁律：`content/**` 是手写层（唯一真源），`data/*.json` 是生成层（可重新生成）。
本脚本只做一个方向的搬运：content/代码对照/ → data/code_refs.json。
**绝不反向写回 content/**。

这里的「代码对照卡」回答四个问题（用户 m00663 明确只要这一种形态，不要代码截图、
不要逐行高亮、不要 canvas 动画）：
    函数 → 作用 → 对应公式 → 对应数据文件

卡片格式（Markdown，每张卡一个 `## 名称` 段，字段是行式 `key: value`）：

    ## 内参矩阵 K

    section: 1.6 DuoDIC 代码对照
    函数: CameraParameters1.IntrinsicMatrix
    作用: …
    公式: $K=\\begin{bmatrix}…\\end{bmatrix}$
    数据文件: calibrationSession_P1.mat
    代码: K1 = sp.Intrinsics.K;
    出处: §1.6.1 内参矩阵 K（Intrinsic Matrix）

`section` 必须与 `data/guide.json` 里的小节标题逐字相同 —— 毕业设计指导页靠它把卡片
挂到对应小节下面。写错会静默挂不上，所以这里当硬约束校验。

用法：
    python scripts/build_code_refs.py            # 生成 data/code_refs.json
    python scripts/build_code_refs.py --dry-run  # 只体检，不写盘
    python scripts/build_code_refs.py --check    # 只校验，exit 1 表示不合格
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTENT = os.path.join(ROOT, "content", "代码对照")
OUT = os.path.join(ROOT, "data", "code_refs.json")
GUIDE = os.path.join(ROOT, "data", "guide.json")

CARD_RE = re.compile(r"^##[ \t]+(.+?)[ \t]*$")
FIELD_RE = re.compile(r"^([A-Za-z\u4e00-\u9fff]+)[ \t]*[:：][ \t]*(.*)$")

# 允许出现的字段；其余一律报错，防止手滑写错字段名导致内容静默丢失
FIELDS = ("section", "函数", "作用", "公式", "数据文件", "代码", "出处")
REQUIRED = ("section", "函数", "作用", "数据文件")


def read_front(text: str):
    """读出 `---` 之间的 key: value。不用 YAML —— 项目不引新依赖。"""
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


def guide_sections() -> set:
    """可挂靠的小节标题集合。guide.json 不在就返回空集，由调用方决定是否报错。"""
    if not os.path.exists(GUIDE):
        return set()
    with open(GUIDE, encoding="utf-8") as f:
        g = json.load(f)
    out = set()
    for ch in g.get("chapters") or []:
        for bk in ch.get("books") or []:
            for s in bk.get("sections") or []:
                t = (s.get("title") or "").strip()
                if t:
                    out.add(t)
    return out


def parse_file(path: str):
    """一个 content 文件 → ([卡片…], [问题…])。任何格式错误都进 problems。"""
    rel = os.path.relpath(path, ROOT)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    _meta, body = read_front(text)
    cards, problems, cur = [], [], None

    for raw in body.splitlines():
        m = CARD_RE.match(raw)
        if m:
            if cur:
                cards.append(cur)
            cur = {"name": m.group(1).strip(), "_file": rel}
            continue
        if cur is None:
            continue                    # 卡片之前的自由说明段落
        fm = FIELD_RE.match(raw)
        if fm:
            key, val = fm.group(1), fm.group(2).strip()
            if key not in FIELDS:
                problems.append(f"{rel}:「{cur['name']}」未知字段 `{key}`")
                continue
            cur[key] = (cur.get(key, "") + " " + val).strip() if key in cur else val
            continue
        if raw.strip():
            # 多行字段（公式常换行）并进上一个出现的字段
            for k in ("代码", "公式", "作用", "数据文件", "出处"):
                if k in cur:
                    cur[k] = (cur[k] + " " + raw.strip()).strip()
                    break
    if cur:
        cards.append(cur)
    return cards, problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="只体检，不写盘")
    ap.add_argument("--check", action="store_true", help="只校验，exit 1 表示不合格")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(CONTENT, "*.md")))
    if not files:
        print("[错] content/代码对照/ 下没有 .md —— 生成层没有真源，拒绝写盘")
        return 1

    known = guide_sections()
    if not known:
        print("[错] data/guide.json 读不出来或没有小节 —— 先跑 scripts/build_handout_content.py")
        return 1

    problems, out, seen = [], [], {}
    for path in files:
        cards, probs = parse_file(path)
        problems += probs
        if not cards:
            problems.append(f"{os.path.relpath(path, ROOT)}: 一张卡都没解析出来（标题写成 `## 名称` 了吗）")
        for c in cards:
            name = c["name"]
            for k in REQUIRED:
                if not (c.get(k) or "").strip():
                    problems.append(f"{c['_file']}:「{name}」缺 `{k}`")
            sec = (c.get("section") or "").strip()
            if sec and sec not in known:
                problems.append(f"{c['_file']}:「{name}」的 section=`{sec}` 在讲义目录里找不到"
                                f"（必须与 build_handout_content.py 装配出的小节标题逐字相同）")
            if name in seen:
                problems.append(f"{c['_file']}:「{name}」与 {seen[name]} 的卡片重名")
            seen[name] = c["_file"]
            out.append({
                "name": name,
                "section": sec,
                "func": (c.get("函数") or "").strip(),
                "what": (c.get("作用") or "").strip(),
                "formula": (c.get("公式") or "").strip(),
                "file": (c.get("数据文件") or "").strip(),
                "code": (c.get("代码") or "").strip(),
                "src": (c.get("出处") or "").strip(),
            })

    if problems:
        print(f"[不合格] {len(problems)} 处：")
        for p in problems:
            print("  -", p)
        return 1

    payload = {
        "schema": 1,
        "note": "代码对照卡：函数 → 作用 → 对应公式 → 对应数据文件。手写层在 content/代码对照/，"
                "本文件由 scripts/build_code_refs.py 生成，不要手改。",
        "count": len(out),
        "items": out,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    print(f"[解析] {len(files)} 个手写文件 → {len(out)} 张代码对照卡")
    if args.check:
        print("[check] 通过")
        return 0
    if args.dry_run:
        print(f"[dry-run] 未写盘（{len(text)} 字符）")
        return 0
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(text + "\n")
    print(f"[写出] {os.path.relpath(OUT, ROOT)}（{len(text)} 字符）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
