#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""teacher.py 抽取召回率 · 在**真实讲义**上算（P3-1 / R3-Q1 修订）

为什么不能再用 `check_teacher.py` 那份 SAMPLE
--------------------------------------------
`scripts/check_teacher.py` 里手写了一段三小节的讲义当输入，断言"子集 / 形函数 / IC-GN"
三个词必须抽到。那份 SAMPLE 是**照着引擎的规则写的** —— 它证明的是"引擎对这段文本有效"，
证明不了"引擎在真实讲义上不漏术语"。真实讲义里会有：几十层标题、中英混排、
编号从 1 到 4 章、出现「小结 / 练习 / 参考文献」这类不是术语的标题、
以及一大片把规则撞出边界的怪标题。

真值从哪来（R3-Q1 修订了这条**关键判断**）
----------------------------------------
上一版把**「`## 术语名` 形式的节标题就是术语」当成真值**，理由是"标题是作者亲手写的
小节名"。**这条是错的**，实测代价：真实讲义的 48 个标题绝大多数是章/节名
（`相机构造与成像过程`、`单目相机成像模型`、`参考资料`），引擎照此产出 25 张卡里
14 张是标题原样复读、11 张 `def` 只是把术语名抄回去 —— 召回率看着漂亮，卡片没法用。

真值改成**讲义自己明确定义的词**：`X：Y` 冒号式 + `X（英文）` 括注式。
实测真实讲义：冒号式 112 处 / 105 个不同名字，括注式 22 处，而 `是指` 只 3 次、
`称为` 4 次、**`定义为` 0 次** —— 前两种才是这本讲义下定义的方式。

    召回率 = （被抽成卡片的**定义词**）/ （讲义里明确定义过的**定义词**）

节标题**降级为候选**：它仍然是有价值的线索（作者亲手写的小节名），但不再是真值，
所以单独报一个「标题覆盖率」供人参考，**不参与 PASS/FAIL**。
每个被剔掉的定义词都会连原因一起列出来，好让人复核规则有没有误杀。

输入
----
    --handout <文件>   一份 .md / .txt / .docx（.docx 走 app/docx_ingest 转换）
    什么都不给        读 `--db`（默认真 `dic.db`）里 handout 表的全部正文
                      —— 那是**生产路径**：老师在讲课台导入的讲义就落在那儿

用法
----
    .\\.venv\\Scripts\\python.exe scripts\\check_teacher_recall.py --handout 讲义.md
    .\\.venv\\Scripts\\python.exe scripts\\check_teacher_recall.py            # 读 dic.db

退出码：0 有可测讲义、定义词召回率达标、且噪声里无句子碎片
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

# 召回率下限。定 0.9 而不是 1.0：真实讲义里确实会有"定义句被别的东西截断"的边角
# （比如冒号后面接的是公式而不是文字），而"看起来是术语"这条筛子已经把它们剔出分母。
RECALL_FLOOR = 0.9

# 噪声里要分两种，否则 44% 这个数读不出含义：是**垃圾**，还是**老师要审的草稿**？
#   · 句子碎片 = 引擎从半句话里啃出来的（"是主点""以齐次坐标""上述模型"）→ 引擎的锅，必须是 0
#   · 待审草稿 = 像术语的名词短语，只是没被写成节标题（"景深""极点""视野"）→ 本来就是老师要审的
# 这条判据**故意在脚本里独立写一份**（不复用 teacher 的常量、不 import）：
# 它是"进程外的复核闸"——引擎的规则哪天松回去了，这里会自己红，不会跟着一起变绿。
FRAGMENT_CHARS = set('就也都很太更再又还只才其将把被使让为于而且并则但因所从到之来过'
                     '做得起着呢吗吧啊呀可须必带取得以是由及或和')
FRAGMENT_PARTS = ('上述', '上式', '下图', '下面', '上面', '以下', '分别', '通常', '单位',
                  '本质', '思路', '假设', '阶段', '情况', '过程', '方面', '时候',
                  '作为', '进行', '表示', '具有', '存在', '使用', '采用', '通过')

# 真值里还要再挡一层：冒号式和括注式**会把半句话也抓进来**。
# 实测 178 个原始命中里，像术语的只有 47 个 —— 其余是
#   「相机主要由以下几部分组成：…」「代入投影关系：…」「第二步：…」「注意：…」
# 这类句子主语或步骤指针。它们是**真值规则的噪声**，不是引擎漏抽；
# 不挡掉就会把召回率稀释成 54.6%（虚低），闸门从此不可信。
# 判据独立写一份（理由同 FRAGMENT_*）：这是进程外的复核闸。
CLAUSE_CHARS = set('了就也很太更再又还只才将把被使让于而且并则因所从到之来过'
                   '做得着起要须必求致令可')
