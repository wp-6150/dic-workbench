#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从讲义 docx 里抽出全部配图，落成工作台能直接用的【资料层】。

为什么要有这个脚本，而不是手工拷图片：
  · data/figures.json 是【资料】—— 定义是"能从源头重新生成"。源头就是这份 docx，
    所以必须留一条可复跑的生成路径，否则 `app/static/figures/*.png` 就成了再也造不出来的孤本。
  · 图注（"图2.14 理想无畸变成像与实际畸变成像的对比"）是**按文档位置**配的，不是按文件名序号 ——
    这份 docx 的 media 编号与正文出现顺序**不一致**（image7 出现在第 2 章，image29 也在第 2 章），
    照文件名硬编必然错位。

一条 placement = 一条记录（不是一张图片一条）。同一张图被贴到两个图注下时是两条记录 ——
按图片文件去重会让第二处整条消失，进而使**后面所有图的图注整体错位一格**。

选哪份 docx 是**有对错**的，用错源会让图与图注系统性错位：
  · 用 `…代码对照版.docx`（无 `(1)`，6334469 B）。这份 41 处插图 / 42 个 media，图与注一一对上。
  · **不要**用 `…代码对照版(1).docx`（6271715 B）。那份只有 29 个 media 却引用 41 处，
    12 张图被贴到不同图注下，导致 10 张图显示错图、图1.5 与图1.8 变成同一张。
  两份正文逐字节相同，只有图片不同。

产出：
  app/static/figures/<id>.<png|webp>  配图本体（走既有 /static 挂载，不新增路由）
  data/figures.json                   资料层清单：id / 图注 / 章节 / 尺寸 / 源文件哈希
                                      （`terms` 字段是本脚本**不覆盖**的：手写的术语关联会被保留）

用法：
    python scripts/extract_figures.py "d:\\1119106656\\文件\\机器视觉-讲义01-重排版-加图注-代码对照版.docx"
    python scripts/extract_figures.py <docx> --dry-run      # 只看会生成什么
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import struct
import sys
import zipfile
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIG_DIR = os.path.join(ROOT, "app", "static", "figures")
OUT_JSON = os.path.join(ROOT, "data", "figures.json")

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"

# "图2.14 理想无畸变成像…" / "图 2.14 …" / "图1.1…"
CAP_RE = re.compile(r"^\s*图\s*(\d+)\s*[.．]\s*(\d+)\s*(.*)$")
CHAP_RE = re.compile(r"^\s*第\s*([一二三四五六七八九十\d]+)\s*章\s*(.*)$")
SEC_RE = re.compile(r"^\s*(\d+)\s*[.．]\s*(\d+)\s+(\S.*)$")


def img_size(blob: bytes):
    """零依赖读宽高（PNG / WebP 三种编码都认）。只为网格布局先占位，免得图片加载时跳动。

    为什么不装 Pillow：`启动.bat` 只装 fastapi/uvicorn/python-multipart，离线回退目录
    wheels/ 里没有 Pillow 轮子 —— 引进来就破坏了「换台机器 clone 下来能复跑」这条底线。
    宽高这 4 个字节不值得换掉整个离线安装路径。
    """
    if blob[:8] == b"\x89PNG\r\n\x1a\n" and blob[12:16] == b"IHDR":
        w, h = struct.unpack(">II", blob[16:24])
        return w, h
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        c = blob[12:16]
        if c == b"VP8X":                      # 扩展格式：画布尺寸直接写在头里
            return (1 + int.from_bytes(blob[24:27], "little"),
                    1 + int.from_bytes(blob[27:30], "little"))
        if c == b"VP8L":                      # 无损：14 位宽 + 14 位高揉在随后 4 字节里
            b = int.from_bytes(blob[21:25], "little")
            return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
        if c == b"VP8 " and blob[23:26] == b"\x9d\x01\x2a":   # 有损：跳过起始码
            return (int.from_bytes(blob[26:28], "little") & 0x3FFF,
                    int.from_bytes(blob[28:30], "little") & 0x3FFF)
    return None, None


def ext_of(blob: bytes) -> str:
    """按内容判扩展名。为什么不按 docx 里的文件名：同一批图里 png/webp 混着，
    只信字节头才不会出现「file 写 .png 但内容是 webp」这种浏览器直接不渲染的错。"""
    return ".webp" if (blob[:4] == b"RIFF" and blob[8:12] == b"WEBP") else ".png"


