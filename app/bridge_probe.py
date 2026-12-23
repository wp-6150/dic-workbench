# -*- coding: utf-8 -*-
"""实验五 · 测头识别与按列加权（纯计算：只吃灰度图 / 角点坐标，不碰文件与网络）。

三步：
  1. detect_probe(gray)：在图像里找百分表测头（金属探杆的高光区），给出外接框与中心坐标；
  2. pick_columns(corners, cols, rows, probe)：从测头中心沿垂直向上找最近的内角点 → 它所在的列是
     中心列；取中心列与左右相邻列（缺哪列就只用实际存在的那几列）；
  3. distance_weights(mean_us, probe_x)：按「该列平均横坐标 − 测头中心横坐标」的水平距离做
     平方反比归一化加权（非线性，距离越近权重越大）：w_i = (1/d_i²) ÷ Σ(1/d_j²)；某列距离为 0 时它独占权重。
     不用线性权重：梁的挠度沿梁不是直线（等强度悬臂梁近似二次抛物线），按距离线性分摊会低估近处那列。
"""
from __future__ import annotations

import math

import cv2
import numpy as np

BRIGHT_FLOOR = 140        # 亮阈值下限（这些照片偏暗，金属高光在 200 以上）
BRIGHT_CEIL = 200         # 亮阈值上限（画面整体很亮时也不至于把亮墙当探杆）
COMP_MIN_AREA = 30        # 单个高光块最少像素
COMP_MAX_W = 70           # 探杆单块最大宽度（像素）
COMP_MIN_H = 12           # 单块最小高度
COMP_ASPECT = 1.6         # 高 / 宽 至少这么大，才算竖直的杆状反光
CLUSTER_DX = 28.0         # 同一根杆上的高光块，横坐标相差不超过这么多像素
MIN_SPAN = 120            # 整根探杆竖向跨度下限（像素）
MIN_PARTS = 2             # 至少由两块反光拼成（实拍里探杆被夹子挡断、旋钮反光分成几段）


def detect_probe(gray):
    """找测头（探杆的金属反光区）。成功：{ok, bbox, center, tip, pixels, parts, span, thr, method}；失败带 reason。"""
    if gray is None or getattr(gray, "size", 0) == 0:
        return {"ok": False, "reason": "图像是空的"}
    g = gray if gray.ndim == 2 else cv2.cvtColor(gray, cv2.COLOR_BGR2GRAY)
    if not g.flags["C_CONTIGUOUS"]:
        g = np.ascontiguousarray(g)
    thr = int(max(BRIGHT_FLOOR, min(BRIGHT_CEIL, float(np.percentile(g, 99.7)))))
    mask = (g >= thr).astype(np.uint8)
    num, lab, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    comps = []
    for i in range(1, num):
        x, y, w, h, area = [int(v) for v in stats[i]]
        if area < COMP_MIN_AREA or w > COMP_MAX_W or h < COMP_MIN_H or h < COMP_ASPECT * w:
            continue
        comps.append({"i": i, "cx": float(cents[i][0]), "cy": float(cents[i][1]), "y": y, "h": h, "area": area})
    if not comps:
        return {"ok": False, "thr": thr, "reason": "没找到竖直的亮金属块（测头不在画面里、被挡住或光线太暗）"}
    clusters = []
    for c in sorted(comps, key=lambda q: q["cx"]):
        for cl in clusters:
            if abs(c["cx"] - cl["mx"]) <= CLUSTER_DX:
                cl["items"].append(c)
                cl["mx"] = float(np.mean([q["cx"] for q in cl["items"]]))
                break
        else:
            clusters.append({"items": [c], "mx": c["cx"]})
    best = None
    for cl in clusters:
        items = cl["items"]
        if len(items) < MIN_PARTS:
            continue
        y0 = min(q["y"] for q in items)
        y1 = max(q["y"] + q["h"] for q in items)
        span = y1 - y0
        if span < MIN_SPAN:
            continue
        area = sum(q["area"] for q in items)
        score = area + span * 3
        if best is None or score > best["score"]:
            best = {"score": score, "items": items, "span": span}
    if best is None:
        return {"ok": False, "thr": thr, "reason": "亮块没有连成一根竖直的探杆（可能是别的反光，或测头没拍全）"}
    sel = np.isin(lab, [q["i"] for q in best["items"]])
    ys, xs = np.nonzero(sel)
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0 = int(ys.min())
    top_xs = xs[ys == ys.min()]
    return {"ok": True, "thr": thr,
            "bbox": [x0, y0, x1, int(ys.max()) + 1],
            "center": [round(float(xs.mean()), 1), round(float(ys.mean()), 1)],
            "tip": [round(float(top_xs.mean()), 1), y0],
            "pixels": int(xs.size), "parts": len(best["items"]), "span": int(best["span"]),
            "method": "高亮金属块按横坐标聚成竖直探杆"}


