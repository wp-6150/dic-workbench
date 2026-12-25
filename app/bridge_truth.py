# -*- coding: utf-8 -*-
"""实验五「挠度对比」真值表解析：把用户整理的图片数据 Excel 读成结构化真值。

只用标准库 zipfile + xml.etree，不引 openpyxl：工作台是离线随包发的，多背一个依赖不值当。

用户表格版式（桌面 图片数据整理.xlsx）：
  第 1 行   A='标靶尺寸5*5 5mm'   C='采集对话'
  第 2 行   A='类型' B='序号'   C.. 为会话名（如 20261224T155327_R0L2）
  第 3..11 行 A∈{加,卸} B=序号(0..4,3..0) C.. 为各会话的百分表读数（如 6.99）
  空几行后第二段：'标靶尺寸12*9 3mm'、'采集对话'、同样版式。

公开接口：parse_truth_xlsx(data: bytes) -> dict
  {"ok": True, "name": "", "blocks": [{label, cols, rows, square_mm,
    sessions: {会话名: {values: [float...], phases: ["load"..."unload"],
                         seq: [int...], types: ["加"...]}}}], "warnings": [str...]}
  解析失败一律抛 ValueError（中文原因）。
"""
from __future__ import annotations

import io
import math
import re
import zipfile
import xml.etree.ElementTree as ET

# 标靶标题："标靶尺寸5*5 5mm" → 方格列数 5、方格行数 5、方格边长 5 mm
_DIM_RE = re.compile(
    r"标靶尺寸\s*(\d+)\s*[*×xX]\s*(\d+)(?:\s*(\d+(?:\.\d+)?)\s*(?:mm|MM|毫米)?)?"
)
# 会话名那一行里不属于会话名的表头
_HEAD_COLS = ("类型", "序号")


def _local(tag):
    """去掉 XML 命名空间，只留标签名（WPS/Excel 的命名空间前缀不一样）。"""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _kid(el, name):
    for ch in el:
        if _local(ch.tag) == name:
            return ch
    return None


def _rich_text(el):
    """把一个 <si>/<is> 里的文字拼起来（直接 <t> 或富文本 <r><t>，跳过拼音 <rPh>）。"""
    if el is None:
        return ""
    parts = []
    for ch in el:
        name = _local(ch.tag)
        if name == "t":
            parts.append(ch.text or "")
        elif name == "r":
            for t in ch:
                if _local(t.tag) == "t":
                    parts.append(t.text or "")
    return "".join(parts)


def _load_shared(z):
    """读 xl/sharedStrings.xml；没有这个文件就是空表（纯 inlineStr 的 xlsx 也合法）。"""
    try:
        raw = z.read("xl/sharedStrings.xml")
    except KeyError:
        return []
    root = ET.fromstring(raw)
    out = []
    for si in root:
        if _local(si.tag) == "si":
            out.append(_rich_text(si))
    return out


def _sheet_path(z):
    """按 workbook.xml 的关系找第一张工作表在 zip 里的路径，找不到再退回 sheet1。"""
    names = set(z.namelist())
    try:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rid = ""
        for el in wb.iter():
            if _local(el.tag) == "sheet":
                for k, v in el.attrib.items():
                    if _local(k) == "id":
                        rid = v
                        break
                break
        if rid:
            rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            for el in rels:
                if _local(el.tag) == "Relationship" and el.get("Id") == rid:
                    target = (el.get("Target") or "").replace("\\", "/")
                    if target:
                        if target.startswith("/"):
                            path = target.lstrip("/")
                        elif target.startswith("xl/"):
                            path = target
                        else:
                            path = "xl/" + target
                        if path in names:
                            return path
    except (KeyError, ET.ParseError):
        pass
    if "xl/worksheets/sheet1.xml" in names:
        return "xl/worksheets/sheet1.xml"
    for name in sorted(names):
        if re.match(r"^xl/worksheets/sheet\d+\.xml$", name):
            return name
    raise ValueError("这个 .xlsx 里找不到工作表，确认文件没有损坏")


def _col_index(ref):
    """'C3' → 2（列从 0 数）。"""
    n = 0
    seen = False
    for ch in ref:
        if ch.isalpha():
            n = n * 26 + (ord(ch.upper()) - 64)
            seen = True
        elif seen:
            break
    return n - 1 if seen else 0


def _cell_text(c, shared):
    """取单元格的文字：共享字符串 / inlineStr / 布尔 / 数字 <v> 都变成字符串。"""
    t = (c.get("t") or "").strip()
    if t == "inlineStr":
        return _rich_text(_kid(c, "is"))
    v = _kid(c, "v")
    raw = v.text if v is not None else None
    if raw is None:
        return ""
    if t == "s":
        try:
            return shared[int(raw.strip())]
        except (ValueError, IndexError):
            raise ValueError("这个 .xlsx 的共享字符串对不上号，文件可能损坏了")
    if t == "b":
        return "TRUE" if raw.strip() == "1" else "FALSE"
    return raw


def _read_rows(z, path, shared):
    """把工作表读成 {行号: {列号(0起): 文字}}；空单元格和整行空的直接不进表。"""
    try:
        root = ET.fromstring(z.read(path))
    except ET.ParseError:
        raise ValueError("这个 .xlsx 的工作表内容坏了，解析不出来")
    rows = {}
    last = 0
    for row_el in root.iter():
        if _local(row_el.tag) != "row":
            continue
        try:
            rn = int(row_el.get("r"))
        except (TypeError, ValueError):
            rn = last + 1
        last = rn
        cells = {}
        seq = 0
        for c in row_el:
            if _local(c.tag) != "c":
                continue
            ref = c.get("r") or ""
            ci = _col_index(ref) if ref else seq
            seq = ci + 1
            txt = _cell_text(c, shared).strip()
            if txt != "":
                cells[ci] = txt
        if cells:
            rows[rn] = cells
    return rows


