# -*- coding: utf-8 -*-
"""实验五 · 标注图：把「测头 ROI、过测头中心的垂线、棋盘格行/列网格线、垂线与行网格线的交点 I1..In、
P1~Pn（最下面一行的内角点）、所求点 x（垂线与最下面一行网格线的交点，单位 mm）」画到左相机照片的裁剪上，
编码成 JPEG 的 base64 data URL 给实验五页面直接显示（不碰 HTTP、不重算三角化，只吃算好的数值）。
"""
from __future__ import annotations

import base64
import math

import cv2
import numpy as np

FONT = cv2.FONT_HERSHEY_SIMPLEX
P_COLORS = [(0, 0, 220), (0, 150, 0), (220, 0, 0), (0, 140, 255), (180, 0, 180), (0, 180, 180), (120, 70, 0), (30, 30, 255)]
BLUE = (255, 0, 0)
GREEN = (0, 200, 0)
RED = (0, 0, 255)
CYAN = (255, 255, 0)
YELLOW = (0, 255, 255)
ORANGE = (0, 165, 255)
WHITE = (235, 235, 235)

FULL_W = 520        # 整幅标注图输出宽度（像素）
ZOOM_W = 320        # 局部放大图输出宽度
JPEG_Q = 80


def _imread_color(path):
    try:
        buf = np.fromfile(str(path), dtype=np.uint8)
        return cv2.imdecode(buf, cv2.IMREAD_COLOR) if buf.size else None
    except Exception:
        return None


def _data_url(img, q=JPEG_Q):
    ok, buf = cv2.imencode('.jpg', img, [int(cv2.IMWRITE_JPEG_QUALITY), int(q)])
    if not ok:
        return ''
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.tobytes()).decode('ascii')


def _fit_row(C, cols, r):
    pts = C[r * cols:(r + 1) * cols]
    A = np.c_[pts[:, 0], np.ones(cols)]
    a, b = np.linalg.lstsq(A, pts[:, 1], rcond=None)[0]
    return float(a), float(b)


def _fit_col(C, cols, rows, c):
    pts = C[c::cols][:rows]
    A = np.c_[pts[:, 1], np.ones(rows)]
    al, be = np.linalg.lstsq(A, pts[:, 0], rcond=None)[0]
    return float(al), float(be)


def _geometry(corners, cols, rows, square_mm, px, probe_top, pv):
    """行/列网格线、仿射标定 (列,行)->(u,v)、垂线与各行的交点 I1..In（从上到下）、
    离测头最近的一行（测头上方第一条行网格线）上的 P 列、所求点 x_mm（相对 P1）。"""
    C = np.asarray(corners, float).reshape(-1, 2)
    rows_ab = [_fit_row(C, cols, r) for r in range(rows)]
    cols_ab = [_fit_col(C, cols, rows, c) for c in range(cols)]
    idx = np.array([[c, r] for r in range(rows) for c in range(cols)], float)
    A = np.c_[idx, np.ones(len(idx))]
    cu = np.linalg.lstsq(A, C[:, 0], rcond=None)[0]
    cv = np.linalg.lstsq(A, C[:, 1], rcond=None)[0]
    M = np.array([[cu[0], cu[1]], [cv[0], cv[1]]])
    off = np.array([cu[2], cv[2]])
    Minv = np.linalg.inv(M)
    pcols = list(range(1, 9)) if cols >= 9 else list(range(cols))
    p0 = pcols[0]
    vlist = []
    for r in range(rows):
        a, b = rows_ab[r]
        vlist.append((r, a * px + b))
    # 目标行：测头外接框上沿之上（v 不超过它）且离测头最近的那条行网格线；都不在上面就取离测头中心最近的一条
    above = [(v, r) for (r, v) in vlist if v <= probe_top + 2.0]
    if above:
        _, rt = max(above)
    else:
        rt = min(vlist, key=lambda t: abs(t[1] - pv))[0]
    # 交点按从上到下（v 从小到大）编号 I1..In
    vmean = [float(C[r * cols:(r + 1) * cols, 1].mean()) for r in range(rows)]
    up_sign = 1.0 if vmean[-1] < vmean[0] else -1.0
    I = []
    tgt = None
    for i, (r, v) in enumerate(sorted(vlist, key=lambda t: t[1])):
        g = Minv @ (np.array([px, v], float) - off)
        it = {'id': 'I%d' % (i + 1), 'row': r, 'u': float(px), 'v': float(v),
              'X_mm': float((g[0] - p0) * square_mm), 'Y_mm': float(up_sign * (r - rt) * square_mm)}
        I.append(it)
        if r == rt:
            tgt = it
    return {'C': C, 'rows_ab': rows_ab, 'cols_ab': cols_ab, 'pcols': pcols, 'rt': rt,
            'I': I, 'target': tgt, 'x_mm': float(tgt['X_mm'])}


