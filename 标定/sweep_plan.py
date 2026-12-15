#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""按真实标定出来的相机参数，算「棋盘格最左 → 最右、中间 5 个状态」的 7 个拍摄位置。

用法：
    .venv/Scripts/python.exe 标定/sweep_plan.py
    .venv/Scripts/python.exe 标定/sweep_plan.py --board <板.json> --calib <calibration.json> --depth 1160

怎么算的：把平板当成一块垂直于左相机光轴、距离 depth 毫米的平面；
「板子占的地方」= 棋盘格四周再加一格白边（角点检测器要的白边）。
要求这整块地方在 7 个状态下都完整落在左右两台相机的画面里：
  · 状态 1：板子贴住共同视野的最左边；状态 7：贴住最右边；中间 5 个等分。
  · 板子的高度放在「左右相机共同看得到」的上下正中间（主点不一定在画面正中央，所以不能按画面中心放）。
  · 相邻状态重叠 = 两个状态还共有的角点范围（拿来判断角点追踪会不会断）。
  · 倾斜余量 = 每个状态还能俯仰 / 偏航 / 滚转多少度而不出画面。
只用标定文件里的 K、畸变、R、T；相机或镜头动过就重新标定后重跑本脚本。
"""
import argparse
import glob
import json
import math
import os

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BOARD_DIR = os.path.join(HERE, "board")


def newest_calib():
    """挑最近一次「左右都有、带双目外参」的标定结果；只有单目的旧文件跳过。"""
    cands = sorted(glob.glob(os.path.join(ROOT, "数据", "runs", "*", "calib", "calibration.json")),
                   key=os.path.getmtime, reverse=True)
    for p in cands:
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        if all(k in (d.get("mono") or {}) for k in ("L", "R")) and (d.get("stereo") or {}).get("T_mm"):
            return p
    raise SystemExit("没找到「左+右+双目外参」齐全的 calibration.json，请用 --calib 指定")


def load_calib(path):
    d = json.load(open(path, encoding="utf-8"))
    mono, st = d["mono"], d["stereo"]

    def K(m):
        return np.array([[m["fx"], 0, m["cx"]], [0, m["fy"], m["cy"]], [0, 0, 1.0]])

    return {
        "path": path,
        "size": tuple(d["image_size"]),
        "KL": K(mono["L"]), "KR": K(mono["R"]),
        "dL": np.array(mono["L"]["dist"], float), "dR": np.array(mono["R"]["dist"], float),
        "fxL": float(mono["L"]["fx"]),
        "R": np.array(st["R"], float), "T": np.array(st["T_mm"], float).reshape(3, 1),
        "baseline_mm": float(st.get("baseline_mm") or 0.0),
    }


def project(cam, P, side):
    """P: (N,3) 左相机坐标系下的点（X 向右、Y 向下、Z 向前），返回该侧像素坐标 (N,2)。"""
    Xc = P if side == "L" else (cam["R"] @ P.T + cam["T"]).T
    img, _ = cv2.projectPoints(np.ascontiguousarray(Xc, np.float64), np.zeros(3), np.zeros(3),
                               cam["K" + side], cam["d" + side])
    return img.reshape(-1, 2)


def inside(cam, px):
    W, H = cam["size"]
    return (px[:, 0] >= 0) & (px[:, 0] <= W - 1) & (px[:, 1] >= 0) & (px[:, 1] <= H - 1)


def both_inside(cam, P):
    return inside(cam, project(cam, P, "L")) & inside(cam, project(cam, P, "R"))


def footprint_perimeter(fw, fh, n_side=40):
    """板子占地的外框上的一圈点（3 维，板面 z=0，中心在原点）。"""
    us = np.linspace(-fw / 2, fw / 2, n_side)
    vs = np.linspace(-fh / 2, fh / 2, n_side)
    z = np.zeros(n_side)
    parts = [np.stack([us, -fh / 2 + z, z], 1), np.stack([us, fh / 2 + z, z], 1),
             np.stack([-fw / 2 + z, vs, z], 1), np.stack([fw / 2 + z, vs, z], 1)]
    return np.concatenate(parts, 0)


def rot(axis, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    if axis == "pitch":      # 绕 x 轴（上下仰俯）
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if axis == "yaw":        # 绕 y 轴（左右偏转）
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])   # roll 绕 z 轴（画面内旋转）


def tilt_limit(cam, per, cx, cy, depth, axis, limit=60.0, step=0.5):
    ok_ang = 0.0
    a = 0.0
    while a <= limit + 1e-9:
        P = per @ rot(axis, a).T
        P = P + np.array([cx, cy, depth])
        if not both_inside(cam, P).all():
            break
        ok_ang = a
        a += step
    return ok_ang


def draw_plan(cam, states, cy, depth, png_path, title):
    W, H = cam["size"]
    s = 0.5
    w2, h2 = int(round(W * s)), int(round(H * s))
    pad, bar = 24, 34
    canvas = np.full((2 * (h2 + bar) + pad, w2 + 2 * pad, 3), 255, np.uint8)
    colors = [(0, 0, 220), (0, 120, 230), (0, 170, 80), (170, 110, 0),
              (200, 60, 130), (130, 60, 200), (40, 40, 40)]
    for row, side in enumerate(("L", "R")):
        y0 = pad + row * (h2 + bar)
        cv2.putText(canvas, "%s camera (%dx%d)  %s" % (side, W, H, title),
                    (pad, y0 + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (20, 20, 20), 1, cv2.LINE_AA)
        top = y0 + bar
        cv2.rectangle(canvas, (pad, top), (pad + w2 - 1, top + h2 - 1), (180, 180, 180), 1)
        hw, hh = states[0]["foot_w_mm"] / 2.0, states[0]["foot_h_mm"] / 2.0
        quad = np.array([[-hw, -hh, 0], [hw, -hh, 0], [hw, hh, 0], [-hw, hh, 0]], float)
        off = np.array([pad, top], float)
        for i, st in enumerate(states):
            cx = st["center_x_mm"]
            Q = quad + np.array([cx, cy, depth])
            qpx = project(cam, Q, side) * s + off
            idx = np.round(qpx).astype(np.int32)
            cv2.polylines(canvas, [idx], True, colors[i % len(colors)], 3)
            cv2.putText(canvas, str(i + 1), (int(idx[0][0]) + 6, int(idx[0][1]) + 22),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, colors[i % len(colors)], 2, cv2.LINE_AA)
    ok, enc = cv2.imencode(".png", canvas)
    if ok:
        enc.tofile(png_path)


def main():
    ap = argparse.ArgumentParser(description="算左右扫掠的拍摄位置表")
    ap.add_argument("--board", default=os.path.join(BOARD_DIR, "checkerboard_3200x2136_10x7_128px.json"))
    ap.add_argument("--calib", default="")
    ap.add_argument("--depth", type=float, default=1160.0, help="板子到左相机的距离（毫米）")
    ap.add_argument("--states", type=int, default=7, help="总状态数（最左 + 中间 + 最右）")
    ap.add_argument("--edge-margin-mm", type=float, default=0.0,
                    help="两端各留多少毫米不贴近边缘（留了才有倾斜余量；0=贴边）")
    ap.add_argument("--out-dir", default=BOARD_DIR)
    args = ap.parse_args()

    b = json.load(open(args.board, encoding="utf-8"))
    cols, rows, sq_mm = int(b["cols"]), int(b["rows"]), float(b["square_mm"])
    sq_px = int(b["square_px"])
    grid_w, grid_h = (cols + 1) * sq_mm, (rows + 1) * sq_mm
    foot_w, foot_h = grid_w + 2 * sq_mm, grid_h + 2 * sq_mm    # 棋盘格 + 四周各一格白边
    corner_span = (cols - 1) * sq_mm                           # 首尾内角点之间的横向长度

    calib_path = args.calib or newest_calib()
    cam = load_calib(calib_path)
    W, H = cam["size"]
    per = footprint_perimeter(foot_w, foot_h)
    depth = args.depth

    # 先在 x=0 处找「两台相机共同看得到」的上下范围，板子垂直居中放（主点不在画面中心也不怕）
    ys = np.arange(-250.0, 250.0 + 1e-9, 0.5)
    ymask = np.array([bool(both_inside(cam, np.array([[0.0, y, depth]])).all()) for y in ys])
    if not ymask.any():
        raise SystemExit("这个距离上左右相机没有共同视野：depth=%.0f mm" % depth)
    y_lo, y_hi = float(ys[ymask].min()), float(ys[ymask].max())
    cy = round((y_lo + y_hi) / 2.0, 1)

    # 板中心放在 y=cy 平面里，找左右都能完整放下整块板（含一格白边）的 x 范围
    xs = np.arange(-400.0, 400.0 + 1e-9, 1.0)
    xmask = []
    for x in xs:
        P = per + np.array([x, cy, depth])
        xmask.append(bool(both_inside(cam, P).all()))
    xs_ok = xs[np.array(xmask)]
    if len(xs_ok) == 0:
        raise SystemExit("这个距离上整块板（含白边 %.1f×%.1f mm）在双目的共同画面里放不下：depth=%.0f mm，"
                         "共同视野约 %.1f×%.1f mm" % (foot_w, foot_h, depth, xs[ymask].max() - xs[ymask].min(), y_hi - y_lo))
    x_min, x_max = float(xs_ok.min()) + args.edge_margin_mm, float(xs_ok.max()) - args.edge_margin_mm
    if x_max <= x_min:
        raise SystemExit("两端各留 %.1f mm 之后没有可移动的余量了（总共才 %.1f mm）"
                         % (args.edge_margin_mm, float(xs_ok.max() - xs_ok.min())))
    travel = x_max - x_min
    n = args.states
    centers = [x_min + travel * i / (n - 1) for i in range(n)]
    step = travel / (n - 1)

    states = []
    for i, cx in enumerate(centers):
        pL = project(cam, np.array([[cx, cy, depth]]), "L")[0]
        pR = project(cam, np.array([[cx, cy, depth]]), "R")[0]
        states.append({
            "state": i + 1,
            "center_x_mm": round(cx, 1),
            "center_y_mm": cy,
            "center_L_px": [round(float(pL[0]), 1), round(float(pL[1]), 1)],
            "center_R_px": [round(float(pR[0]), 1), round(float(pR[1]), 1)],
            "overlap_with_prev_corner_frac": None if i == 0 else round(1.0 - step / corner_span, 3),
            "foot_w_mm": round(foot_w, 1), "foot_h_mm": round(foot_h, 1),
        })

    tilt = {}
    for axis in ("pitch", "yaw", "roll"):
        vals = [tilt_limit(cam, per, cx, cy, depth, axis) for cx in centers]
        tilt[axis] = {"min_deg": min(vals), "center_state_deg": vals[n // 2], "per_state_deg": vals}

    stamp = "%dx%d_%dpx_%dmm" % (cols, rows, sq_px, int(round(depth)))
    os.makedirs(args.out_dir, exist_ok=True)
    out_json = os.path.join(args.out_dir, "sweep_plan_%s.json" % stamp)
    out_png = os.path.join(args.out_dir, "sweep_plan_%s.png" % stamp)
    plan = {
        "schema": "dic-sweep-plan/1",
        "board_json": os.path.basename(args.board),
        "board": {"cols": cols, "rows": rows, "square_mm": sq_mm, "square_px": sq_px,
                  "grid_mm": [round(grid_w, 1), round(grid_h, 1)],
                  "foot_w_mm": round(foot_w, 1), "foot_h_mm": round(foot_h, 1),
                  "corner_span_mm": round(corner_span, 1)},
        "calib_json": calib_path,
        "image_size": [W, H],
        "depth_mm": depth,
        "board_center_y_mm": cy,
        "states_total": n,
        "valid_center_x_mm": [round(x_min, 1), round(x_max, 1)],
        "travel_mm": round(travel, 1),
        "travel_px_L": round(travel * cam["fxL"] / depth, 1),
        "step_mm": round(step, 2),
        "overlap_corner_frac": round(1.0 - step / corner_span, 3),
        "states": states,
        "max_tilt_deg": {k: {"min_over_states": v["min_deg"], "center_state": v["center_state_deg"]} for k, v in tilt.items()},
        "tilt_per_state_deg": {k: v["per_state_deg"] for k, v in tilt.items()},
        "notes": [
            "center_x_mm 是板中心相对左相机光轴的横向位置（毫米），0=左相机画面光轴；center_y_mm 是上下位置（正=画面下方）。",
            "实际拍摄按预览里板的白边贴住共同画面左右边缘来找状态 1/7，中间 5 个等分；上下让板子居中。",
            "foot_w/h 是棋盘格 + 四周各一格白边；左右相机都要完整看到这块范围。",
            "只用标定文件里的 K / 畸变 / R / T；相机或镜头动过要重标后重跑。",
        ],
    }
    json.dump(plan, open(out_json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    draw_plan(cam, states, cy, depth, out_png,
              "%dx%d inner corners, %.1fmm/sq, depth %.0fmm, %d states" % (cols, rows, sq_mm, depth, n))

    print("相机参数：%s" % calib_path)
    print("板：内角点 %d×%d、格 %.1f mm、格网 %.1f×%.1f mm、加一格白边后占 %.1f×%.1f mm"
          % (cols, rows, sq_mm, grid_w, grid_h, foot_w, foot_h))
    point_x = xs[np.array([bool(both_inside(cam, np.array([[x, cy, depth]])).all()) for x in xs])]
    print("距离 %.0f mm：左右共同视野约 %.1f mm 宽 × %.1f mm 高；板中心放 y=%+.1f mm"
          % (depth, float(point_x.max() - point_x.min()), y_hi - y_lo, cy))
    print("板中心可放 x = %.1f … %.1f mm，左右可动 %.1f mm（左画幅约 %.0f px），每步 %.1f mm，相邻状态角点重叠 %.0f%%"
          % (x_min, x_max, travel, travel * cam["fxL"] / depth, step, plan["overlap_corner_frac"] * 100))
    print("状态  板中心 x(mm)   左相机中心(px)        右相机中心(px)        与上一状态角点重叠")
    for i, s in enumerate(states):
        ov = "—" if i == 0 else "%.0f%%" % (s["overlap_with_prev_corner_frac"] * 100)
        print("  %d    %+8.1f      (%7.1f, %6.1f)    (%7.1f, %6.1f)     %s"
              % (s["state"], s["center_x_mm"], s["center_L_px"][0], s["center_L_px"][1],
                 s["center_R_px"][0], s["center_R_px"][1], ov))
    print("还能倾斜多少度（7 个状态里最紧的那个 / 中间状态）：俯仰 %.0f° / %.0f°，偏航 %.0f° / %.0f°，滚转 %.0f° / %.0f°"
          % (tilt["pitch"]["min_deg"], tilt["pitch"]["center_state_deg"],
             tilt["yaw"]["min_deg"], tilt["yaw"]["center_state_deg"],
             tilt["roll"]["min_deg"], tilt["roll"]["center_state_deg"]))
    print("已写：%s" % out_json)
    print("已写：%s" % out_png)


if __name__ == "__main__":
    main()
