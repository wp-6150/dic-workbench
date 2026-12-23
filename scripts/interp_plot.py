# -*- coding: utf-8 -*-
"""interp_compare 的绘图模块（只用 cv2 + numpy，不依赖 matplotlib / Pillow）。
每张真实左相机照片输出三张：<pair>_annotated.png（整幅标注图）、<pair>_zoom.png（局部放大）、
<pair>_plate.png（左标注图 + 右放大图，拼成一张便于查看）。
标注内容：探头 ROI（红椭圆）、探头垂线（蓝色虚线，u=探头中心横坐标）、8 个内角点 P1~P8（不同颜色圆点）、
待求点 x（星号）、垂线与 8 条行网格线的交点 I1~I8（十字 + 编号；坐标表在图内小表里）。
"""
import math
from pathlib import Path

import cv2
import numpy as np

FONT = cv2.FONT_HERSHEY_SIMPLEX
P_COLORS = [(0, 0, 220), (0, 150, 0), (220, 0, 0), (0, 140, 255), (180, 0, 180), (0, 180, 180), (120, 70, 0), (30, 30, 255)]
BLUE = (255, 0, 0)
GREEN = (0, 200, 0)
RED = (0, 0, 255)
CYAN = (255, 255, 0)
YELLOW = (0, 255, 255)
WHITE = (235, 235, 235)

CROP_ANN = (1580, 400, 2190, 1440)


def _txt(img, s, org, col, sc=0.42, th=1):
    cv2.putText(img, s, org, FONT, sc, (0, 0, 0), th + 3, cv2.LINE_AA)
    cv2.putText(img, s, org, FONT, sc, col, th, cv2.LINE_AA)


def _dash_vline(img, x, y0, y1, col, th=2, dash=12, gap=7):
    y = y0
    while y < y1:
        cv2.line(img, (x, y), (x, min(y + dash, y1)), col, th, cv2.LINE_AA)
        y += dash + gap


def _star(img, c, r, fill, edge):
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.42
        pts.append([int(round(c[0] + rr * math.cos(ang))), int(round(c[1] + rr * math.sin(ang)))])
    cv2.fillPoly(img, [np.array(pts, np.int32)], fill)
    cv2.polylines(img, [np.array(pts, np.int32)], True, edge, 2, cv2.LINE_AA)


def _panel(img, lines, anchor, fs=0.40, lh=15):
    """在 anchor 处画一块半透明深色小表（自动按最长一行定宽、自动夹在画布内）。"""
    H, W = img.shape[:2]
    tw = max(cv2.getTextSize(s, FONT, fs, 1)[0][0] for s in lines)
    bw, bh = tw + 12, len(lines) * lh + 12
    x = int(min(max(2, anchor[0]), W - bw - 3)); y = int(min(max(2, anchor[1]), H - bh - 3))
    ov = img.copy()
    cv2.rectangle(ov, (x, y), (x + bw, y + bh), (20, 20, 20), -1)
    cv2.addWeighted(ov, 0.66, img, 0.34, 0, img)
    cv2.rectangle(img, (x, y), (x + bw, y + bh), (180, 180, 180), 1)
    for k, s in enumerate(lines):
        _txt(img, s, (x + 6, y + 15 + k * lh), YELLOW if k == 0 else WHITE, fs, 1)


