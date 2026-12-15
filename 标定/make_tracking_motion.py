#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成「已知真值」的单向直线移动验证序列（左→右 / 上→下），用于检验轨迹追踪误差。

做法：拿 标定/make_tracking_board.py 生成的 7×4 追踪棋盘格，在 3200×2136 的整屏画布上
从左到右（或从上到下）等间距摆 N 个位置，每张存成 raw/left/P0001.png …，再把每个内角点
在屏幕上的真实像素位置 (corner_px) 与换算后的真实坐标 (corner_mm) 写进 truth.json。

同时写一份「虚拟 1:1 相机」的 calib/calibration.json —— fx=fy=1000/mm_per_px、主点=画面中心、
畸变=0、板面在 Z=1000 mm：这样 1 个屏幕像素正好等于 mm_per_px 毫米（0.073941 mm），
追踪程序照常走 solvePnP 就能把像素位移换算成毫米，与 truth.json 逐角点对账。
注意：这是软件自检用的合成会话，不是真相机照片（不含镜头畸变、噪声、透视）。

用法：
    .venv/Scripts/python.exe 标定/make_tracking_motion.py
    .venv/Scripts/python.exe 标定/make_tracking_motion.py --direction both --states 9
    .venv/Scripts/python.exe 标定/make_tracking_motion.py --direction x --step-px 80
输出默认写到 数据/runs/_truth_左到右 与 数据/runs/_truth_上到下（会话目录，不进 Git）。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import make_tracking_board as mtb          # noqa: E402

Z0_MM = 1000.0
DIR_CN = {"x": "左→右", "y": "上→下"}
DIR_NAME = {"x": "_truth_左到右", "y": "_truth_上到下"}


