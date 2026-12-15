#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成可打印的棋盘格（A4，矢量 PDF + PNG 预览 + 参数 JSON）。

默认：内角点 7 列 × 4 行（= 8×5 个方格），每格 20 mm，A4 竖版；页面下方带一条 100 mm 校验尺。
PDF 是矢量图、按毫米精确排版：打印时选「实际大小 / 100%」（不要「适合页面」），
打出来先量 100 mm 校验尺；若打印机有缩放，用直尺量出方格实际边长（毫米），填进轨迹追踪页的「方格边长 mm」。

用法：
    .venv/Scripts/python.exe 标定/make_print_board.py
    .venv/Scripts/python.exe 标定/make_print_board.py --cols 9 --rows 6 --square-mm 15
输出：标定/board/print/ 下的 .pdf / .png / .json。
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "board", "print")
PAPER_MM = {"A4": (210.0, 297.0), "A3": (297.0, 420.0)}
PT_PER_MM = 72.0 / 25.4
PREVIEW_PX_PER_MM = 10          # 预览 PNG 的像素/毫米（打印用 PDF，不用 PNG 的物理尺寸）


def layout(cols, rows, square_mm, paper="A4", ruler_mm=100.0):
    """算版面（单位 mm，原点在纸张左上角）。返回 dict；放不下就抛 ValueError。"""
    if paper not in PAPER_MM:
        raise ValueError("纸张只支持 %s（收到 %r）" % ("/".join(PAPER_MM), paper))
    if cols < 2 or rows < 2:
        raise ValueError("内角点至少 2×2（收到 %d×%d）" % (cols, rows))
    if square_mm <= 0:
        raise ValueError("方格边长必须大于 0 mm（收到 %r）" % (square_mm,))
    pw, ph = PAPER_MM[paper]
    sw, sh = cols + 1, rows + 1
    gw, gh = sw * square_mm, sh * square_mm
    x0 = (pw - gw) / 2.0
    if x0 < square_mm:
        raise ValueError("横向放不下：网格 %.1f mm + 两侧各 ≥1 格白边 %.1f mm > 纸宽 %.0f mm；减小 --square-mm 或 --cols"
                         % (gw, square_mm, pw))
    y0 = max(square_mm, 20.0)
    ruler_y = y0 + gh + max(12.0, square_mm * 0.6)
    if ruler_y + 18.0 > ph - 18.0:
        raise ValueError("纵向放不下：网格 %.1f mm + 校验尺到 y=%.1f mm，纸高只有 %.0f mm；减小 --square-mm 或 --rows"
                         % (gh, ruler_y + 18.0, ph))
    if ruler_mm > pw - 2 * 20:
        raise ValueError("校验尺 %.0f mm 放不进纸宽 %.0f mm（需左右各留 20 mm）" % (ruler_mm, pw))
    return {"paper": paper, "page_mm": [pw, ph], "cols": cols, "rows": rows,
            "squares": [sw, sh], "square_mm": float(square_mm),
            "grid_mm": [gw, gh], "grid_origin_mm": [x0, y0],
            "margins_mm": {"left": x0, "right": pw - gw - x0, "top": y0, "bottom": ph - y0 - gh},
            "ruler_mm": ruler_mm, "ruler_origin_mm": [(pw - ruler_mm) / 2.0, ruler_y]}


def _pdf_rect(x_mm, y_mm, w_mm, h_mm):
    """PDF 坐标原点在左下角：把「距纸张上边 y_mm」换成 PDF 的 y。"""
    return "%.4f %.4f %.4f %.4f re" % (x_mm * PT_PER_MM, (297.0 - y_mm - h_mm) * PT_PER_MM,
                                        w_mm * PT_PER_MM, h_mm * PT_PER_MM)


def _pdf_rect_on(ph_mm, x_mm, y_mm, w_mm, h_mm):
    return "%.4f %.4f %.4f %.4f re" % (x_mm * PT_PER_MM, (ph_mm - y_mm - h_mm) * PT_PER_MM,
                                        w_mm * PT_PER_MM, h_mm * PT_PER_MM)