def draw(img, rec, crop, scale, mode='ann'):
    x0, y0, x1, y1 = crop
    x0 = max(0, int(x0)); y0 = max(0, int(y0)); x1 = min(img.shape[1], int(x1)); y1 = min(img.shape[0], int(y1))
    sub = img[y0:y1, x0:x1]
    if abs(scale - 1.0) > 1e-6:
        sub = cv2.resize(sub, (max(1, int(round(sub.shape[1] * scale))), max(1, int(round(sub.shape[0] * scale)))),
                         interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    sub = np.ascontiguousarray(sub)
    H, W = sub.shape[:2]
    M = lambda u, v: (int(round((u - x0) * scale)), int(round((v - y0) * scale)))
    grid = rec['grid']
    for a, b in grid['rows']:                                   # 8 条行网格线（细绿线）
        cv2.line(sub, M(1655.0, a * 1655.0 + b), M(2020.0, a * 2020.0 + b), GREEN, 1, cv2.LINE_AA)
    vtop, vbot = rec['I'][0]['v'], rec['I'][-1]['v']
    for al, be in grid['cols']:                                 # 11 条列网格线
        cv2.line(sub, M(al * vtop + be, vtop), M(al * vbot + be, vbot), GREEN, 1, cv2.LINE_AA)
    px = rec['probe']['center'][0]
    _dash_vline(sub, M(px, y0)[0], 0, H, BLUE, 2)
    if mode != 'zoom':
        _txt(sub, 'u=%.1f px' % px, (M(px, y0)[0] + 6, 14), BLUE, 0.42)
    bx0, by0, bx1, by1 = rec['probe']['bbox']                # 探头 ROI：红色椭圆
    cx, cy = (bx0 + bx1) / 2.0, (by0 + by1) / 2.0
    ax, ay = (bx1 - bx0) / 2.0 + 10, (by1 - by0) / 2.0 + 10
    cv2.ellipse(sub, M(cx, cy), (int(round(ax * scale)), int(round(ay * scale))), 0, 0, 360, RED, 2 if mode == 'zoom' else 3, cv2.LINE_AA)
    _txt(sub, 'Probe ROI', (M(bx1 + 8, by0)[0], M(bx1 + 8, by0)[1] + 14), RED, 0.50 if mode != 'zoom' else 0.45)
    if mode == 'annotated':
        _txt(sub, 'center (%.1f, %.1f) px' % (rec['probe']['center'][0], rec['probe']['center'][1]),
             (M(bx1 + 8, by0)[0], M(bx1 + 8, by0)[1] + 31), RED, 0.40)
    for it in rec['I']:                                        # 交点：十字 + 短编号
        c = M(it['u'], it['v'])
        if not (-20 <= c[0] <= W + 20 and -20 <= c[1] <= H + 20):
            continue
        cv2.line(sub, (c[0] - 7, c[1]), (c[0] + 7, c[1]), CYAN, 2, cv2.LINE_AA)
        cv2.line(sub, (c[0], c[1] - 7), (c[0], c[1] + 7), CYAN, 2, cv2.LINE_AA)
        _txt(sub, it['id'], (c[0] + 10, c[1] + 4), CYAN, 0.46)
    t = rec['target']; tc_ = M(t['u'], t['v'])                 # 待求点 x：星号（先画，P 圆点随后盖在上面）
    _star(sub, tc_, 12, YELLOW, RED)
    _txt(sub, 'x=%.2f mm' % t['x_mm'], (tc_[0] + 13, tc_[1] + 32), YELLOW, 0.50)
    for i, p in enumerate(rec['P']):                           # P1~P8：彩色圆点 + 编号（点在角点上方）
        c = M(p['u'], p['v'])
        cv2.circle(sub, c, 7, (0, 0, 0), -1, cv2.LINE_AA)
        cv2.circle(sub, c, 5, P_COLORS[i], -1, cv2.LINE_AA)
        _txt(sub, p['name'], (c[0] - 10, c[1] - 12), P_COLORS[i], 0.46)
    if mode in ('annotated', 'plate'):                        # 四种算法结果小表（+ 交点表）
        a = rec['algos']
        lines = ['@x=%.3f mm (mm)' % t['x_mm'],
                 'CubicSpline  %.4f' % a['cs']['value'],
                 'LOESS(k4)    %.4f' % a['loess']['value'],
                 'Parabola3    %.4f' % a['para']['value'],
                 'WLS3 linear  %.4f' % a['wls']['value'],
                 'e=%+.4f mm %s' % (rec['e']['value'], '>eps 0.02' if rec['e']['exceed'] else '<=eps 0.02')]
        if mode == 'annotated':
            lines.append('--- intersections: px / mm ---')
            for it in rec['I']:
                lines.append('%s (%d,%d) (%.2f,%.2f)' % (it['id'], round(it['u']), round(it['v']), it['X_mm'], it['Y_mm']))
        _panel(sub, lines, M(px + 30, rec['I'][-1]['v'] + 30), 0.40, 15)
    _txt(sub, '%s  %s' % ('G1' if rec['group'] == '第一组' else 'G2', Path(rec['file']).name), (6, H - 8), WHITE, 0.45)
    return sub


def zoom_crop(rec):
    px = rec['probe']['center'][0]
    vtop = rec['I'][4]['v'] - 42
    y1 = rec['probe']['bbox'][1] + 95
    return (px - 128, vtop, px + 128, y1)


def render_all(recs, root, out_dir):
    root = Path(root); out_dir = Path(out_dir)
    for rec in recs:
        if not rec.get('ok'):
            continue
        ip = root / '数据' / 'runs' / rec['session'] / rec['file']
        img = cv2.imdecode(np.fromfile(str(ip), dtype=np.uint8), cv2.IMREAD_COLOR)
        d = out_dir / rec['session']; d.mkdir(parents=True, exist_ok=True)
        base = str(d / rec['pair'])
        cv2.imencode('.png', draw(img, rec, CROP_ANN, 1.0, 'annotated'))[1].tofile(base + '_annotated.png')
        zc = zoom_crop(rec)
        cv2.imencode('.png', draw(img, rec, zc, 2.2, 'zoom'))[1].tofile(base + '_zoom.png')
        pa = draw(img, rec, CROP_ANN, 0.72, 'plate')
        pb = draw(img, rec, zc, 1.22, 'zoom')
        h = max(pa.shape[0], pb.shape[0]); gap = 8
        plate = np.full((h, pa.shape[1] + gap + pb.shape[1], 3), 245, np.uint8)
        plate[:pa.shape[0], :pa.shape[1]] = pa
        plate[:pb.shape[0], pa.shape[1] + gap:] = pb
        cv2.imencode('.png', plate)[1].tofile(base + '_plate.png')
    return len([r for r in recs if r.get('ok')])