def pick_columns(corners, cols, rows, probe):
    """从测头中心沿垂直向上找最近的内角点 → 中心列 + 左右相邻列（缺列时只用实际存在的列）。"""
    cols, rows = int(cols), int(rows)
    pts = np.asarray(corners, dtype=np.float64).reshape(-1, 2)
    if pts.shape[0] != cols * rows:
        return {"ok": False, "status": "corner_count_mismatch",
                "reason": "检出的角点数（%d）和格子规格 %d×%d 对不上" % (pts.shape[0], cols, rows)}
    if not probe or len(probe) < 2:
        return {"ok": False, "status": "no_probe", "reason": "没有测头中心坐标"}
    px, py = float(probe[0]), float(probe[1])
    best = None
    for idx in range(pts.shape[0]):
        u, v = float(pts[idx, 0]), float(pts[idx, 1])
        if v >= py:
            continue
        dist = math.hypot(u - px, py - v)
        if best is None or dist < best[0]:
            best = (dist, idx, u, v)
    if best is None:
        return {"ok": False, "status": "no_corner_above",
                "reason": "测头中心上方没有内角点（测头在棋盘格上方或不在棋盘格下方？）"}
    dist, idx, u, v = best
    r, c = divmod(int(idx), cols)
    center_u = float(pts[c::cols, 0].mean())
    has_l, has_r = c - 1 >= 0, c + 1 < cols
    selected = ([c - 1] if has_l else []) + [c] + ([c + 1] if has_r else [])
    # 列号增大在画面里朝哪边：用实际存在的邻列平均横坐标判断（角点排布可能左右镜像）
    step_side = None
    if has_r:
        step_side = "right" if float(pts[(c + 1)::cols, 0].mean()) > center_u else "left"
    elif has_l:
        side_l = "right" if float(pts[(c - 1)::cols, 0].mean()) > center_u else "left"
        step_side = "left" if side_l == "right" else "right"
    missing = []
    if not has_l:
        missing.append("left" if step_side != "left" else "right")
    if not has_r:
        missing.append("right" if step_side != "left" else "left")
    status = "ok" if not missing else "ok_missing_" + "_".join(missing)
    return {"ok": True, "status": status, "center_col": c, "center_col_no": c + 1,
            "selected": selected, "selected_col_no": [x + 1 for x in selected],
            "missing": missing, "center_mean_u": round(center_u, 2),
            "nearest_corner": {"index": int(idx), "row": int(r), "row_no": r + 1,
                               "col": c, "col_no": c + 1, "uv": [round(u, 2), round(v, 2)],
                               "distance_px": round(dist, 2),
                               "dx_px": round(u - px, 2), "dv_up_px": round(py - v, 2)},
            "reason": ""}


def column_stats(corners, cols, rows, col):
    """某一列内角点的像素坐标列表 + 平均坐标（mean_u, mean_v）。"""
    cols, rows = int(cols), int(rows)
    pts = np.asarray(corners, dtype=np.float64).reshape(-1, 2)
    idx = [r * cols + int(col) for r in range(rows)]
    sub = pts[idx]
    return {"col": int(col), "col_no": int(col) + 1, "corner_indices": idx,
            "corners_px": [[round(float(a), 2), round(float(b), 2)] for a, b in sub],
            "mean_u": round(float(sub[:, 0].mean()), 2), "mean_v": round(float(sub[:, 1].mean()), 2)}


def distance_weights(mean_us, probe_x, power=2.0):
    """平方反比归一化权重（非线性）：d_i = |列平均横坐标 − 测头中心横坐标|，
    w_i = (1/d_i^power)/Σ(1/d_j^power)，power 默认 2（距离 2:1 时权重 4:1，不是线性的 2:1）；
    d=0 的列独占权重。"""
    dx = [abs(float(u) - float(probe_x)) for u in mean_us]
    zero = [i for i, x in enumerate(dx) if x <= 1e-6]
    if zero:
        w = [0.0] * len(dx)
        for i in zero:
            w[i] = 1.0 / len(zero)
        return dx, w
    inv = [1.0 / (x ** float(power)) for x in dx]
    s = sum(inv)
    return dx, [v / s for v in inv]