def pdf_content(lay):
    """拼 PDF 内容流：黑格实心矩形 + 校验尺（刻度）+ 两行 ASCII 说明。"""
    pw, ph = lay["page_mm"]
    x0, y0 = lay["grid_mm"][0] * 0 + lay["grid_origin_mm"][0], lay["grid_origin_mm"][1]
    sw, sh, sq = lay["squares"][0], lay["squares"][1], lay["square_mm"]
    cmds = ["1 1 1 rg 0 0 %.2f %.2f re f" % (pw * PT_PER_MM, ph * PT_PER_MM)]
    cmds.append("0 0 0 rg")
    for r in range(sh):
        for c in range(sw):
            if (r + c) % 2 == 0:
                cmds.append(_pdf_rect_on(ph, x0 + c * sq, y0 + r * sq, sq, sq) + " f")
    rx, ry = lay["ruler_origin_mm"]
    rm = lay["ruler_mm"]
    th = 0.35                    # 基线粗细 mm
    cmds.append(_pdf_rect_on(ph, rx, ry, rm, th) + " f")
    n = int(round(rm / 10.0))
    for i in range(n + 1):
        tx = rx + rm * i / n
        hh = 4.0 if i % 5 == 0 else 2.2
        cmds.append(_pdf_rect_on(ph, tx - 0.15, ry - hh, 0.3, hh) + " f")
    def text(x, y, s, size=9):
        return "BT /F1 %.1f Tf 0 0 0 rg 1 0 0 1 %.2f %.2f Tm (%s) Tj ET" % (
            size, x * PT_PER_MM, (ph - y) * PT_PER_MM, s.replace("(", "[").replace(")", "]"))
    cmds.append(text(rx, ry + 7.0, "100 mm ruler - measure this after printing", 8.5) if rm == 100
                else text(rx, ry + 7.0, "%d mm ruler - measure this after printing" % int(rm), 8.5))
    cmds.append(text(x0, ry + 16.5, "Checkerboard: %d x %d inner corners (%d x %d squares), square = %g mm"
                     % (lay["cols"], lay["rows"], sw, sh, sq), 9))
    cmds.append(text(x0, ry + 22.5, "Print at 100%% (Actual size / no scaling); then enter the measured square size in the tracker.", 8))
    return "\n".join(cmds)


def write_pdf(path, lay):
    pw, ph = lay["page_mm"]
    content = pdf_content(lay).encode("latin-1", "replace")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.3f %.3f] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
         % (pw * PT_PER_MM, ph * PT_PER_MM)).encode("ascii"),
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += ("%d 0 obj\n" % i).encode("ascii") + body + b"\nendobj\n"
    xref = len(out)
    out += ("xref\n0 %d\n" % (len(objs) + 1)).encode("ascii")
    out += b"0000000000 65535 f \n"
    for off in offsets[1:]:
        out += ("%010d 00000 n \n" % off).encode("ascii")
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)).encode("ascii")
    with open(path, "wb") as f:
        f.write(out)


def render_png(lay, px_per_mm=PREVIEW_PX_PER_MM):
    """预览 PNG（10 像素/毫米）：同版面，黑格 + 校验尺。不用于精确打印。"""
    pw, ph = lay["page_mm"]
    W, H = int(round(pw * px_per_mm)), int(round(ph * px_per_mm))
    img = np.full((H, W), 255, np.uint8)
    x0, y0 = lay["grid_origin_mm"]
    sw, sh, sq = lay["squares"][0], lay["squares"][1], lay["square_mm"]
    for r in range(sh):
        for c in range(sw):
            if (r + c) % 2 == 0:
                xa, ya = int(round((x0 + c * sq) * px_per_mm)), int(round((y0 + r * sq) * px_per_mm))
                xb, yb = int(round((x0 + (c + 1) * sq) * px_per_mm)), int(round((y0 + (r + 1) * sq) * px_per_mm))
                img[ya:yb, xa:xb] = 0
    rx, ry = lay["ruler_origin_mm"]
    rm = lay["ruler_mm"]
    img[int(round(ry * px_per_mm)):int(round((ry + 0.35) * px_per_mm)),
        int(round(rx * px_per_mm)):int(round((rx + rm) * px_per_mm))] = 0
    n = int(round(rm / 10.0))
    for i in range(n + 1):
        tx = rx + rm * i / n
        hh = 4.0 if i % 5 == 0 else 2.2
        img[int(round((ry - hh) * px_per_mm)):int(round(ry * px_per_mm)),
            int(round((tx - 0.15) * px_per_mm)):int(round((tx + 0.15) * px_per_mm))] = 0
    return img