def _txt(img, s, org, col, sc=0.42, th=1):
    cv2.putText(img, s, org, FONT, sc, (0, 0, 0), th + 2, cv2.LINE_AA)
    cv2.putText(img, s, org, FONT, sc, col, th, cv2.LINE_AA)


def _panel(img, lines, anchor, fs=0.38, lh=13):
    H, W = img.shape[:2]
    tw = max(cv2.getTextSize(s, FONT, fs, 1)[0][0] for s in lines)
    bw, bh = tw + 10, len(lines) * lh + 10
    x = int(min(max(2, anchor[0]), W - bw - 2)); y = int(min(max(2, anchor[1]), H - bh - 2))
    ov = img.copy()
    cv2.rectangle(ov, (x, y), (x + bw, y + bh), (20, 20, 20), -1)
    cv2.addWeighted(ov, 0.66, img, 0.34, 0, img)
    cv2.rectangle(img, (x, y), (x + bw, y + bh), (180, 180, 180), 1)
    for k, s in enumerate(lines):
        _txt(img, s, (x + 5, y + 12 + k * lh), YELLOW if k == 0 else WHITE, fs, 1)


def _draw(img, geo, probe, pick, columns, cam_down, crop, width, zoom=False):
    x0, y0, x1, y1 = crop
    x0 = max(0, int(x0)); y0 = max(0, int(y0))
    x1 = min(img.shape[1], int(x1)); y1 = min(img.shape[0], int(y1))
    if x1 - x0 < 20 or y1 - y0 < 20:
        return None
    sub = img[y0:y1, x0:x1]
    sc = float(width) / float(x1 - x0)
    sub = cv2.resize(sub, (max(1, int(round((x1 - x0) * sc))), max(1, int(round((y1 - y0) * sc)))),
                     interpolation=cv2.INTER_AREA if sc < 1 else cv2.INTER_CUBIC)
    sub = np.ascontiguousarray(sub)
    H, W = sub.shape[:2]
    M = lambda u, v: (int(round((float(u) - x0) * sc)), int(round((float(v) - y0) * sc)))
    C = geo['C']; cols, rows = geo['cols'], geo['rows']
    umin, umax = float(C[:, 0].min()), float(C[:, 0].max())
    vmin, vmax = float(C[:, 1].min()), float(C[:, 1].max())
    for a, b in geo['rows_ab']:
        cv2.line(sub, M(umin, a * umin + b), M(umax, a * umax + b), GREEN, 1, cv2.LINE_AA)
    for al, be in geo['cols_ab']:
        cv2.line(sub, M(al * vmin + be, vmin), M(al * vmax + be, vmax), GREEN, 1, cv2.LINE_AA)
    px = float(probe['center'][0])
    # 蓝色虚线：过测头中心的垂线
    xx = M(px, y0)[0]
    y = 0
    while y < H:
        cv2.line(sub, (xx, y), (xx, min(y + 10, H)), BLUE, 2, cv2.LINE_AA)
        y += 16
    if not zoom:
        _txt(sub, 'u=%.1f px' % px, (xx + 5, 13), BLUE, 0.42)
    # 红色椭圆：测头 ROI + 标注
    bx0, by0, bx1, by1 = [float(v) for v in probe['bbox']]
    ec = M((bx0 + bx1) / 2.0, (by0 + by1) / 2.0)
    ax = int(round(((bx1 - bx0) / 2.0 + 9) * sc)); ay = int(round(((by1 - by0) / 2.0 + 9) * sc))
    cv2.ellipse(sub, ec, (ax, ay), 0, 0, 360, RED, 2 if zoom else 3, cv2.LINE_AA)
    _txt(sub, 'Probe ROI', (M(bx1 + 8, by0)[0], M(bx1 + 8, by0)[1] + 14), RED, 0.46)
    # 参与加权的列：橙色细圈圈出该列全部角点
    for c in (columns or []):
        ci = c.get('col')
        if ci is None:
            continue
        for r in range(rows):
            pt = C[r * cols + int(ci)]
            cv2.circle(sub, M(pt[0], pt[1]), 6, ORANGE, 1, cv2.LINE_AA)
    # 交点 I1..In（青十字 + 编号）
    for it in geo['I']:
        c = M(it['u'], it['v'])
        cv2.line(sub, (c[0] - 6, c[1]), (c[0] + 6, c[1]), CYAN, 2, cv2.LINE_AA)
        cv2.line(sub, (c[0], c[1] - 6), (c[0], c[1] + 6), CYAN, 2, cv2.LINE_AA)
        _txt(sub, it['id'], (c[0] + 8, c[1] + 4), CYAN, 0.42)
    # P1~Pn（最下面一行的内角点，不同颜色圆点）
    for i, ci in enumerate(geo['pcols']):
        pt = C[geo['rt'] * cols + ci]
        c = M(pt[0], pt[1])
        cv2.circle(sub, c, 6, (0, 0, 0), -1, cv2.LINE_AA)
        cv2.circle(sub, c, 4, P_COLORS[i % len(P_COLORS)], -1, cv2.LINE_AA)
        _txt(sub, 'P%d' % (i + 1), (c[0] - 7, c[1] - 9), P_COLORS[i % len(P_COLORS)], 0.42)
    # 待求点 x：黄星（先画，P 圆点随后盖上）
    t = geo['target']
    tc = M(t['u'], t['v'])
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rr = 10 if i % 2 == 0 else 4.2
        pts.append([int(round(tc[0] + rr * math.cos(ang))), int(round(tc[1] + rr * math.sin(ang)))])
    cv2.fillPoly(sub, [np.array(pts, np.int32)], YELLOW)
    cv2.polylines(sub, [np.array(pts, np.int32)], True, RED, 2, cv2.LINE_AA)
    _txt(sub, 'x=%.2f mm' % geo['x_mm'], (tc[0] + 12, tc[1] + 30), YELLOW, 0.46)
    if not zoom:
        lines = ['x=%.2f mm' % geo['x_mm']]
        if cam_down is not None:
            lines.append('cam=%.3f mm' % float(cam_down))
        for it in geo['I']:
            lines.append('%s (%d,%d) (%.2f,%.2f)' % (it['id'], round(it['u']), round(it['v']), it['X_mm'], it['Y_mm']))
        if columns:
            lines.append(' '.join('c%s:%.3f' % (c.get('col_no', (c.get('col', 0) + 1)), c.get('weight', 0.0)) for c in columns))
        _panel(sub, lines, M(px + 24, t['v'] + 44), 0.38, 13)
    _txt(sub, 'zoom' if zoom else 'annotated', (5, H - 6), WHITE, 0.4)
    return sub


