#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""按屏幕参数生成一整张「整屏显示」的棋盘格标定板，同时写出采集台要填的 cols / rows / square_mm。

用法：
    .venv/Scripts/python.exe 标定/make_board.py
    .venv/Scripts/python.exe 标定/make_board.py --cols 10 --rows 7 --square-px 200

--cols / --rows 是内角点数（就是 findChessboardCorners 的 patternSize），不是方格数：
方格数 = 内角点数 + 1。--square-px 是每个方格占多少屏幕像素，必须为偶数：格子边界落在整数像素上，
显示时不缩放才不会有灰边。白边（静区）至少留一格，否则角点检测器会找不到板边。
物理边长由屏幕对角线推算（名义值），真实毫米数以尺子量出来的为准，填进采集台。
"""
import argparse
import json
import math
import os

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "board")


def build(screen_w, screen_h, cols, rows, square_px, diagonal_in, refresh_hz,
          device="Xiaomi Pad 7 Pro 柔光版"):
    if square_px % 2:
        raise SystemExit("--square-px 必须是偶数（收到 %d）" % square_px)
    if cols < 2 or rows < 2:
        raise SystemExit("内角点至少 2×2（收到 %d×%d）" % (cols, rows))
    squares_w, squares_h = cols + 1, rows + 1
    grid_w, grid_h = squares_w * square_px, squares_h * square_px
    if grid_w > screen_w or grid_h > screen_h:
        raise SystemExit("棋盘格 %d×%d px 放不进屏幕 %d×%d" % (grid_w, grid_h, screen_w, screen_h))
    x0 = (screen_w - grid_w) // 2
    y0 = (screen_h - grid_h) // 2
    margin_x, margin_y = x0, y0
    if margin_x < square_px or margin_y < square_px:
        raise SystemExit("白边不够一格：横向 %d px、纵向 %d px，每格 %d px；请减小 --square-px 或 --cols/--rows"
                         % (margin_x, margin_y, square_px))

    img = np.full((screen_h, screen_w), 255, np.uint8)
    for r in range(squares_h):
        for c in range(squares_w):
            if (r + c) % 2 == 0:          # 左上角第一格是黑格（OpenCV 样例的顺序）
                ys, xs = y0 + r * square_px, x0 + c * square_px
                img[ys:ys + square_px, xs:xs + square_px] = 0

    mm_per_px = 25.4 * diagonal_in / math.hypot(screen_w, screen_h)
    square_mm_exact = square_px * mm_per_px
    meta = {
        "cols": cols,
        "rows": rows,
        "square_mm": round(square_mm_exact, 1),
        "square_mm_exact": round(square_mm_exact, 4),
        "square_px": square_px,
        "squares": [squares_w, squares_h],
        "screen_px": [screen_w, screen_h],
        "diagonal_in": diagonal_in,
        "refresh_hz": refresh_hz,
        "device": device,
        "mm_per_px": round(mm_per_px, 6),
        "margins_px": {"left": x0, "right": screen_w - grid_w - x0,
                       "top": y0, "bottom": screen_h - grid_h - y0},
        "quiet_zone_squares": {"x": round(margin_x / square_px, 2), "y": round(margin_y / square_px, 2)},
        "grid_mm": [round(grid_w * mm_per_px, 1), round(grid_h * mm_per_px, 1)],
        "start_color": "black",
        "note": "cols/rows 是内角点数，方格数=内角点+1；square_mm 是由 11.2 英寸对角线推算的名义值，"
                "实物毫米数以尺子量出的为准。整屏 1:1 显示，不要缩放。",
    }
    return img, meta


def verify(png_path, meta):
    """读回刚写的 PNG 自检：尺寸、只含黑白、白边够一格、SB 能检出全部内角点且点距等于方格像素。"""
    buf = np.fromfile(png_path, dtype=np.uint8)
    img = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
    assert img is not None, "PNG 读不回来"
    w, h = img.shape[::-1]
    assert [w, h] == meta["screen_px"], "尺寸对不上：%s vs %s" % ([w, h], meta["screen_px"])
    vals = set(np.unique(img).tolist())
    assert vals == {0, 255}, "图里不止黑(0)和白(255)：%s" % sorted(vals)
    ok, corners = cv2.findChessboardCornersSB(img, (meta["cols"], meta["rows"]), flags=0)
    assert ok, "findChessboardCornersSB 检不出 %d×%d 内角点" % (meta["cols"], meta["rows"])
    pts = corners.reshape(-1, 2)
    assert len(pts) == meta["cols"] * meta["rows"], "角点数不对：%d" % len(pts)
    # 相邻内角点间距 = square_px：取每点到最近邻的距离，中位数应等于方格像素（容差 0.5 px）
    dist = np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2)
    np.fill_diagonal(dist, np.inf)
    nearest = dist.min(axis=1)
    assert abs(float(np.median(nearest)) - meta["square_px"]) < 0.5, "角点间距不等于方格像素：%s" % np.median(nearest)
    assert float(nearest.max()) < meta["square_px"] * 1.5, "有角点落单（最近邻超过 1.5 格）"
    assert meta["quiet_zone_squares"]["x"] >= 1 and meta["quiet_zone_squares"]["y"] >= 1, "白边不足一格"
    # 经典检测器也认一遍（采集台 auto 模式先 SB 后经典）
    ok2, _ = cv2.findChessboardCorners(img, (meta["cols"], meta["rows"]), flags=cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE)
    assert ok2, "经典 findChessboardCorners 认不出这块板"
    return "自检通过：%dx%d 像素、纯黑白、%d 个内角点（SB 与经典检测器都能认出）、格子 %d px、白边横向 %.2f 格 / 纵向 %.2f 格" % (
        w, h, len(pts), meta["square_px"], meta["quiet_zone_squares"]["x"], meta["quiet_zone_squares"]["y"])


def main():
    ap = argparse.ArgumentParser(description="生成整屏显示的棋盘格标定板（小米平板 7 Pro 柔光版 11.2 英寸 3200x2136）")
    ap.add_argument("--screen-w", type=int, default=3200)
    ap.add_argument("--screen-h", type=int, default=2136)
    ap.add_argument("--diagonal-in", type=float, default=11.2)
    ap.add_argument("--refresh-hz", type=int, default=60)
    ap.add_argument("--device", default="Xiaomi Pad 7 Pro 柔光版")
    ap.add_argument("--cols", type=int, default=11, help="横向内角点数")
    ap.add_argument("--rows", type=int, default=8, help="纵向内角点数")
    ap.add_argument("--square-px", type=int, default=184, help="每个方格的像素边长（偶数）")
    ap.add_argument("--out-dir", default=OUT_DIR)
    args = ap.parse_args()

    img, meta = build(args.screen_w, args.screen_h, args.cols, args.rows, args.square_px,
                      args.diagonal_in, args.refresh_hz, args.device)
    os.makedirs(args.out_dir, exist_ok=True)
    stem = "checkerboard_%dx%d_%dx%d_%dpx" % (args.screen_w, args.screen_h, args.cols, args.rows, args.square_px)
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
    print("采集台要填：内角点 %d 列 × %d 行，方格边长 %.1f mm（名义值，%d px × %.5f mm/px = %.3f mm，量实物为准）"
          % (meta["cols"], meta["rows"], meta["square_mm"], meta["square_px"], meta["mm_per_px"], meta["square_mm_exact"]))
    print("棋盘格 %d×%d 格 = %.0f×%.0f px，屏幕 %d×%d，白边左右 %d px / 上下 %d px（%.2f / %.2f 格）；物理格网约 %.1f×%.1f mm"
          % (meta["squares"][0], meta["squares"][1], meta["squares"][0] * meta["square_px"],
             meta["squares"][1] * meta["square_px"], args.screen_w, args.screen_h,
             meta["margins_px"]["left"], meta["margins_px"]["top"],
             meta["quiet_zone_squares"]["x"], meta["quiet_zone_squares"]["y"], meta["grid_mm"][0], meta["grid_mm"][1]))
    print(verify(png_path, meta))


if __name__ == "__main__":
    main()