CLAUSE_PARTS = ('主要', '分为', '有以下', '如下', '包括', '例如', '注意', '备注',
                '可得', '改写', '代入', '使得', '使用', '提取', '上述', '具体',
                '是指', '指的是', '由上述', '可以通过', '需要', '对应', '表示',
                '意味着', '称作', '称为', '叫做', '等价于', '满足', '可知',
                '如下所示', '这几')
# 元词：讲义里带冒号但纯属排版小标题（「备注：」「数据来源：」）
META_WORDS = {'备注', '注意', '数学上', '数据来源', '输入', '输出', '前提', '算法',
              '理论基础', '收敛', '校正后', '实际镜头', '上式', '下式',
              '怎么获取', '如何获取'}
# 步骤指针：「第二步：」「第三步：」
ORDINAL_RE = re.compile(r'^第[一二三四五六七八九十百\d]+[步个种章节部分条点]$')

# 真值还要再挡一层**结构噪声** —— 冒号式/括注式会把这些抓进来，但它们不是术语：
#   · 动宾式：「定义残差向量：」「定义本质矩阵（Essential Matrix）」——「定义」是动词
#   · 连词开头：「或归一化互相关（NCC）：」——上一行换行过来的第二选择项
#   · MATLAB 注释：「% 重建阶段评估（STEP3）」
#   · 括注内补语：「像素密度（单位：像素/毫米）」—— 定义词其实是外面的「像素密度」
# 这些**不挡掉，闸门就会指责引擎漏抽一个根本不存在的术语**。
STRUCT_HEADS = ('定义', '称为', '叫做', '又称', '表示', '意味', '包括')
CONJ_HEADS = ('或', '和', '与', '及', '以及', '然后', '因此', '所以', '但是',
              '同时', '此外', '另外')


def looks_like_fragment(t: str) -> bool:
    """半句话（而不是名词短语）的样子。供人复核 —— 判断依据写在上面，可逐条对。"""
    return any(c in FRAGMENT_CHARS for c in t) or any(p in t for p in FRAGMENT_PARTS)


def looks_like_clause(t: str) -> bool:
    """定义词候选里，明显是**句子/步骤/排版小标题**而不是术语的。

    与 looks_like_fragment 分开：那个用于判「噪声候选」，这个用于**收紧真值**。
    两件事的宽严不同 —— 宁可在真值上严一点（少算几个词），也不要把
    「代入投影关系」当真值，然后指责引擎漏抽它。

    **只用词表、不用单字黑名单**：单字版（「分 / 应 / 为 / 是 / 上 / 下」）会误杀
    真术语「芯片分辨率 / 主应变 / 平面单应性 / 位移与应变」（实测误杀 7 条），
    闸门就会红在一个它自己判定错误的条目上。
    """
    if t in META_WORDS or ORDINAL_RE.match(t):
        return True
    if t.startswith('的') or t.endswith('的'):
        return True
    return any(c in CLAUSE_CHARS for c in t) or any(p in t for p in CLAUSE_PARTS)


def looks_like_struct_noise(t: str, text: str) -> str:
    """结构噪声：定义词位置对，但词本身不是术语。返回原因，空串 = 放行。

    三类动宾/连词/注释（判据与理由见 STRUCT_HEADS / CONJ_HEADS 的注释）。
    """
    if t.startswith(STRUCT_HEADS):
        return "动宾式（「定义」是动词）"
    if t.startswith(CONJ_HEADS):
        return "以连词开头（换行接过来的第二选择项）"
    for rx, kind in ((DEF_PAREN_RE, "PAREN"), (DEF_COLON_RE, "COLON")):
        for m in rx.finditer(text):
            if m.group("t") != t:
                continue
            line_start = text.rfind("\n", 0, m.start()) + 1
            if text[line_start:m.start()].lstrip().startswith("%"):
                return "MATLAB 注释"
            if kind == "COLON" and \
                    text[max(0, m.start() - 3):m.start()].rstrip().endswith(("（", "(")):
                return "括注内补语（定义词是括号外那个）"
            break
    return ""


def why_rejected(t: str) -> str:
    """定义词为什么没被当成术语 —— 逐条复刻 `teacher._is_term` 的判据，好让人复核。"""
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


# ---------------------------------------------------------------------------
# 定义词真值：**故意在脚本里独立写一份**（不复用 teacher.DEF_PATTERNS）
# ---------------------------------------------------------------------------
# 理由与 FRAGMENT_CHARS 一样：这是"进程外的复核闸"。如果直接 import 引擎的正则，
# 那么哪天引擎把冒号式从 DEF_PATTERNS 里删掉，召回率会**跟着一起变**、永远是 100%，
# 这个脚本就废了。独立写一份，引擎收窄规则时这里会自己红。
#
# 只认两种写法 —— 它们是实测里这本讲义真正用来下定义的方式：
#   ① `焦距：镜头中心到成像平面的距离`（冒号式，真实讲义 112 处 / 105 个名字）
#   ② `景深（Depth of View）`（括注英文式，22 处）
# 不认 `X 是 Y`：中文讲义里 "X 是 Y" 绝大多数是陈述句而不是定义句，噪音太大。
DEF_COLON_RE = re.compile(
    r'(?P<t>[\u4e00-\u9fffA-Za-z0-9\-]{2,24}?)\s*[：:]\s*(?P<d>[^。；\n]{4,220})')
