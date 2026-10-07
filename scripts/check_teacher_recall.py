#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""teacher.py 抽取召回率 · 在**真实讲义**上算（P3-1）

为什么不能再用 `check_teacher.py` 那份 SAMPLE
--------------------------------------------
`scripts/check_teacher.py` 里手写了一段三小节的讲义当输入，断言"子集 / 形函数 / IC-GN"
三个词必须抽到。那份 SAMPLE 是**照着引擎的规则写的** —— 它证明的是"引擎对这段文本有效"，
证明不了"引擎在真实讲义上不漏术语"。真实讲义里会有：几十层标题、中英混排、
编号从 1 到 4 章、出现「小结 / 练习 / 参考文献」这类不是术语的标题、
以及一大片把规则撞出边界的怪标题。

真值从哪来（这条是本轮的**关键判断**）
--------------------------------------
**不另写一份"标准答案清单"** —— 那就要人把几十个术语手抄一遍，抄完还得维护。
真值直接借引擎自己在用的那条最可信的规则：**「`## 术语名` 形式的节标题就是术语」**。
它的可信度来自两点：① 标题是作者亲手写的小节名；② 引擎自己给标题型候选的权重最高（score=4）。
于是"召回率"有了一个干净的定义：

    召回率 = （被抽成卡片的标题） / （标题里**看起来是术语**的那些）

分母里把 STOPWORDS / BAD_CHARS 挡掉的标题剔掉（"小结""练习"本就不是术语），
**但每一个被剔掉的都会连原因一起列出来**，好让人复核规则有没有误杀。

输入
----
    --handout <文件>   一份 .md / .txt / .docx（.docx 走 app/docx_ingest 转换）
    什么都不给        读 `--db`（默认真 `dic.db`）里 handout 表的全部正文
                      —— 那是**生产路径**：老师在讲课台导入的讲义就落在那儿

用法
----
    .\\.venv\\Scripts\\python.exe scripts\\check_teacher_recall.py --handout 讲义.md
    .\\.venv\\Scripts\\python.exe scripts\\check_teacher_recall.py            # 读 dic.db

退出码：0 有可测讲义、召回率达标、且噪声里无句子碎片
       1 有漏抽 / 噪声里有句子碎片（半句话被当成术语）
       2 没找到可测的讲义（环境不满足）。
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
import teacher as T  # noqa: E402

# 召回率下限。定 0.9 而不是 1.0：真实讲义里确实会有"标题不是术语"的边角
# （比如「3.1 引言」「附录 A」），而"看起来是术语"这条筛子已经把它们剔出分母。
RECALL_FLOOR = 0.9

# 噪声里要分两种，否则 44% 这个数读不出含义：是**垃圾**，还是**老师要审的草稿**？
#   · 句子碎片 = 引擎从半句话里啃出来的（"是主点""以齐次坐标""上述模型"）→ 引擎的锅，必须是 0
#   · 待审草稿 = 像术语的名词短语，只是没被写成节标题（"景深""极点""视野"）→ 本来就是老师要审的
# 这条判据**故意在脚本里独立写一份**（不复用 teacher 的常量、不 import）：
# 它是"进程外的复核闸"——引擎的规则哪天松回去了，这里会自己红，不会跟着一起变绿。
FRAGMENT_CHARS = set('就也都很太更再又还只才其将把被使让为于而且并则但因所从到之来过'
                     '做得起着呢吗吧啊呀可用须应必带取得以是由及或和')
FRAGMENT_PARTS = ('上述', '上式', '下图', '下面', '上面', '以下', '分别', '通常', '单位',
                  '本质', '思路', '假设', '阶段', '情况', '过程', '方面', '时候',
                  '作为', '进行', '表示', '具有', '存在', '使用', '采用', '通过')


def looks_like_fragment(t: str) -> bool:
    """半句话（而不是名词短语）的样子。供人复核 —— 判断依据写在上面，可逐条对。"""
    return any(c in FRAGMENT_CHARS for c in t) or any(p in t for p in FRAGMENT_PARTS)


def why_rejected(t: str) -> str:
    """标题为什么没被当成术语 —— 逐条复刻 `teacher._is_term` 的判据，好让人复核。"""
    if not t:
        return "空标题"
    if not (T.MIN_TERM <= len(t) <= T.MAX_TERM):
        return f"长度 {len(t)} 不在 [{T.MIN_TERM}, {T.MAX_TERM}]"
    if t in T.STOPWORDS:
        return "命中停用词（小结 / 练习 这类）"
    bad = [c for c in t if c in T.BAD_CHARS]
    if bad:
        return f"含禁用字符 {'、'.join(bad)}"
    if t.startswith(T.BAD_HEADS):
        return "以虚词/代词开头"
    if t.endswith(T.BAD_TAILS):
        return "以动词/助词结尾"
    if re.fullmatch(r"[\d.\-]+", t):
        return "纯数字"
    if not re.search(r"[\u4e00-\u9fff]", t) and \
            not re.fullmatch(r"[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*", t):
        return "纯英文且不是全大写缩写"
    return ""          # 空串 = 通过