def _parse_label(text, row_no):
    """"标靶尺寸12*9 3mm" → (cols=11, rows=8, square_mm=3.0)，cols/rows 是内角点数。"""
    m = _DIM_RE.search(text)
    if not m:
        raise ValueError("第 %d 行的标靶标题读不出「方格数*方格数 边长mm」：%s" % (row_no, text))
    gx, gy = int(m.group(1)), int(m.group(2))
    if gx < 2 or gy < 2:
        raise ValueError("第 %d 行的标靶尺寸 %d*%d 太小了，至少要有 2*2 个方格" % (row_no, gx, gy))
    if not m.group(3):
        raise ValueError("第 %d 行的标靶标题里没写方格边长（例如「12*9 3mm」）：%s" % (row_no, text))
    sq = float(m.group(3))
    if not math.isfinite(sq) or sq <= 0:
        raise ValueError("第 %d 行的标靶边长必须大于 0：%s" % (row_no, text))
    return gx - 1, gy - 1, sq


def _session_cols(row, label):
    """从一行里挑出会话名列：跳过「类型/序号/采集对话」和标靶标题，其余非空单元格按列序返回。"""
    skip = set()
    head_max = -1
    for ci, txt in row.items():
        if txt in _HEAD_COLS:
            skip.add(ci)
            head_max = max(head_max, ci)
    out = []
    for ci in sorted(row):
        if ci in skip or ci <= head_max:
            continue
        txt = row[ci]
        if txt == "采集对话" or txt == label or "标靶" in txt:
            continue
        out.append((ci, txt))
    return out


def _parse_int(txt):
    """序号列：'0' / '0.0' 都认，别的返回 None。"""
    try:
        return int(txt)
    except ValueError:
        pass
    try:
        f = float(txt)
    except ValueError:
        return None
    if not math.isfinite(f) or f != int(f):
        return None
    return int(f)


def parse_truth_xlsx(data: bytes) -> dict:
    """解析实验五真值表 .xlsx 的字节内容；版式不对或坏文件抛 ValueError（中文原因）。"""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError("真值表文件是空的，没有可解析的内容")
    try:
        z = zipfile.ZipFile(io.BytesIO(bytes(data)))
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError("不是有效的 .xlsx 文件（压缩包解不开）：%s" % exc)
    with z:
        try:
            shared = _load_shared(z)
        except ET.ParseError:
            raise ValueError("这个 .xlsx 的共享字符串表坏了，解析不出来")
        path = _sheet_path(z)
        rows = _read_rows(z, path, shared)

    warnings = []
    order = sorted(rows)
    starts = []
    for rn in order:
        for ci in sorted(rows[rn]):
            txt = rows[rn][ci]
            if "标靶" in txt:
                starts.append((rn, txt))
                break
    if not starts:
        raise ValueError("表里找不到含「标靶」的标题行，请确认上传的是实验五的真值表（图片数据整理.xlsx）")

    blocks = []
    for i, (rn, label) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else None
        cols_mm, rows_mm, sq = _parse_label(label, rn)
        # 会话名那一行：先看标题行本身（有的表把会话名接在同一行），再往下逐行找
        cand_rows = [rn] + [r for r in order if r > rn and (end is None or r < end)]
        srow = None
        scols = []
        for r in cand_rows:
            got = _session_cols(rows[r], label)
            if got:
                srow, scols = r, got
                break
        if not scols:
            raise ValueError("第 %d 行「%s」下面没读到会话名（“采集对话”那一行是空的）" % (rn, label))
        sessions = {}
        cols = []
        for ci, sid in scols:
            if sid in sessions:
                warnings.append("第 %d 行会话名 %s 重复出现，只取靠左的那一列" % (srow, sid))
                continue
            cols.append((ci, sid))
            sessions[sid] = {"values": [], "phases": [], "seq": [], "types": []}

        n_rows = 0
        for r in order:
            if r <= srow or (end is not None and r >= end):
                continue
            cells = rows[r]
            typ = cells.get(0, "")
            if typ not in ("加", "卸"):
                continue
            seq = _parse_int(cells.get(1, ""))
            if seq is None:
                warnings.append("第 %d 行的序号不是整数（%s），已跳过该行" % (r, cells.get(1, "") or "空"))
                continue
            vals = []
            bad = None
            for ci, sid in cols:
                raw = cells.get(ci, "")
                try:
                    v = float(raw)
                except ValueError:
                    bad = (sid, raw)
                    break
                if not math.isfinite(v):
                    bad = (sid, raw)
                    break
                vals.append(v)
            if bad is not None:
                warnings.append("第 %d 行会话 %s 的读数不是有限数字（%s），已跳过该行" % (r, bad[0], bad[1] or "空"))
                continue
            phase = "load" if typ == "加" else "unload"
            for (ci, sid), v in zip(cols, vals):
                s = sessions[sid]
                s["values"].append(v)
                s["phases"].append(phase)
                s["seq"].append(seq)
                s["types"].append(typ)
            n_rows += 1
        if n_rows == 0:
            warnings.append("「%s」下面没读到任何「加/卸」数据行" % label)
        blocks.append({
            "label": label,
            "cols": cols_mm,
            "rows": rows_mm,
            "square_mm": sq,
            "sessions": sessions,
        })
    return {"ok": True, "name": "", "blocks": blocks, "warnings": warnings}