def make_truth(screen_w=3200, screen_h=2136, cols=7, rows=4, square_px=240, diagonal_in=11.2,
               direction="x", states=9, step_px=None):
    """返回 (imgs, truth, board_meta, calib)。imgs 是 states 张 3200×2136 灰度图。"""
    if direction not in ("x", "y"):
        raise ValueError("direction 只能是 x（左→右）或 y（上→下），收到 %r" % (direction,))
    if states < 2:
        raise ValueError("states 至少 2（收到 %r）" % (states,))
    if cols < 2 or rows < 2:
        raise ValueError("内角点至少 2×2（收到 %d×%d）" % (cols, rows))
    if square_px <= 0 or square_px % 2:
        raise ValueError("方格像素必须是正偶数（收到 %r）" % (square_px,))
    sq = int(square_px)
    sx, sy = cols + 1, rows + 1
    grid_w, grid_h = sx * sq, sy * sq
    mm_per_px = 25.4 * float(diagonal_in) / math.hypot(screen_w, screen_h)
    square_mm = sq * mm_per_px
    # 直接画棋盘格（不经过 make_tracking_board 的「方格数一奇一偶」限制）：
    # 真值验证要能按任意内角点数量生成，追踪程序也不限制奇偶。
    grid = np.full((grid_h, grid_w), 255, np.uint8)
    for r in range(sy):
        for c in range(sx):
            if (r + c) % 2 == 0:
                grid[r * sq:(r + 1) * sq, c * sq:(c + 1) * sq] = 0
    meta = {"cols": cols, "rows": rows, "square_px": sq, "squares": [sx, sy],
            "screen_px": [screen_w, screen_h], "mm_per_px": mm_per_px, "square_mm": square_mm}
    m = {"top": (screen_h - grid_h) // 2, "left": (screen_w - grid_w) // 2}
    # 至少留一格白边（与追踪板本身的白边要求一致）
    if direction == "x":
        lo, hi = sq, screen_w - grid_w - sq
        fixed = m["top"]
    else:
        lo, hi = sq, screen_h - grid_h - sq
        fixed = m["left"]
    if hi <= lo:
        raise ValueError("屏幕 %d×%d 放不下会动的板子（板 %d×%d，每格 %d）" % (screen_w, screen_h, grid_w, grid_h, sq))
    travel_max = hi - lo
    if step_px is None or float(step_px) <= 0:
        step = travel_max / float(states - 1)
    else:
        step = float(step_px)
        if step * (states - 1) > travel_max + 1e-6:
            raise ValueError("step_px=%g × %d 步 = %g px，超过可移动范围 %g px"
                             % (step, states - 1, step * (states - 1), travel_max))
    start = lo + (travel_max - step * (states - 1)) / 2.0
    xs = [int(round(start + i * step)) for i in range(states)]
    cx, cy = screen_w / 2.0, screen_h / 2.0
    fx = fy = Z0_MM / mm_per_px           # 1 个屏幕像素 = mm_per_px 毫米（板在 Z0=1000 mm）

    imgs, files = [], []
    for i, pos in enumerate(xs):
        gx, gy = (pos, fixed) if direction == "x" else (fixed, pos)
        canvas = np.full((screen_h, screen_w), 255, np.uint8)
        canvas[gy:gy + grid_h, gx:gx + grid_w] = grid
        imgs.append(canvas)
        cpx, cmm = [], []
        for r in range(rows):
            for c in range(cols):
                # 像素中心在整数坐标上：黑白格边界落在两列像素之间，坐标是「方格右边界 - 0.5」。
                # 检测器（findChessboardCornersSB）返回的角点也在这个约定下，真值必须同约定才能对账。
                u = gx + (c + 1) * sq - 0.5
                v = gy + (r + 1) * sq - 0.5
                cpx.append([u, v])
                cmm.append([round((u - cx) * mm_per_px, 6), round((v - cy) * mm_per_px, 6), Z0_MM])
        files.append({"index": i, "file": "raw/left/P%04d.png" % (i + 1),
                      "grid_origin_px": [gx, gy], "corner_px": cpx, "corner_mm": cmm})
    truth = {
        "schema": "dic-traj-truth/1", "kind": "linear_motion", "direction": direction,
        "direction_cn": DIR_CN[direction], "states": states,
        "step_px": round(step, 4), "travel_px": round(step * (states - 1), 4),
        "step_mm": round(step * mm_per_px, 6), "travel_mm": round(step * (states - 1) * mm_per_px, 6),
        "screen_px": [screen_w, screen_h], "mm_per_px": mm_per_px, "square_px": sq,
        "square_mm": square_mm, "cols": cols, "rows": rows,
        "virtual_camera": {"fx": fx, "fy": fy, "cx": cx, "cy": cy, "Z0_mm": Z0_MM, "dist": [0, 0, 0, 0, 0]},
        "axis": "x" if direction == "x" else "y",
        "axis_cn": "水平方向" if direction == "x" else "垂直方向",
        "files": files,
        "note": "屏幕整屏图（合成，不是相机照片）；虚拟 1:1 相机下 1 像素 = mm_per_px 毫米；"
                "每个角点的真实像素位置与真值毫米坐标都来自生成位置，不来自检测结果。",
    }
    calib = {
        "schema": "dic-calibration/2", "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": {"session": None, "side_mode": "mono-L", "excluded": [],
                   "pairing": "真值验证合成会话（虚拟 1:1 相机）", "truth_motion": True},
        "board": {"cols": cols, "rows": rows, "square_mm": square_mm,
                  "outer_mm": [round((cols + 1) * square_mm, 4), round((rows + 1) * square_mm, 4)],
                  "source": "truth-motion"},
        "image_size": [screen_w, screen_h],
        "mono": {"L": {"camera_index": None, "fx": fx, "fy": fy, "cx": cx, "cy": cy,
                       "dist": [0.0, 0.0, 0.0, 0.0, 0.0], "rms_px": 0.0,
                       "used_files": [], "per_image_err_px": [], "fx_crossval": None}},
        "stereo": None, "frames": [], "excluded_frames": [], "corner_rejected": [],
        "quality": {"side_mode": "mono-L", "used_frames": 0},
        "grade": {"level": "A", "metric": "mono-L", "value": 0.0,
                  "thresholds": {"A": 0.10, "B": 0.35, "C": 0.50}},
        "virtual_camera": {"note": "合成 1:1 相机（Z0=1000 mm、fx=1000/mm_per_px、D=0）；仅用于真值验证，不是真相机标定",
                           "Z0_mm": Z0_MM, "mm_per_px": mm_per_px},
    }
    return imgs, truth, meta, calib


def write_session(out_dir, imgs, truth, calib):
    left = os.path.join(out_dir, "raw", "left")
    calib_dir = os.path.join(out_dir, "calib")
    os.makedirs(left, exist_ok=True)
    os.makedirs(calib_dir, exist_ok=True)
    for old in os.listdir(left):
        if old.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
            os.remove(os.path.join(left, old))
    for i, img in enumerate(imgs):
        ok, enc = cv2.imencode(".png", img)
        if not ok:
            raise RuntimeError("PNG 编码失败")
        enc.tofile(os.path.join(left, "P%04d.png" % (i + 1)))
    calib = json.loads(json.dumps(calib))
    calib["source"]["session"] = os.path.abspath(out_dir)
    truth = dict(truth)
    truth["session"] = os.path.basename(os.path.normpath(out_dir))
    name = os.path.basename(os.path.normpath(out_dir))
    sj = {"session_id": name, "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
          "session_name": {"current": name, "previous": []},
          "board": {"cols": truth["cols"], "rows": truth["rows"], "square_mm": truth["square_mm"]},
          "capture": {"shot_mode": "L"}, "truth_motion": True,
          "note": "已知真值直线移动验证序列（合成，不是相机照片）：%s，%d 帧，每帧 %s px"
                % (truth["direction_cn"], truth["states"], truth["step_px"])}
    with open(os.path.join(out_dir, "session.json"), "w", encoding="utf-8") as f:
        json.dump(sj, f, ensure_ascii=False, indent=1)
    with open(os.path.join(calib_dir, "calibration.json"), "w", encoding="utf-8") as f:
        json.dump(calib, f, ensure_ascii=False, indent=1)
    with open(os.path.join(out_dir, "truth.json"), "w", encoding="utf-8") as f:
        json.dump(truth, f, ensure_ascii=False, indent=1)


def main(argv=None):
    ap = argparse.ArgumentParser(description="生成已知真值的直线移动验证会话（左→右 / 上→下）")
    ap.add_argument("--direction", choices=("x", "y", "both"), default="both")
    ap.add_argument("--states", type=int, default=9)
    ap.add_argument("--step-px", type=float, default=0.0, help="每步像素（0=自动铺满可移动范围）")
    ap.add_argument("--screen-w", type=int, default=3200)
    ap.add_argument("--screen-h", type=int, default=2136)
    ap.add_argument("--cols", type=int, default=7)
    ap.add_argument("--rows", type=int, default=4)
    ap.add_argument("--square-px", type=int, default=240)
    ap.add_argument("--diagonal-in", type=float, default=11.2)
    ap.add_argument("--out-base", default=os.path.join(ROOT, "数据", "runs"))
    args = ap.parse_args(argv)
    dirs = ("x", "y") if args.direction == "both" else (args.direction,)
    for d in dirs:
        imgs, truth, meta, calib = make_truth(args.screen_w, args.screen_h, args.cols, args.rows,
                                             args.square_px, args.diagonal_in, d, args.states,
                                             args.step_px if args.step_px > 0 else None)
        out = os.path.join(args.out_base, DIR_NAME[d])
        write_session(out, imgs, truth, calib)
        print("已写：%s（%s，%d 帧，每帧 %.1f px = %.3f mm，共走 %.1f px = %.2f mm；%d 个内角点）"
              % (out, truth["direction_cn"], truth["states"], truth["step_px"], truth["step_mm"],
                 truth["travel_px"], truth["travel_mm"], truth["cols"] * truth["rows"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