def load_handout(args) -> tuple[str, str]:
    """返回 (正文, 出处)。读不到就返回 ('', 原因)。"""
    if args.handout:
        p = args.handout
        if not os.path.isfile(p):
            return "", f"文件不存在：{p}"
        if p.lower().endswith(".docx"):
            import docx_ingest
            md = docx_ingest.docx_to_markdown(p)
            return md.get("markdown", ""), f"{p}（.docx → Markdown）"
        with open(p, encoding="utf-8") as f:
            return f.read(), p
    db = args.db or os.path.join(ROOT, "dic.db")
    if not os.path.isfile(db):
        return "", f"没有讲义文件，也没有记录库：{db}"
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = list(conn.execute("SELECT id,title,part,body FROM handout ORDER BY seq"))
    except sqlite3.OperationalError as e:
        return "", f"读 {db} 的 handout 表失败：{e}"
    finally:
        conn.close()
    if not rows:
        return "", (f"记录库 {db} 里 handout 表是空的 —— 真实的讲义正文没留下来。\n"
                    "      （讲课台导入过的讲义只活在当时的那个库里；本项要重测，"
                    "请把讲义 .docx 再导入一次，或用 --handout 指一份 .md/.docx）")
    body = "\n\n".join(f"# {r[1]}\n\n{r[3]}" for r in rows)
    return body, f"{db} 的 handout 表（{len(rows)} 份）"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--handout", default="", help="一份 .md / .txt / .docx")
    ap.add_argument("--db", default="", help="记录库路径（默认项目根的 dic.db）")
    ap.add_argument("--part", default="A")
    ap.add_argument("--json-out", default="")
    args = ap.parse_args()

    text, src = load_handout(args)
    if not text.strip():
        print("[环境] 没有可测的真实讲义。")
        print("       " + src)
        return 2

    print(f"[输入] {src}")
    a = T.analyze(text)
    print(f"       {a['chars']} 字 / {a['sections']} 段 → 候选 {a['count']} 条"
          f"（高 {a['high']} · 中 {a['mid']} · 低 {a['low']}）")

    cards = T.generate(text, part=args.part, handout_id="ho-recall")
    got = {c["term"] for c in cards}

    # ---- 真值：节标题里"看起来是术语"的那些
    sections = T._split_sections(text)
    titles = [s["title"] for s in sections if s["title"]]
    truth, dropped = [], []
    for t in dict.fromkeys(titles):                    # 去重但保序
        (dropped if why_rejected(t) else truth).append(t)

    hit = [t for t in truth if t in got]
    miss = [t for t in truth if t not in got]
    recall = len(hit) / len(truth) if truth else 0.0

    print(f"\n[真值] 节标题 {len(titles)} 个 → 像术语的 {len(truth)} 个，"
          f"被规则剔掉 {len(dropped)} 个")
    for t in dropped[:20]:
        print(f"       · 剔掉「{t}」：{why_rejected(t)}")
    if len(dropped) > 20:
        print(f"       · …… 另有 {len(dropped) - 20} 个")

    print(f"\n[召回] {len(hit)}/{len(truth)} = {recall:.1%}（下限 {RECALL_FLOOR:.0%}）")
    if miss:
        print("       漏抽：")
        for t in miss:
            print(f"       × 「{t}」—— 规则判它通过，却没进卡片（真 bug）")
    else:
        print("       没有漏抽")

    # ---- 噪声：抽出来了、但既不是节标题、也不是**加粗**/「引号」/【方头】的候选
    marked = set()
    for m in T.MARK_RE.finditer(text):
        marked.add(T._clean_term(m.group("t") or m.group("q") or m.group("b")))
    noise = [c["term"] for c in cards
             if c["term"] not in set(titles) and c["term"] not in marked]
    print(f"\n[噪声] 候选 {len(cards)} 条里，无标题/标记支撑的 {len(noise)} 条"
          f"（占比 {len(noise) / max(1, len(cards)):.0%}）")
    frag = [t for t in noise if looks_like_fragment(t)]
    draft = [t for t in noise if not looks_like_fragment(t)]
    print(f"       拆开看：句子碎片 **{len(frag)} 条**（引擎的锅，目标 0）"
          f" / 待审名词短语 {len(draft)} 条（老师一键丢，本来就是草稿）")
    if frag:
        print("       × 句子碎片（不该出现，要回去收规则）：")
        for t in frag:
            print(f"         - {t}")
    if draft:
        print("       · 待审名词短语（像术语，只是没写成节标题）：")
        for t in draft:
            print(f"         - {t}")

    # ---- 在真值术语上，五段的覆盖情况（这才是老师真正要审的）
    byterm = {c["term"]: c for c in cards}
    full = [t for t in truth if t in byterm and byterm[t]["coverage"] == 5]
    print(f"\n[覆盖] 真值术语里五段全满的 {len(full)}/{len(truth)}；"
          f"平均覆盖 {sum(byterm[t]['coverage'] for t in truth if t in byterm) / max(1, len(hit)):.2f}/5")

    if args.json_out:
        import json
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"source": src, "titles": titles, "truth": truth,
                       "hit": hit, "miss": miss, "noise": noise,
                       "noise_fragment": frag, "noise_draft": draft,
                       "recall": recall, "analyze": a}, f, ensure_ascii=False, indent=2)
        print(f"\n[写出] {args.json_out}")

    if recall < RECALL_FLOOR:
        print(f"\n[FAIL] 召回率 {recall:.1%} < 下限 {RECALL_FLOOR:.0%}")
        return 1
    if frag:
        print(f"\n[FAIL] 噪声里有 {len(frag)} 条句子碎片（半句话被当成术语）—— 规则又要收了")
        return 1
    print(f"\n[PASS] 召回率达标，且噪声里没有句子碎片（残留 {len(draft)} 条都是待审名词短语）")
    return 0


if __name__ == "__main__":
    sys.exit(main())