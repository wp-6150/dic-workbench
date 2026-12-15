#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成「2×2 棋盘格」角点追踪标靶组：5 张 3200×2136 的整屏图，小棋盘在屏幕上从左到右 5 个位置。

用法：
    .venv/Scripts/python.exe 标定/make_tracking_set.py
    .venv/Scripts/python.exe 标定/make_tracking_set.py --square-px 200 --states 5

「2×2 格」= 2 列 × 2 行方格（左上、右下黑，右上、左下白），只有 1 个内角点，就是方块正中心
那个黑白交叉点（X 形）。它太小，不能做标定板（findChessboardCorners 至少要 2×2 个内角点），
所以另配一块「标定用的棋盘格」（标定/board/checkerboard_3200x2136_10x7_128px.png）。
图片上故意不写任何文字/编号，免得多出假角点；位置记录写进同目录 tracking_2x2.json。
"""
import argparse
import json
import math
import os

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "board", "tracking_2x2")


def build(screen_w, screen_h, square_px, states, diagonal_in):
    if square_px % 2:
        raise SystemExit("--square-px 必须是偶数（收到 %d）" % square_px)
    if states < 2:
        raise SystemExit("--states 至少 2（收到 %d）" % states)
    block = 2 * square_px
    x_first = 2 * square_px          # 方块最左时，左边留一格白边
    x_last = screen_w - 2 * square_px
    if x_last <= x_first:
        raise SystemExit("屏幕上放不下：方格 %d px 太大" % square_px)
    cy = screen_h // 2
    xs = [int(round(x_first + (x_last - x_first) * i / (states - 1))) for i in range(states)]
    mm_per_px = 25.4 * diagonal_in / math.hypot(screen_w, screen_h)

    imgs = []
    for cx in xs:
        img = np.full((screen_h, screen_w), 255, np.uint8)
        x0, y0 = cx - square_px, cy - square_px
        for r in range(2):
            for c in range(2):
                if (r + c) % 2 == 0:     # 左上、右下黑
                    ys, xs_ = y0 + r * square_px, x0 + c * square_px
                    img[ys:ys + square_px, xs_:xs_ + square_px] = 0
        imgs.append(img)
    meta = {
        "schema": "dic-tracking-target/1",
        "screen_px": [screen_w, screen_h],
        "diagonal_in": diagonal_in,
        "mm_per_px": round(mm_per_px, 6),
        "target": {
            "pattern": "2x2 checkerboard squares (top-left + bottom-right black; top-right + bottom-left white)",
            "square_px": square_px,
            "square_mm": round(square_px * mm_per_px, 2),
            "block_px": block,
            "block_mm": round(block * mm_per_px, 2),
            "inner_corners": 1,
            "tracked_corner": "block center: X-junction where the four squares meet",
        },
        "states": states,
        "spacing_px": round((x_last - x_first) / (states - 1), 2),
        "travel_px": x_last - x_first,
        "travel_mm": round((x_last - x_first) * mm_per_px, 1),
        "note": "图片上不写文字编号，避免假角点；显示时整屏 1:1，不要缩放。"
                "2×2 格只有 1 个内角点，不能用来标定；标定请用 checkerboard_3200x2136_10x7_128px.png。",
        "files": [],
    }
    for i, (cx, img) in enumerate(zip(xs, imgs)):
        fn = "tracking_2x2_%02d.png" % (i + 1)
        meta["files"].append({
            "file": fn, "index": i + 1,
            "corner_px": [cx, cy],
            "corner_from_screen_center_px": [cx - screen_w // 2, cy - screen_h // 2],
            "corner_from_screen_center_mm": [round((cx - screen_w / 2.0) * mm_per_px, 1),
                                             round((cy - screen_h / 2.0) * mm_per_px, 1)],
            "block_bbox_px": [cx - square_px, cy - square_px, cx + square_px, cy + square_px],
        })
    return imgs, meta


def verify(files, meta):
    s = meta["target"]["square_px"]
    checks = []
    for k, rec in enumerate(meta["files"]):
        buf = np.fromfile(files[k], dtype=np.uint8)
        img = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
        assert img is not None and img.shape[::-1] == tuple(meta["screen_px"]), "尺寸不对：%s" % files[k]
        assert set(np.unique(img).tolist()) == {0, 255}, "不是纯黑白：%s" % files[k]
        cx, cy = rec["corner_px"]
        x0, y0, x1, y1 = rec["block_bbox_px"]
        ys, xs = np.where(img == 0)
        assert (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1) == (x0, y0, x1, y1), "黑格外框不对：%s" % files[k]
        # 中心交叉点四个象限的颜色：左上黑、右上白、左下白、右下黑
        assert img[cy - 1, cx - 1] == 0 and img[cy - 1, cx] == 255 and img[cy, cx - 1] == 255 and img[cy, cx] == 0, \
            "中心不是 X 形交叉点：%s" % files[k]
        # 角点检测器（Shi-Tomasi）能在中心附近找到它
        roi = img[cy - s - 30:cy + s + 30, cx - s - 30:cx + s + 30]
        corners = cv2.goodFeaturesToTrack(roi, maxCorners=40, qualityLevel=0.01, minDistance=8, blockSize=5)
        assert corners is not None, "中心附近检不出角点：%s" % files[k]
        pts = corners.reshape(-1, 2) + np.array([cx - s - 30, cy - s - 30], float)
        dist = np.hypot(pts[:, 0] - cx, pts[:, 1] - cy)
        assert dist.min() < 1.5, "中心交叉点没被检出（最近角点距中心 %.1f px）：%s" % (dist.min(), files[k])
        checks.append((rec["index"], cx, cy, float(dist.min())))
        assert k == 0 or cx > meta["files"][k - 1]["corner_px"][0], "位置没有从左到右排"
    return checks


def contact_sheet(imgs, meta, path, scale=0.25):
    w, h = int(round(meta["screen_px"][0] * scale)), int(round(meta["screen_px"][1] * scale))
    bar = 30
    canvas = np.full((len(imgs) * (h + bar) + 10, w + 20, 3), 245, np.uint8)
    font = cv2.FONT_HERSHEY_SIMPLEX
    for i, img in enumerate(imgs):
        th = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
        y = 10 + i * (h + bar)
        cv2.putText(canvas, "state %d   corner at (%d, %d) screen px" % (
            i + 1, meta["files"][i]["corner_px"][0], meta["files"][i]["corner_px"][1]),
            (12, y + 20), font, 0.55, (30, 30, 30), 1, cv2.LINE_AA)
        canvas[y + bar:y + bar + h, 10:10 + w] = cv2.cvtColor(th, cv2.COLOR_GRAY2BGR)
    ok, enc = cv2.imencode(".png", canvas)
    if ok:
        enc.tofile(path)


def main():
    ap = argparse.ArgumentParser(description="生成 2×2 棋盘格角点追踪标靶组（整屏 3200×2136）")
    ap.add_argument("--screen-w", type=int, default=3200)
    ap.add_argument("--screen-h", type=int, default=2136)
    ap.add_argument("--diagonal-in", type=float, default=11.2)
    ap.add_argument("--square-px", type=int, default=200, help="每个方格占多少屏幕像素（偶数）")
    ap.add_argument("--states", type=int, default=5, help="位置/图片总数（默认 5：最左、最右各一个，中间 3 个）")
    ap.add_argument("--out-dir", default=OUT_DIR)
    args = ap.parse_args()

    imgs, meta = build(args.screen_w, args.screen_h, args.square_px, args.states, args.diagonal_in)
    os.makedirs(args.out_dir, exist_ok=True)
    paths = []
    for rec, img in zip(meta["files"], imgs):
        p = os.path.join(args.out_dir, rec["file"])
        ok, enc = cv2.imencode(".png", img)
        if not ok:
            raise SystemExit("PNG 编码失败")
        enc.tofile(p)
        paths.append(p)
    with open(os.path.join(args.out_dir, "tracking_2x2.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    contact_sheet(imgs, meta, os.path.join(args.out_dir, "tracking_2x2_sheet.png"))
    checks = verify(paths, meta)

    t = meta["target"]
    print("已写 %d 张：%s" % (len(paths), args.out_dir))
    print("2×2 格：每格 %d px ≈ %.2f mm；整块 %d px ≈ %.2f mm；内角点只有 1 个 = 方块正中心" % (
        t["square_px"], t["square_mm"], t["block_px"], t["block_mm"]))
    print("共 %d 个位置：x = %s（屏幕像素，y=%d 垂直居中）；步距 %.0f px ≈ %.1f mm；总行程 %d px ≈ %.1f mm" % (
        meta["states"], "、".join(str(r["corner_px"][0]) for r in meta["files"]),
        meta["files"][0]["corner_px"][1], meta["spacing_px"], meta["spacing_px"] * meta["mm_per_px"],
        meta["travel_px"], meta["travel_mm"]))
    for rec in meta["files"]:
        print("  %s: 角点在屏幕 (%d, %d) px，离屏幕中心 (%+.1f, %+.1f) mm" % (
            rec["file"], rec["corner_px"][0], rec["corner_px"][1],
            rec["corner_from_screen_center_mm"][0], rec["corner_from_screen_center_mm"][1]))
    print("自检通过：" + "；".join("%s 中心(%.0f,%.0f) 检出偏差 %.2f px" % c for c in checks))


if __name__ == "__main__":
    main()