DEF_PAREN_RE = re.compile(r'(?P<t>[\u4e00-\u9fffA-Za-z0-9\-]{2,24})\s*[（(][A-Za-z]')


def strip_frontmatter(text: str) -> str:
    """剥掉讲义 markdown 开头的 YAML frontmatter。

    不剥会怎样：build_handout.py 写出的文件头 11 行是
    `title: …` `source_sha256: …` `generated_at: …`，冒号式正则会**整段吃进去**，
    于是 `title`/`source`/`paras` 全成了"定义词"（实测多出 70 个假命中）。
    """
    if not text.startswith("---"):
        return text
    i = text.find("\n---", 3)
    return text[i + 4:] if i >= 0 else text


def defined_terms(text: str) -> list:
    """讲义明确定义过的词，去重保序。"""
    out = []
    for rx in (DEF_COLON_RE, DEF_PAREN_RE):
        for m in rx.finditer(text):
            t = (m.group("t") or "").strip()
            if t and t not in out:
                out.append(t)
    return out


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

    # ---- 真值：讲义自己明确定义过的词（`X：Y` / `X（英文）`）
    body = strip_frontmatter(text)
    candidates = defined_terms(body)
    truth, dropped = [], []
    for t in candidates:
        why = (why_rejected(t)
               or ("像半句话/步骤指针/排版小标题" if looks_like_clause(t) else "")
               or looks_like_struct_noise(t, body))
        (dropped if why else truth).append((t, why))
    truth = [t for t, _ in truth]
    dropped = [(t, w) for t, w in dropped]

    hit = [t for t in truth if t in got]
    miss = [t for t in truth if t not in got]
    recall = len(hit) / len(truth) if truth else 0.0

    print(f"\n[真值] 定义词 {len(candidates)} 个 → 像术语的 {len(truth)} 个，"
          f"被规则剔掉 {len(dropped)} 个")
    for t, w in dropped[:20]:
        print(f"       · 剔掉「{t}」：{w}")
    if len(dropped) > 20:
        print(f"       · …… 另有 {len(dropped) - 20} 个")

    print(f"\n[召回] {len(hit)}/{len(truth)} = {recall:.1%}（下限 {RECALL_FLOOR:.0%}）")
    if miss:
        print("       漏抽：")
        for t in miss[:30]:
            print(f"       × 「{t}」—— 讲义明确写了定义，却没进卡片")
        if len(miss) > 30:
            print(f"       × …… 另有 {len(miss) - 30} 个")
    else:
        print("       没有漏抽")

    # ---- 节标题：**降级为候选**（R3-Q1）。单独报覆盖率供参考，不参与 PASS/FAIL。
    #      它有价值（作者亲手写的小节名），但真实讲义里 48 个标题绝大多数是章/节名，
    #      把它们当真值会让召回率虚高、卡片却没法用 —— 这正是上一版的错。
    sections = T._split_sections(text)
    titles = [s["title"] for s in sections if s["title"]]
    t_hit = [t for t in dict.fromkeys(titles) if t in got]
    print(f"\n[标题覆盖·参考] 节标题 {len(titles)} 个（去重 {len(dict.fromkeys(titles))} 个），"
          f"被抽成卡片 {len(t_hit)} 个 —— 标题不是真值，只看趋势")
    print("       章/节名被抽成卡片是**噪声**（上一版 25 张卡里 14 张是这么来的）；"
          "标题命中率高不代表引擎好。")

    # ---- 噪声：抽出来了、但既不是节标题、也不是**加粗**/「引号」/【方头】的候选
    #
    # 注意用 `from_heading`（卡片自己的证据字段）判标题型，**不要**只拿
    # `_split_sections` 的 `title` 去比：那个函数会把同级连排的小标题合并掉，
    # 被合并的 `####` 标题进了 `sec['heads']` 而不在 `titles` 里，于是
    # 「四大坐标系定义及其关系」「投影矩阵及其尺度不变性」「相机构造与成像过程」
    # 这些**作者亲手写的小节名**会被误判成"句子碎片"，闸门就红在自己身上。
    marked = set()
    for m in T.MARK_RE.finditer(text):
        marked.add(T._clean_term(m.group("t") or m.group("q") or m.group("b")))
    heading_terms = set(titles)
    for s in sections:
        for h in (s.get("heads") or []):
            ht = T._clean_term(h)
            if ht:
                heading_terms.add(ht)
    noise = [c["term"] for c in cards
             if c["term"] not in heading_terms and c["term"] not in marked
             and not c.get("evidence", {}).get("from_heading")]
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