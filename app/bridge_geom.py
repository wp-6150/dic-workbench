# -*- coding: utf-8 -*-
"""实验五 · 棋盘格几何（纯计算）：最下面一行的已知点排序、仿射格坐标、测头中线与待求点。"""
from __future__ import annotations

import numpy as np


def grid_map(corners, cols, rows):
    """(列 c, 行 r) → 像素 (u, v) 的最小二乘仿射映射及其逆（角点数组按 r*cols+c 排）。"""
    cols, rows = int(cols), int(rows)
    C = np.asarray(corners, dtype=float).reshape(rows, cols, 2)
    idx = np.array([[c, r] for r in range(rows) for c in range(cols)], dtype=float)
    A = np.c_[idx, np.ones(len(idx))]
    flat = C.reshape(-1, 2)
    cu = np.linalg.lstsq(A, flat[:, 0], rcond=None)[0]
    cv = np.linalg.lstsq(A, flat[:, 1], rcond=None)[0]
    M = np.array([[cu[0], cu[1]], [cv[0], cv[1]]], dtype=float)
    off = np.array([cu[2], cv[2]], dtype=float)
    return {'M': M, 'off': off, 'Minv': np.linalg.inv(M),
            'rms_u': float(np.sqrt(np.mean((flat[:, 0] - A @ cu) ** 2))),
            'rms_v': float(np.sqrt(np.mean((flat[:, 1] - A @ cv) ** 2)))}


def bottom_row(corners, cols, rows):
    """画面里最下面的一行（像素 v 最大）及其角点下标。返回 dict。"""
    cols, rows = int(cols), int(rows)
    C = np.asarray(corners, dtype=float).reshape(rows, cols, 2)
    rb = int(np.argmax(C[:, :, 1].mean(axis=1)))
    pts = C[rb]
    order = np.argsort(pts[:, 0], kind='stable')      # 画面从左到右
    return {'C': C, 'rb': rb, 'cols_at_rb': [int(c) for c in order],
            'p_idx': [int(rb * cols + int(c)) for c in order]}


def target_point(corners, cols, rows, square_mm, probe_u):
    """测头中线（过测头中心的垂线 u=probe_u）与最下面一行网格线的交点 = 待求点。
    返回 {u, v, s_mm（沿行位置，P1=0 起算）, col_frac（连续列号）, row, row_no, ok}。"""
    cols, rows = int(cols), int(rows)
    sq = float(square_mm)
    C = np.asarray(corners, dtype=float).reshape(rows, cols, 2)
    br = bottom_row(C, cols, rows)
    rb = br['rb']
    row_pts = C[rb]
    A = np.c_[row_pts[:, 0], np.ones(cols)]
    a, b = np.linalg.lstsq(A, row_pts[:, 1], rcond=None)[0]
    v = float(a * float(probe_u) + b)
    gm = grid_map(C, cols, rows)
    g = gm['Minv'] @ (np.array([float(probe_u), v]) - gm['off'])
    gcols = np.array([g[0]] + [float(c) for c in br['cols_at_rb']])
    left_col = float(br['cols_at_rb'][0]); right_col = float(br['cols_at_rb'][-1])
    sign = 1.0 if right_col > left_col else -1.0
    s_mm = float((g[0] - left_col) * sign * sq)
    return {'ok': True, 'u': float(probe_u), 'v': v, 's_mm': s_mm, 'col_frac': float(g[0]),
            'row': int(rb), 'row_no': int(rb + 1), 'row_a': float(a), 'row_b': float(b),
            'n': cols, 'grid_rms_u': gm['rms_u'], 'grid_rms_v': gm['rms_v']}


def known_points(corners, cols, rows, square_mm, disp_mm):
    """最下面一行的已知点 P1..Pn（画面从左到右）。disp_mm: 每个角点的 (dx, dy, dz) 位移。
    返回 [{'id': 'P1', 'col', 'col_no', 'index', 'px': [u,v], 's_mm', 'dx_mm', 'dy_mm', 'depth_mm'}]。"""
    cols, rows = int(cols), int(rows)
    sq = float(square_mm)
    C = np.asarray(corners, dtype=float).reshape(rows, cols, 2)
    D = np.asarray(disp_mm, dtype=float).reshape(rows, cols, 3)
    br = bottom_row(C, cols, rows)
    rb = br['rb']
    out = []
    for i, c in enumerate(br['cols_at_rb']):
        out.append({'id': 'P%d' % (i + 1), 'col': int(c), 'col_no': int(c) + 1,
                    'index': int(rb * cols + c), 'px': [round(float(C[rb, c, 0]), 2), round(float(C[rb, c, 1]), 2)],
                    's_mm': round(i * sq, 4),
                    'dx_mm': round(float(D[rb, c, 0]), 4), 'dy_mm': round(float(D[rb, c, 1]), 4),
                    'depth_mm': round(float(D[rb, c, 2]), 4)})
    return out