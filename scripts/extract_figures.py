#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从讲义 docx 里抽出全部配图，落成工作台能直接用的【资料层】。

为什么要有这个脚本，而不是手工拷图片：
  · data/figures.json 是【资料】—— 定义是"能从源头重新生成"。源头就是这份 docx，
    所以必须留一条可复跑的生成路径，否则 `app/static/figures/*.png` 就成了再也造不出来的孤本。
  · 图注（"图2.14 理想无畸变成像与实际畸变成像的对比"）是**按文档位置**配的，不是按文件名序号 ——
    这份 docx 的 media 编号与正文出现顺序**不一致**（image7 出现在第 2 章，image29 也在第 2 章），
    照文件名硬编必然错位。

产出：
  app/static/figures/<id>.png      配图本体（走既有 /static 挂载，不新增路由）
  data/figures.json                资料层清单：id / 图注 / 章节 / 尺寸 / 源文件哈希
                                  （`terms` 字段是本脚本**不覆盖**的：手写的术语关联会被保留）

用法：
    python scripts/extract_figures.py "d:\\1119106656\\文件\\机器视觉-讲义01-....docx"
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


def png_size(blob: bytes):
    """从 IHDR 读宽高，零依赖（只为网格布局先占位，免得图片加载时跳动）"""
    if blob[:8] != b"\x89PNG\r\n\x1a\n" or blob[12:16] != b"IHDR":
        return None, None
    w, h = struct.unpack(">II", blob[16:24])
    return w, h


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

    items, seen = [], set()
    for f in found:
        arc = f["media"]
        if arc in seen:
            continue
        seen.add(arc)
        fid = slug(f["label"], arc)
        while fid in [x["id"] for x in items]:
            fid += "-b"
        blob = z.read(arc)
        w, h = png_size(blob)
        old = prev.get(fid) or {}
        items.append({
            "id": fid,
            "file": fid + ".png",
            # src = docx 里的原始图片名：讲义正文里的插图靠它反查回这张配图
            "src": os.path.basename(arc),
            "label": f["label"] or "(无图注)",
            "caption": f["caption"] or old.get("caption", ""),
            "chapter": f["chapter"],
            "section": f["section"],
            "w": w, "h": h,
            "bytes": len(blob),
            "terms": old.get("terms") or [],
            "part": old.get("part") or "A",
            "_arc": arc,
        })

    # 按图注编号排序，方便前端按章节分组
    def key(it):
        m = re.match(r"图(\d+)\.(\d+)", it["label"])
        return (int(m.group(1)), int(m.group(2))) if m else (99, 99)
    items.sort(key=key)

    payload = {
        "schema": 1,
        "note": "讲义配图【资料层】。可再生：重跑 scripts/extract_figures.py <那份 docx>。"
                "本文件里的 terms 字段是人工标注的术语关联，脚本不会覆盖。",
        "source": os.path.basename(args.docx),
        "source_sha256": sha,
        "items": [{k: v for k, v in it.items() if k != "_arc"} for it in items],
    }

    print(f"[扫描] 段落 {len(paras)} · 引用到 {len(found)} 处图片 · 去重后 {len(items)} 张")
    for it in items:
        print(f"  {it['id']:<12} {it['label']:<8} {it['w']}x{it['h']} "
              f"{(it['caption'] or '')[:34]}")
    missing = [it['id'] for it in items if not it['w']]
    if missing:
        print(f"[注意] 非 PNG 或读不出尺寸：{missing}")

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
    return 0


if __name__ == "__main__":
    sys.exit(main())