def media_path(target: str) -> str:
    """rels 里的 Target 是相对 word/ 的（`media/image1.png`），补成 zip 内的真实路径。"""
    t = (target or "").replace("\\", "/")
    if t.startswith("word/"):
        return t
    return "word/" + t.lstrip("/")


def read_paras(z: zipfile.ZipFile):
    """按文档顺序返回 [{style,text,images:[zip 内路径]}]"""
    rel = {}
    root = ET.fromstring(z.read("word/_rels/document.xml.rels"))
    for r in root.findall(PR + "Relationship"):
        rel[r.get("Id")] = r.get("Target")

    doc = ET.fromstring(z.read("word/document.xml"))
    out = []
    for p in doc.iter(W + "p"):
        txt = "".join(t.text or "" for t in p.iter(W + "t")).strip()
        imgs = [media_path(rel.get(b.get(R + "embed"), "")) for b in p.iter(A + "blip")]
        style = ""
        ppr = p.find(W + "pPr")
        if ppr is not None:
            st = ppr.find(W + "pStyle")
            if st is not None:
                style = st.get(W + "val") or ""
        out.append({"style": style, "text": txt, "images": imgs})
    return out


def is_heading(par) -> bool:
    s = (par.get("style") or "").lower()
    if "heading" in s or "标题" in s:
        return True
    t = par.get("text") or ""
    return bool(CHAP_RE.match(t) or (len(t) < 40 and SEC_RE.match(t)))


def build(paras):
    """逐段扫描：记录当前章节；遇到图片就向后（最多 4 段）找图注，找不到再向前找。"""
    items, chapter, section = [], "", ""
    for i, p in enumerate(paras):
        if is_heading(p):
            m = CHAP_RE.match(p["text"])
            if m:
                chapter = p["text"]
            elif SEC_RE.match(p["text"]):
                section = p["text"]
            continue
        for media in p["images"]:
            label, caption = "", ""
            for j in range(i, min(len(paras), i + 5)):
                m = CAP_RE.match(paras[j]["text"] or "")
                if m:
                    label = f"图{m.group(1)}.{m.group(2)}"
                    caption = (m.group(3) or "").strip()
                    break
            if not label:
                for j in range(i, max(-1, i - 4), -1):
                    m = CAP_RE.match(paras[j]["text"] or "")
                    if m:
                        label = f"图{m.group(1)}.{m.group(2)}"
                        caption = (m.group(3) or "").strip()
                        break
            items.append({"media": media, "label": label, "caption": caption,
                          "chapter": chapter, "section": section})
    return items


def slug(label: str, media: str) -> str:
    if label:
        return "fig-" + label.replace("图", "").replace(".", "-")
    return "fig-x-" + re.sub(r"\D", "", os.path.basename(media) or "0")