def verify(png_path, lay, px_per_mm=PREVIEW_PX_PER_MM):
    """读回预览 PNG：尺寸、黑格边界像素位置、角点检测器能认出全部内角点。"""
    buf = np.fromfile(png_path, dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
    assert img is not None, "PNG 读不回来"
    H, W = img.shape[:2]
    assert [W, H] == [int(round(v * px_per_mm)) for v in lay["page_mm"]], "PNG 尺寸不对：%dx%d" % (W, H)
    x0, y0 = lay["grid_origin_mm"]
    sq = lay["square_mm"]
    # 左上角第一格（黑）的中心应为黑；它右边一格中心应为白；网格起点像素位置精确到 0.1 mm
    cx = int(round((x0 + 0.5 * sq) * px_per_mm))
    cy = int(round((y0 + 0.5 * sq) * px_per_mm))
    assert int(img[cy, cx]) == 0, "左上角第一格不是黑格"
    assert int(img[cy, int(round((x0 + 1.5 * sq) * px_per_mm))]) == 255, "第二格不是白格"
    assert int(img[int(round((y0 - 0.5 * sq) * px_per_mm)), cx]) == 255, "棋盘格上方白边不是白的"
    sys.path.insert(0, HERE)
    import calib_cli
    corners, how = calib_cli.detect_corners(img, (lay["cols"], lay["rows"]), "auto")
    assert corners is not None and len(corners) == lay["cols"] * lay["rows"], "检测器认不出 %d×%d 个内角点" % (lay["cols"], lay["rows"])
    pts = np.asarray(corners, float).reshape(lay["rows"], lay["cols"], 2)
    dx = float(np.median(np.diff(pts[:, :, 0], axis=1))) / px_per_mm
    dy = float(np.median(np.diff(pts[:, :, 1], axis=0))) / px_per_mm
    assert abs(dx - sq) < 0.1 and abs(dy - sq) < 0.1, "内角点间距不是 %.2f mm（dx=%.3f dy=%.3f）" % (sq, dx, dy)
    return ("自检通过：%dx%d px 预览、%d 个内角点（%s 检测器）、相邻角点间距 %.2f / %.2f mm（应为 %.1f mm）"
            % (W, H, len(corners), how, dx, dy, sq))


def main(argv=None):
    ap = argparse.ArgumentParser(description="生成可打印的棋盘格（A4 矢量 PDF + PNG 预览）")
    ap.add_argument("--cols", type=int, default=7, help="内角点列数（方格列数 = cols+1）")
    ap.add_argument("--rows", type=int, default=4, help="内角点行数（方格行数 = rows+1）")
    ap.add_argument("--square-mm", type=float, default=20.0, help="每格边长（毫米，按打印 100%% 的实际尺寸）")
    ap.add_argument("--paper", choices=tuple(PAPER_MM), default="A4")
    ap.add_argument("--ruler-mm", type=float, default=100.0)
    ap.add_argument("--out-dir", default=OUT_DIR)
    args = ap.parse_args(argv)
    try:
        lay = layout(args.cols, args.rows, args.square_mm, args.paper, args.ruler_mm)
    except ValueError as e:
        raise SystemExit(str(e))
    os.makedirs(args.out_dir, exist_ok=True)
    stem = "checkerboard_print_%s_%dx%d_%gmm" % (args.paper, args.cols, args.rows, args.square_mm)
    pdf_path = os.path.join(args.out_dir, stem + ".pdf")
    png_path = os.path.join(args.out_dir, stem + ".png")
    json_path = os.path.join(args.out_dir, stem + ".json")
    write_pdf(pdf_path, lay)
    img = render_png(lay)
    ok, enc = cv2.imencode(".png", img)
    if not ok:
        raise SystemExit("PNG 编码失败")
    enc.tofile(png_path)
    meta = dict(lay)
    meta.update({"schema": "dic-print-board/1", "kind": "printable_checkerboard",
                 "pdf": os.path.basename(pdf_path), "png_preview": os.path.basename(png_path),
                 "preview_px_per_mm": PREVIEW_PX_PER_MM,
                 "note": "打印用 PDF：A4 竖版、按 100%% 实际大小、不要缩放。预览 PNG 只有 10 像素/毫米，不用于量尺寸。",
                 "tracking_hint": "在轨迹追踪页填：内角点 %d 列 × %d 行；方格边长填打印后用直尺量到的实际毫米数（名义 %g mm）。"
                     % (args.cols, args.rows, args.square_mm)})
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print("已写：%s（%.1f KB）" % (pdf_path, os.path.getsize(pdf_path) / 1024.0))
    print("已写：%s（%.1f KB）" % (png_path, os.path.getsize(png_path) / 1024.0))
    print("已写：%s" % json_path)
    print("打印用：%s → 打印时选「实际大小 / 100%%」；内角点 %d 列 × %d 行，名义方格 %g mm（页面下方带 %.0f mm 校验尺）"
          % (pdf_path, args.cols, args.rows, args.square_mm, args.ruler_mm))
    print(verify(png_path, lay))
    return 0


if __name__ == "__main__":
    sys.exit(main())