def annotate_stage(img_path, corners, cols, rows, square_mm, probe, pick, columns=None, cam_down_mm=None):
    """画一张左相机照片的标注图（+局部放大）。返回 {ok, png, zoom, target:{u,v,x_mm,row_no}, I:[...]} 或 {ok:False, why}。"""
    try:
        if not probe or not probe.get('ok'):
            return {'ok': False, 'why': '测头没识别出来，没有标注图'}
        img = _imread_color(img_path) if img_path else None
        if img is None:
            return {'ok': False, 'why': '读不到左相机照片'}
        cols, rows = int(cols), int(rows)
        C = np.asarray(corners, float).reshape(-1, 2)
        if C.shape[0] != cols * rows:
            return {'ok': False, 'why': '角点数与格子规格对不上'}
        px = float(probe['center'][0])
        pb = [float(v) for v in probe['bbox']]
        geo = _geometry(C, cols, rows, float(square_mm), px, pb[1], float(probe['center'][1]))
        geo['cols'], geo['rows'] = cols, rows
        bx0, by0, bx1, by1 = [float(v) for v in probe['bbox']]
        umin, umax = float(C[:, 0].min()), float(C[:, 0].max())
        vmin, vmax = float(C[:, 1].min()), float(C[:, 1].max())
        crop = (math.floor(min(umin, bx0) - 30), math.floor(min(vmin, by0) - 26),
                math.ceil(max(umax, bx1) + 50), math.ceil(max(vmax, by1) + 26))
        ann = _draw(img, geo, probe, pick, columns, cam_down_mm, crop, FULL_W, zoom=False)
        rz = rows // 2
        vtop = geo['I'][rows - rz - 1]['v'] - 40
        zcrop = (math.floor(px - 128), math.floor(vtop), math.ceil(px + 128), math.ceil(by0 + 70))
        zm = _draw(img, geo, probe, pick, columns, cam_down_mm, zcrop, ZOOM_W, zoom=True)
        if ann is None:
            return {'ok': False, 'why': '标注图裁剪区域太小'}
        t = geo['target']
        return {'ok': True, 'png': _data_url(ann), 'zoom': _data_url(zm) if zm is not None else '',
                'target': {'u': round(t['u'], 1), 'v': round(t['v'], 1), 'x_mm': round(geo['x_mm'], 3),
                           'row': int(geo['rt']), 'row_no': int(geo['rt'] + 1), 'id': t['id']},
                'I': [{'id': it['id'], 'u': round(it['u'], 1), 'v': round(it['v'], 1),
                       'X_mm': round(it['X_mm'], 2), 'Y_mm': round(it['Y_mm'], 2)} for it in geo['I']]}
    except Exception as exc:
        return {'ok': False, 'why': '标注图没画出来：%s' % exc}