def uniquify(raw_ids: list) -> list:
    """同一图注下有多张图时（如「图2.4 绕坐标轴的各向旋转矩阵」本来就是两幅并排），
    给同号的多条记录编号 —— `fig-2-4-1` / `fig-2-4-2`。图注号本身不能改：
    它是正文里 `图2.4` 这个引用的落点，改了讲义就查不回来。"""
    total = {}
    for r in raw_ids:
        total[r] = total.get(r, 0) + 1
    made, out = {}, []
    for r in raw_ids:
        if total[r] == 1:
            out.append(r)
            continue
        made[r] = made.get(r, 0) + 1
        out.append(f"{r}-{made[r]}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("docx")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not os.path.isfile(args.docx):
        print(f"[FAIL] 找不到 docx：{args.docx}")
        return 2

    with open(args.docx, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()

    z = zipfile.ZipFile(args.docx)
    paras = read_paras(z)
    found = build(paras)

    # 保留上一次**人工标注**的字段（脚本只覆盖能从 docx 自动推出来的那些）
    #   terms  —— 术语关联
    #   part   —— 归属部分
    #   caption—— 自动图注为空时，用人工补写的（如 fig-x-20）
    prev = {}
    if os.path.isfile(OUT_JSON):
        try:
            with open(OUT_JSON, encoding="utf-8") as f:
                for it in (json.load(f).get("items") or []):
                    prev[it.get("id")] = it
        except Exception:
            pass

    # 同一份 docx 里可能有多个 "(无图注)"，人工补写的内容按标签兜底继承：
    # 只在「新记录没有同 id 旧记录」且「两边各恰好只有一条 (无图注)」时才继承，
    # 避免把 A 图的补写错安到 B 图上。
    prev_nolabel = [v for v in prev.values() if v.get("label") == "(无图注)"]

    # 【一条 placement 一条记录】，不再按 media 路径去重。
    #
    # 为什么改：旧版 `if arc in seen: continue` 是按**图片文件**去重。一旦同一张图被贴到
    # 两个不同图注下，第二处就被整条丢掉 —— 结果不是少一张图，而是**后面所有图的图注
    # 整体错位一格**（上一版的 图1.5 与 图1.8 是同一张图就是这么来的）。
    # 图注才是这条记录的身份：图片重复出现在两处，本来就该是两条记录。
    items = []
    raw_ids = uniquify([slug(f["label"], f["media"]) for f in found])
    for idx, (f, fid) in enumerate(zip(found, raw_ids)):
        arc = f["media"]
        label = f["label"] or "(无图注)"
        blob = z.read(arc)
        w, h = img_size(blob)
        ext = ext_of(blob)
        old = prev.get(fid)
        if old is None and label == "(无图注)" and len(prev_nolabel) == 1:
            old = prev_nolabel[0]
        old = old or {}
        items.append({
            "id": fid,
            # 扩展名按**内容**定：这批图 png/webp 混着（12 张 webp），写死 .png 会让
            # 浏览器拿到 content-type 不符的字节而拒绝渲染。
            "file": fid + ext,
            # src = docx 里的原始图片名：讲义正文里的插图靠它反查回这张配图
            "src": os.path.basename(arc),
            # seq = 在正文里出现的先后。**这是权威顺序** —— 前端/讲义解析都按它排，
            # 不要按 label 数字排（label 会缺号、会有 (无图注)、还会一章内乱序）。
            "seq": idx,
            "label": label,
            "caption": f["caption"] or old.get("caption", ""),
            "chapter": f["chapter"],
            "section": f["section"],
            "w": w, "h": h,
            "bytes": len(blob),
            "terms": old.get("terms") or [],
            "part": old.get("part") or "A",
            "_arc": arc,
        })

    # 排序：先按正文顺序 —— 前端按 seq 排才对得上讲义；label 只作展示。
    items.sort(key=lambda it: it["seq"])

    payload = {
        "schema": 2,
        "note": "讲义配图【资料层】。可再生：重跑 scripts/extract_figures.py <那份 docx>。"
                "一条 placement 一条记录，按 seq 排（= 正文出现顺序，权威）；"
                "本文件里的 terms 字段是人工标注的术语关联，脚本不会覆盖。",
        "source": os.path.basename(args.docx),
        "source_sha256": sha,
        "items": [{k: v for k, v in it.items() if k != "_arc"} for it in items],
    }

    print(f"[扫描] 段落 {len(paras)} · 提到 {len(found)} 处图片 · 落成 {len(items)} 条记录")
    for it in items:
        print(f"  {it['seq']:>3} {it['id']:<12} {it['label']:<8} {it['w']}x{it['h']} "
              f"{(it['caption'] or '')[:34]}")
    missing = [it['id'] for it in items if not it['w']]
    if missing:
        print(f"[注意] 读不出尺寸（既不是 PNG 也不是 WebP）：{missing}")

    if args.dry_run:
        print("[dry-run] 没有写任何文件。")
        return 0

    os.makedirs(FIG_DIR, exist_ok=True)
    for it in items:
        with open(os.path.join(FIG_DIR, it["file"]), "wb") as f:
            f.write(z.read(it["_arc"]))
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print(f"[写出] {len(items)} 张 → {FIG_DIR}")
    print(f"[写出] 清单 → {OUT_JSON}")

    # 清掉上一轮留下、这一轮不再产出的图。
    # 为什么必须做：换源那次，`fig-1-5.png` 这种旧文件名会原地留着（内容还是老图），
    # 而新清单里根本没这条记录 —— 文件成了谁也引用不到的孤儿，却还会被 Git 提交。
    # 只删「文件名形如本脚本产出物」的，不碰目录里任何别的东西。
    keep = {it["file"] for it in items}
    stale = []
    for name in sorted(os.listdir(FIG_DIR)):
        if name in keep:
            continue
        if re.match(r"^fig-[\w.\-]+\.(png|webp)$", name):
            stale.append(name)
    for name in stale:
        os.remove(os.path.join(FIG_DIR, name))
    if stale:
        print(f"[清理] 删除上一轮的孤儿图 {len(stale)} 个：{', '.join(stale)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())