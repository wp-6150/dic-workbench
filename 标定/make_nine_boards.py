#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成「平板九宫格随机板」9 张标定板小图（编号 1–9 烧进图片，不随九宫格位置变化）。

每张图（默认 560×380 px，比 tablet.html 的整屏板小，便于平板上九宫格显示）：
  - 白底静区顶部放一个加粗大号数字 1–9，纯黑，居中；
  - 数字下方是一块标准棋盘格（内角点 6×5、每格 44 px），左上/右下黑；
  - 数字画在棋盘格之外的白边静区，findChessboardCornersSB 只认棋盘格，不会被数字带偏。

九宫格程序 nine/index.html 把这 9 张图随机分配到 9 个固定位置（洗牌），
编号是图片本身的属性，走到哪个位置都是同一个编号。

用法：
    .venv/Scripts/python.exe 标定/make_nine_boards.py
    .venv/Scripts/python.exe 标定/make_nine_boards.py --square-px 40 --cols 6 --rows 5

生成的清单 nine_boards.json 记录每张图的编号、棋盘规格与名义方格边长，
物理毫米数以直尺实测为准（与整板约定一致）。
"""
import argparse
import json
import math
import os

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "board", "nine")
NOMINAL_MM_PER_PX = 1 / 13.5  # 与 tablet.html 一致的整毫米名义尺度（13.5 px/mm）


def build(w, h, cols, rows, square_px):
    """产出 9 张 (图, 元数据)。cols/rows 是内角点数，方格数 = 内角点 + 1。"""
    if square_px % 2:
        raise SystemExit("--square-px 必须是偶数（收到 %d）" % square_px)
    squares_w, squares_h = cols + 1, rows + 1
    grid_w, grid_h = squares_w * square_px, squares_h * square_px
    label_h = square_px * 2          # 顶部白边留给编号
    if grid_w > w or grid_h + label_h > h:
        raise SystemExit("棋盘格+编号区 %dx%d 放不进画布 %dx%d" % (grid_w, grid_h + label_h, w, h))
    x0 = (w - grid_w) // 2
    y0 = label_h + (h - label_h - grid_h) // 2

    imgs, metas = [], []
    for n in range(1, 10):
        img = np.full((h, w), 255, np.uint8)
        for r in range(squares_h):
            for c in range(squares_w):
                if (r + c) % 2 == 0:     # 左上黑，与 make_board.py 一致
                    ys, xs = y0 + r * square_px, x0 + c * square_px
                    img[ys:ys + square_px, xs:xs + square_px] = 0
        # 编号：画在棋盘格上方的白边，粗体大号，水平居中
        text = str(n)
        font = cv2.FONT_HERSHEY_SIMPLEX
        scale = min(2.2, (label_h - 8) / 42.0)
        thickness = max(2, int(round(scale * 2.6)))
        (tw, th), _ = cv2.getTextSize(text, font, scale, thickness)
        tx = (w - tw) // 2
        ty = label_h // 2 + th // 2      # 基线，让字大致落在白边中央
        cv2.putText(img, text, (tx, ty), font, scale, 0, thickness, cv2.LINE_8)
        # putText 即使 LINE_8 也会给字形边缘留灰度；整体二值化回纯黑/纯白，编号更干净、不干扰检测
        _, img = cv2.threshold(img, 127, 255, cv2.THRESH_BINARY)
        imgs.append(img)
        metas.append({
            "label": n,
            "file": "board_%d.png" % n,
            "corner_px": [x0, y0],
        })
    meta = {
        "schema": "dic-nine-board/1",
        "count": 9,
        "canvas_px": [w, h],
        "cols": cols,
        "rows": rows,
        "square_px": square_px,
        "squares": [squares_w, squares_h],
        "grid_origin_px": [x0, y0],
        "label_zone_px": [0, label_h],
        "square_mm_nominal": round(square_px * NOMINAL_MM_PER_PX, 3),
        "mm_per_px_nominal": round(NOMINAL_MM_PER_PX, 6),
        "index_rule": "编号 1-9 烧进图片顶部白边；九宫格随机洗牌时编号随图走，不随位置变化",
        "note": "每格真实毫米数以直尺实测为准；编号在棋盘格静区之外，不参与角点检测。",
        "files": metas,
    }
    return imgs, meta


def verify(paths, meta):
    """逐张读回自检：尺寸、纯黑白、编号存在、SB 能检出全部内角点且点距=方格像素。"""
    w, h = meta["canvas_px"]
    cols, rows, sq = meta["cols"], meta["rows"], meta["square_px"]
    checks = []
    for k, path in enumerate(paths):
        buf = np.fromfile(path, dtype=np.uint8)
        img = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
        assert img is not None and img.shape[::-1] == (w, h), "尺寸不对: %s" % path
        vals = set(np.unique(img).tolist())
        assert vals <= {0, 255}, "棋盘图里出现灰度(编号抗锯齿应在棋盘格外): %s %s" % (path, sorted(vals)[:6])
        # 顶部编号区必须有黑像素（编号烧进去了）
        label_h = meta["label_zone_px"][1]
        assert (img[0:label_h, :] < 128).any(), "编号没画出来: %s" % path
        ok, corners = cv2.findChessboardCornersSB(img, (cols, rows), flags=0)
        assert ok, "SB 检不出 %dx%d 内角点: %s" % (cols, rows, path)
        pts = corners.reshape(-1, 2)
        assert len(pts) == cols * rows, "角点数不对: %s" % path
        d = np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2)
        np.fill_diagonal(d, np.inf)
        med = float(np.median(d.min(axis=1)))
        assert abs(med - sq) <= 0.5, "角点间距 %.2f != 方格 %d px: %s" % (med, sq, path)
        checks.append((k + 1, round(med, 2)))
    return checks


def main():
    ap = argparse.ArgumentParser(description="生成平板九宫格随机板的 9 张带编号标定图")
    ap.add_argument("--w", type=int, default=560, help="单张画布宽 px")
    ap.add_argument("--h", type=int, default=380, help="单张画布高 px")
    ap.add_argument("--cols", type=int, default=6, help="内角点数（列）")
    ap.add_argument("--rows", type=int, default=5, help="内角点数（行）")
    ap.add_argument("--square-px", type=int, default=44, help="每格像素（偶数）")
    ap.add_argument("--out-dir", default=OUT_DIR)
    args = ap.parse_args()

    imgs, meta = build(args.w, args.h, args.cols, args.rows, args.square_px)
    os.makedirs(args.out_dir, exist_ok=True)
    paths = []
    for rec, img in zip(meta["files"], imgs):
        p = os.path.join(args.out_dir, rec["file"])
        ok, enc = cv2.imencode(".png", img)
        if not ok:
            raise SystemExit("PNG 编码失败: %s" % p)
        enc.tofile(p)
        paths.append(p)
    with open(os.path.join(args.out_dir, "nine_boards.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    checks = verify(paths, meta)

    t = meta
    print("已写 9 张到 %s" % args.out_dir)
    print("单张 %dx%d px，棋盘格 %dx%d 内角点、每格 %d px（名义 %.2f mm），格网左上角 (%d, %d)" % (
        t["canvas_px"][0], t["canvas_px"][1], t["cols"], t["rows"], t["square_px"],
        t["square_mm_nominal"], t["grid_origin_px"][0], t["grid_origin_px"][1]))
    print("编号 1–9 烧在顶部白边 y=0..%d，棋盘格从 y=%d 起，编号不参与角点检测" % (
        t["label_zone_px"][1], t["grid_origin_px"][1]))
    print("自检通过：" + "；".join("%d号 点距 %.2f px" % c for c in checks))


if __name__ == "__main__":
    main()
