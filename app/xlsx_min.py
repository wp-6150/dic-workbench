# -*- coding: utf-8 -*-
"""极简 .xlsx 写出（不依赖第三方库）：把几张表写成一个 Excel 能打开的 zip 包。

为什么不引 openpyxl：工作台是离线、随包发的（wheels/ 里没有它），为一个导出多背一个依赖不值当。
只支持文字、数字、空单元格与列宽 —— 够「逐级对照 + 说明」这种表用。
"""
from __future__ import annotations

import io
import re
import zipfile
from xml.sax.saxutils import escape

_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _col(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _text(v):
    s = _BAD.sub("", str(v))
    return escape(s[:32000])


def _sheet_xml(sheet):
    rows = sheet.get("rows") or []
    widths = sheet.get("widths") or []
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">']
    if widths:
        out.append("<cols>")
        for i, w in enumerate(widths):
            try:
                wf = max(4.0, min(120.0, float(w)))
            except (TypeError, ValueError):
                wf = 12.0
            out.append('<col min="%d" max="%d" width="%s" customWidth="1"/>' % (i + 1, i + 1, wf))
        out.append("</cols>")
    out.append("<sheetData>")
    for ri, row in enumerate(rows, start=1):
        cells = []
        for ci, v in enumerate(row or []):
            if v is None or v == "":
                continue
            ref = "%s%d" % (_col(ci), ri)
            if isinstance(v, bool):
                cells.append('<c r="%s" t="b"><v>%d</v></c>' % (ref, 1 if v else 0))
            elif isinstance(v, (int, float)):
                f = float(v)
                if f != f or f in (float("inf"), float("-inf")):
                    continue
                num = str(int(v)) if isinstance(v, int) else repr(f)
                cells.append('<c r="%s"><v>%s</v></c>' % (ref, num))
            else:
                cells.append('<c r="%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref, _text(v)))
        out.append('<row r="%d">%s</row>' % (ri, "".join(cells)))
    out.append("</sheetData></worksheet>")
    return "".join(out)


def _safe_name(name, i):
    nm = re.sub(r"[\[\]:*?/\\]", "_", _BAD.sub("", str(name or ""))).strip()[:31]
    return nm or ("Sheet%d" % (i + 1))


def build_xlsx(sheets):
    """sheets=[{name, rows:[[文字/数字/None]], widths:[列宽…]}] → xlsx 字节。"""
    if not sheets:
        raise ValueError("没有可写的工作表")
    n = len(sheets)
    names = [_safe_name(s.get("name"), i) for i, s in enumerate(sheets)]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
              '<Default Extension="xml" ContentType="application/xml"/>',
              '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>']
        for i in range(n):
            ct.append('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1))
        ct.append("</Types>")
        z.writestr("[Content_Types].xml", "".join(ct))
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   "</Relationships>")
        wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
              '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
              'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>']
        rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
        for i in range(n):
            wb.append('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(names[i], {'"': "&quot;"}), i + 1, i + 1))
            rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1))
            z.writestr("xl/worksheets/sheet%d.xml" % (i + 1), _sheet_xml(sheets[i]))
        wb.append("</sheets></workbook>")
        rels.append("</Relationships>")
        z.writestr("xl/workbook.xml", "".join(wb))
        z.writestr("xl/_rels/workbook.xml.rels", "".join(rels))
    return buf.getvalue()
