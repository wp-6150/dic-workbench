#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成「单相机棋盘格角点追踪」用的整屏棋盘格图案（PNG + JSON），并读回自检。

用法：
    .venv/Scripts/python.exe 标定/make_tracking_board.py
    .venv/Scripts/python.exe 标定/make_tracking_board.py --cols 7 --rows 4 --square-px 240

和 标定/make_board.py 的区别：
  · 那块（11×8 内角点）是给标定拍照用的；这块是给轨迹追踪用的，默认内角点 7 列 × 4 行 = 8×5 个方格。
    方格的列数与行数一奇一偶 —— 板子转 180° 后黑白互换，检测器不会把「正着」和「倒着」看成同一块，便于跨帧消歧。
  · 图上不写任何文字/编号（会引入假角点）；白边 ≥ 1 格；纯黑 0 / 纯白 255；方格像素为偶数。
  · 物理方格边长由屏幕对角线推算，只是名义值，真实毫米数以尺子量为准。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "board", "tracking")


def build(screen_w=3200, screen_h=2136, cols=7, rows=4, square_px=240, diagonal_in=11.2,
          refresh_hz=60, device="Xiaomi Pad 7 Pro 柔光版"):
    """画一整张屏幕大小的追踪棋盘格。返回 (uint8 灰度图, meta)。参数不合法抛 ValueError。"""
    if not isinstance(square_px, int) or isinstance(square_px, bool) or square_px <= 0 or square_px % 2:
        raise ValueError("方格像素必须是正偶数（收到 %r），否则格子边界落不到整数像素上" % (square_px,))
    if cols < 2 or rows < 2:
        raise ValueError("内角点至少 2×2（收到 %d×%d）" % (cols, rows))
    squares_w, squares_h = cols + 1, rows + 1
    if squares_w % 2 == squares_h % 2:
        raise ValueError("方格数必须一奇一偶（收到 %d×%d 格），这样转 180° 后黑白互换、方向才分得清" % (squares_w, squares_h))
    if screen_w <= 0 or screen_h <= 0 or diagonal_in <= 0:
        raise ValueError("屏幕尺寸与对角线英寸必须为正数")
    grid_w, grid_h = squares_w * square_px, squares_h * square_px
    if grid_w > screen_w or grid_h > screen_h:
        raise ValueError("棋盘格 %d×%d px 放不进屏幕 %d×%d" % (grid_w, grid_h, screen_w, screen_h))
    x0, y0 = (screen_w - grid_w) // 2, (screen_h - grid_h) // 2
    if x0 < square_px or y0 < square_px:
        raise ValueError("白边不够一格：横向 %d px、纵向 %d px，每格 %d px；请减小 --square-px 或 --cols/--rows" % (x0, y0, square_px))

    img = np.full((screen_h, screen_w), 255, np.uint8)
    for r in range(squares_h):
        for c in range(squares_w):
            if (r + c) % 2 == 0:              # 左上角第一格是黑格（与 make_board.py 一致）
                ys, xs = y0 + r * square_px, x0 + c * square_px
                img[ys:ys + square_px, xs:xs + square_px] = 0

    mm_per_px = 25.4 * diagonal_in / math.hypot(screen_w, screen_h)
    square_mm_exact = square_px * mm_per_px
    meta = {
        "kind": "tracking",
        "cols": cols, "rows": rows,
        "square_px": square_px,
        "squares": [squares_w, squares_h],
        "screen_px": [screen_w, screen_h],
        "diagonal_in": diagonal_in,
        "refresh_hz": refresh_hz,
        "device": device,
        "mm_per_px": round(mm_per_px, 6),
        "square_mm": round(square_mm_exact, 2),
        "square_mm_exact": round(square_mm_exact, 4),
        "margins_px": {"left": x0, "right": screen_w - grid_w - x0, "top": y0, "bottom": screen_h - grid_h - y0},
        "quiet_zone_squares": {"x": round(x0 / square_px, 2), "y": round(y0 / square_px, 2)},
        "grid_mm": [round(grid_w * mm_per_px, 1), round(grid_h * mm_per_px, 1)],
        "start_color": "black",
        "note": ("这是给「单相机棋盘格角点追踪」用的整屏图案，不是给标定拍片用的。内角点 %d 列 × %d 行（= %d×%d 个方格，列格数"
                 "与行格数一奇一偶，板子转 180° 后黑白互换，便于跨帧判断方向）；图上不印任何文字或编号，避免假角点；白边各 ≥ 1 格。"
                 "square_mm 是由 %.1f 英寸对角线推算的名义值，真实方格边长请用尺子量屏幕上的方格后填进采集台。使用时整屏 1:1 显示，不要缩放。")
                % (cols, rows, squares_w, squares_h, diagonal_in),
    }
    return img, meta


