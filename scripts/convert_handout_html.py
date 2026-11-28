#!/usr/bin/env python3
"""把单文件讲义 HTML 按 <h1> 拆成「一章一个片段」，并汇总缺图清单。

唯一真源：D:/daxue/毕设/01_讲义/机器视觉-相机标定与立体视觉-完善版讲义.html
正文只取 t[:BODY_END]，之后是 base64 载荷脚本，不读、不写、不解码。
除 <h2>/<h3> 的开标签（id + data-num）外，正文 HTML 逐字原样搬运。
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

SRC = Path("D:/daxue/毕设/01_讲义/机器视觉-相机标定与立体视觉-完善版讲义.html")
SOURCE_REL = "01_讲义/机器视觉-相机标定与立体视觉-完善版讲义.html"
# 正文段长度按「归一化换行后的字符数」计（契约口径 221880）；实际切点取 D.3 标题处，
# 因为源文件头部的 CRLF 会让原始偏移量与归一化偏移量相差 730 个字符。
BODY_END = 221_880
BODY_MARK = '<h2 id="s572c">'

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "content" / "讲义"
INDEX_PATH = OUT_DIR / "_index.json"
DOC_PATH = ROOT / "docs" / "讲义缺图清单.md"
GAP_PATH = ROOT / "data" / "figures_gap.json"

# 文件名按章序硬编码：附录 A/B/C/D 与数字章不同号，无法由标题机械推出
FILENAMES = {
    0: "00-使用说明与阅读准备.html",
    1: "01-相机与图像基础.html",
    2: "02-单目相机成像模型.html",
    3: "03-单目标定方法.html",
    4: "04-双目立体视觉.html",
    90: "90-附录A-新名词总表.html",
    91: "91-附录B-符号速查表.html",
    92: "92-附录C-从标定到3D-DIC应变场.html",
    93: "93-附录D-参考资料.html",
}
APPENDIX_ORDERS = {"A": 90, "B": 91, "C": 92, "D": 93}

H1_RE = re.compile(r"<h1[^>]*>")
HEAD_RE = re.compile(r"<(h2|h3)[^>]*>")
TAG_RE = re.compile(r"<[^>]+>")
FIG_RE = re.compile(r"<figure.*?</figure>", re.S)
CAP_RE = re.compile(r"<figcaption>(.*?)</figcaption>", re.S)
SRC_RE = re.compile(r'<img[^>]*\bsrc="([^"]+)"')
NUM_RE = re.compile(r"^\s*(\d+(?:\.\d+)*|[A-Z]\.\d+(?:\.\d+)*)\s")
LABEL_RE = re.compile(r"^\s*图\s*([0-9A-Za-z]+)\s*\.\s*(\d+)\s*")

EXPECT = {"h2": 44, "h3": 82, "math": 115, "figure": 38, "table": 18, "dl": 44, "script": 0}


def close_tag(chunk: str, kind: str, start: int) -> int:
    return chunk.index("</%s>" % kind, start)


def parse_chapters(body: str):
    """返回 (章/附录列表, 文档标题那个 h1)；文档标题不算章。"""
    entries = []
    for m in H1_RE.finditer(body):
        inner_end = close_tag(body, "h1", m.end())
        title = html.unescape(TAG_RE.sub("", body[m.end():inner_end])).strip()
        entry = {"tag_start": m.start(), "h1_end": inner_end + len("</h1>"), "h1_title": title}
        md = re.match(r"^第\s*(\d+)\s*章\s*(.+)$", title)
        if md:
            entry.update(kind="chapter", no=int(md.group(1)), name=md.group(2).strip())
        elif re.match(r"^\d+\s+\S", title):
            mn = re.match(r"^(\d+)\s+(.+)$", title)
            entry.update(kind="chapter", no=int(mn.group(1)), name=mn.group(2).strip())
        elif re.match(r"^附录\s*[A-Z]", title):
            ma = re.match(r"^附录\s*([A-Z])[\s\u3000]*(.*)$", title)
            entry.update(kind="appendix", no=None, letter=ma.group(1), name=ma.group(2).strip())
        else:
            entry.update(kind="doctitle", no=None)
        entries.append(entry)

    doc = [e for e in entries if e["kind"] == "doctitle"]
    real = [e for e in entries if e["kind"] != "doctitle"]
    if len(doc) != 1 or len(real) != 9:
        raise SystemExit("预期 1 个文档标题 + 9 章/附录，实得 %d / %d" % (len(doc), len(real)))

    for i, c in enumerate(real):
        c["order"] = APPENDIX_ORDERS[c["letter"]] if c["kind"] == "appendix" else c["no"]
        c["chunk_start"] = c["h1_end"]
        c["chunk_end"] = real[i + 1]["tag_start"] if i + 1 < len(real) else len(body)
        c["id"] = ("ap" + c["letter"]) if c["kind"] == "appendix" else "ch%s" % c["no"]
        if c["kind"] == "appendix":
            c["title"] = "附录 %s %s" % (c["letter"], c["name"])
        else:
            c["title"] = "第%s章 %s" % (c["no"], c["name"])
        c["file"] = FILENAMES[c["order"]]
    if sorted(c["order"] for c in real) != sorted(FILENAMES):
        raise SystemExit("章序与文件名表不匹配：%s" % [c["order"] for c in real])
    return real, doc[0]


def chapter_of(chapters, pos: int):
    # 首章 h1 之前的封面导语并入第 0 章
    if pos < chapters[0]["chunk_start"]:
        return chapters[0]
    for c in chapters:
        if c["chunk_start"] <= pos < c["chunk_end"]:
            return c
    raise SystemExit("位置 %d 不在任何章内" % pos)


def heading_numbers(body: str):
    out = []
    for m in HEAD_RE.finditer(body):
        kind = m.group(1)
        inner = body[m.end():close_tag(body, kind, m.end())]
        mm = NUM_RE.match(TAG_RE.sub("", inner))
        out.append((m.start(), kind, mm.group(1) if mm else ""))
    return out


def rewrite_headings(chunk: str, order: int) -> str:
    """只重写 <h2>/<h3> 开标签，其余字符原样。"""
    seq = {"h2": 0, "h3": 0}

    def repl(m):
        kind = m.group(1)
        inner = chunk[m.end():close_tag(chunk, kind, m.end())]
        mm = NUM_RE.match(TAG_RE.sub("", inner))
        prefix = "sec" if kind == "h2" else "sub"
        if mm:
            num = mm.group(1)
            return '<%s id="%s-%s" data-num="%s">' % (kind, prefix, num, num)
        seq[kind] += 1
        return '<%s id="%s-%s-%d" data-num="">' % (kind, prefix, order, seq[kind])

    return HEAD_RE.sub(repl, chunk)


def collect_figures(body: str, chapters, heads):
    items = []
    for m in FIG_RE.finditer(body):
        block = m.group(0)
        cap_m = CAP_RE.search(block)
        if not cap_m:
            raise SystemExit("figure 缺 figcaption：%r" % block[:80])
        cap = html.unescape(TAG_RE.sub("", cap_m.group(1)))
        lab = LABEL_RE.match(cap)
        if not lab:
            raise SystemExit("figcaption 无图号：%r" % cap[:60])
        src_m = SRC_RE.search(block)
        ch = chapter_of(chapters, m.start())
        prev = [h for h in heads
                if h[0] < m.start() and h[1] == "h2" and ch["chunk_start"] <= h[0] < ch["chunk_end"]]
        items.append({
            "label": "图%s.%s" % (lab.group(1), lab.group(2)),
            "caption": cap[lab.end():].strip(),
            "src": src_m.group(1) if src_m else "",
            "chapter": ch["letter"] if ch["kind"] == "appendix" else ch["no"],
            "section": prev[-1][2] if prev else "",
        })

    seen, uniq = set(), []
    for it in items:
        if it["label"] not in seen:
            seen.add(it["label"])
            uniq.append(it)
    return sorted(uniq, key=lambda it: (int(re.match(r"图(\d+)", it["label"]).group(1)),
                                       int(LABEL_RE.match(it["label"]).group(2))))


def md_cell(text: str) -> str:
    return text.replace("|", chr(92) + "|")


def write_gap_md(items, total_caps: int) -> None:
    lines = [
        "# 讲义缺图清单",
        "",
        "来源：`%s`（正文段）" % SOURCE_REL,
        "",
        "**本机缺图，待补**：`D:/daxue/毕设/01_讲义/assets` 目录不存在，下列 src 全部指不到实体文件；片段里未改动任何 src。",
        "",
        "| 图号 | 图注 | 原文件 | 所在小节 |",
        "| --- | --- | --- | --- |",
    ]
    for it in items:
        lines.append("| %s | %s | %s | %s |" % (
            it["label"],
            md_cell(it["caption"]),
            md_cell(it["src"]) if it["src"] else "（无 img 元素 · archify 交互图）",
            it["section"] or "章首导语",
        ))
    lines += [
        "",
        "**本机缺图，待补**：共 %d 条（figcaption 去重后 %d 条，原始 figcaption %d 个；其中 %d 处无 img 元素，是 archify 交互图）。"
        % (len(items), len(items), total_caps, sum(1 for it in items if not it["src"])),
        "",
        "「所在小节」取该图所处章内最近的前一个 `<h2>` 编号；落在章首导语（该章尚无 h2）的记为「章首导语」。",
        "",
    ]
    DOC_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOC_PATH.write_text(chr(10).join(lines), encoding="utf-8", newline=chr(10))


def main() -> None:
    with open(SRC, encoding="utf-8", newline="") as fh:
        text = fh.read()
    cut = text.find(BODY_MARK)
    if cut < 0:
        raise SystemExit("找不到正文段终点标记 %s" % BODY_MARK)
    body = text[:cut]
    if len(body.replace(chr(13) + chr(10), chr(10))) != BODY_END:
        raise SystemExit("切点归一化长度为 %d，与契约的 %d 不符"
                         % (len(body.replace(chr(13) + chr(10), chr(10))), BODY_END))
    if body.count("<script") != 0:
        raise SystemExit("正文段内出现 <script，切片前提被破坏")

    chapters, doc_h1 = parse_chapters(body)
    heads = heading_numbers(body)
    preamble = body[doc_h1["h1_end"]:chapters[0]["tag_start"]]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stats = {"h2": 0, "h3": 0, "math": 0, "figure": 0, "table": 0, "dl": 0, "script": 0}
    total_chars = 0
    for i, ch in enumerate(chapters):
        raw = body[ch["chunk_start"]:ch["chunk_end"]]
        if i == 0:
            raw = preamble + raw
        out = rewrite_headings(raw, ch["order"])
        (OUT_DIR / ch["file"]).write_text(out, encoding="utf-8", newline="")
        total_chars += len(out)
        stats["h2"] += out.count("<h2 ")
        stats["h3"] += out.count("<h3 ")
        stats["math"] += out.count('class="math')
        stats["figure"] += out.count("<figure")
        stats["table"] += out.count("<table")
        stats["dl"] += out.count("<dl")
        stats["script"] += out.count("<script")

    index = {"source": SOURCE_REL, "chapters": [
        {"id": c["id"], "order": c["order"], "no": c["no"], "kind": c["kind"],
         "title": c["title"], "file": c["file"]} for c in chapters]}
    INDEX_PATH.write_text(json.dumps(index, ensure_ascii=False, indent=2) + chr(10),
                          encoding="utf-8", newline=chr(10))

    items = collect_figures(body, chapters, heads)
    GAP_PATH.parent.mkdir(parents=True, exist_ok=True)
    GAP_PATH.write_text(json.dumps({"items": items}, ensure_ascii=False, indent=2) + chr(10),
                        encoding="utf-8", newline=chr(10))
    write_gap_md(items, len(FIG_RE.findall(body)))

    print("html files:", len([p for p in OUT_DIR.iterdir() if p.suffix == ".html"]))
    print("chars total:", total_chars)
    for k in ("h2", "h3", "math", "figure", "table", "dl", "script"):
        print("  %-6s %4d  %s" % (k, stats[k], "OK" if stats[k] == EXPECT[k] else "!= %d" % EXPECT[k]))
    bad = [k for k, v in stats.items() if v != EXPECT[k]]
    print("counts:", "ALL OK" if not bad else "MISMATCH %s" % bad)
    print("gap items:", len(items), items[0]["label"], "..", items[-1]["label"])


if __name__ == "__main__":
    main()