def verify(png_path, meta):
    """读回刚写的 PNG 自检：尺寸、纯黑白、SB 与经典检测器都认出全部内角点、点距=方格像素、白边≥1 格。"""
    buf = np.fromfile(png_path, dtype=np.uint8)          # 中文路径必须走 imdecode
    img = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
    assert img is not None, "PNG 读不回来：%s" % png_path
    w, h = img.shape[::-1]
    assert [w, h] == list(meta["screen_px"]), "尺寸对不上：%s vs %s" % ([w, h], meta["screen_px"])
    vals = sorted(set(np.unique(img).tolist()))
    assert vals == [0, 255], "图里不止纯黑(0)和纯白(255)：%s" % vals
    pattern = (meta["cols"], meta["rows"])
    n = meta["cols"] * meta["rows"]
    ok, corners = cv2.findChessboardCornersSB(img, pattern, flags=0)
    assert ok, "findChessboardCornersSB 检不出 %d×%d 个内角点" % pattern
    pts = corners.reshape(-1, 2)
    assert len(pts) == n, "SB 角点数不对：%d" % len(pts)
    dist = np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2)
    np.fill_diagonal(dist, np.inf)
    nearest = dist.min(axis=1)
    assert abs(float(np.median(nearest)) - meta["square_px"]) < 0.5, "角点间距不等于方格像素：%.3f" % float(np.median(nearest))
    assert float(nearest.max()) < meta["square_px"] * 1.5, "有角点落单（最近邻超过 1.5 格）"
    sw, sh = meta["squares"]
    assert sw == meta["cols"] + 1 and sh == meta["rows"] + 1, "squares 与 cols/rows 对不上：%d×%d" % (sw, sh)
    assert sw % 2 != sh % 2, "方格数 %d×%d 不是一奇一偶，转 180° 后黑白不互换" % (sw, sh)
    assert meta["quiet_zone_squares"]["x"] >= 1 and meta["quiet_zone_squares"]["y"] >= 1, "白边不足一格"
    mp = meta["margins_px"]
    assert int(img[mp["top"] + meta["square_px"] // 2, mp["left"] + meta["square_px"] // 2]) == 0, "左上角第一格不是黑格"
    assert int(img[mp["top"] + 1, mp["left"] + 1]) == 0 and int(img[mp["top"] - 1, mp["left"] - 1]) == 255, "白边里的像素不是纯白"
    ok2, c2 = cv2.findChessboardCorners(img, pattern, flags=cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE)
    assert ok2, "经典 findChessboardCorners 认不出这块板"
    assert c2 is not None and len(c2.reshape(-1, 2)) == n, "经典检测器角点数不对"
    return ("自检通过：%d×%d 像素、纯黑白、%d 个内角点（SB 与经典检测器都能认出）、最近邻角点间距 %.2f px = 方格 %d px、"
            "白边横向 %.2f 格 / 纵向 %.2f 格") % (w, h, len(pts), float(np.median(nearest)), meta["square_px"],
                                               meta["quiet_zone_squares"]["x"], meta["quiet_zone_squares"]["y"])


def main(argv=None):
    ap = argparse.ArgumentParser(description="生成『单相机棋盘格角点追踪』用的整屏棋盘格图案")
    ap.add_argument("--screen-w", type=int, default=3200)
    ap.add_argument("--screen-h", type=int, default=2136)
    ap.add_argument("--diagonal-in", type=float, default=11.2)
    ap.add_argument("--refresh-hz", type=int, default=60)
    ap.add_argument("--device", default="Xiaomi Pad 7 Pro 柔光版")
    ap.add_argument("--cols", type=int, default=7, help="横向内角点数（方格列数 = cols + 1）")
    ap.add_argument("--rows", type=int, default=4, help="纵向内角点数（方格行数 = rows + 1）")
    ap.add_argument("--square-px", type=int, default=240, help="每个方格的像素边长（正偶数）")
    ap.add_argument("--out-dir", default=OUT_DIR)
    args = ap.parse_args(argv)
    try:
        img, meta = build(args.screen_w, args.screen_h, args.cols, args.rows, args.square_px, args.diagonal_in,
                          args.refresh_hz, args.device)
    except ValueError as e:
        raise SystemExit(str(e))
    os.makedirs(args.out_dir, exist_ok=True)
    stem = "checkerboard_tracking_%dx%d_%dx%d_%dpx" % (args.screen_w, args.screen_h, args.cols, args.rows, args.square_px)
    png_path = os.path.join(args.out_dir, stem + ".png")
    json_path = os.path.join(args.out_dir, stem + ".json")
    ok, enc = cv2.imencode(".png", img)
    if not ok:
        raise SystemExit("PNG 编码失败")
    enc.tofile(png_path)
    meta["png"] = os.path.basename(png_path)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print("已写：%s（%.1f KB）" % (png_path, os.path.getsize(png_path) / 1024.0))
    print("已写：%s" % json_path)
    print("追踪用：内角点 %d 列 × %d 行，方格 %d px（名义 %.2f mm，实测为准）"
          % (meta["cols"], meta["rows"], meta["square_px"], meta["square_mm"]))
    print(verify(png_path, meta))
    return 0


if __name__ == "__main__":
    sys.exit(main())
