# -*- coding: utf-8 -*-
"""实验五 · 最下面一行已知角点 → 待求点位移的插值（只保留 LOESS 局部二次这一种算法）。

已知点：最下面一行内角点 P1..Pn（按画面从左到右编号），s_i = (i-1)·格边长（mm）为沿行位置，
        y_i 为该点相对 0 点的竖向位移（相机系 Y 向下为正，mm）。
待求点：xq = 测头中线（过测头中心的垂线）与最下面一行网格线的交点，沿行位置（mm）。

为什么统一用 LOESS 局部二次：
  · 用 117 级真实数据做过“留一点检验”（藏起一个已知角点、用其余点猜它）：11 点靶上
    LOESS 平均误差 0.0157 mm，三次样条 0.0199 mm（端点附近 0.029 mm、最大 0.149 mm），
    LOESS 抗噪更好；三点线性加权虽然最稳（0.0136 mm），但遇到弯曲（三点偏差 e 超限，占 9/117 级）
    理论上会有偏差，LOESS 既能表达弯曲又不过分放大噪声。
  · 留一点检验里四种算法彼此差 0.001~0.006 mm，均小于角点噪声（~0.015 mm）；与百分表的差
    （平均 0.089 mm）更要大一个量级——所以算法选谁都差不多，统一成一种最稳的即可。

算法细节：离 xq 最近 k=4 点（不足 4 点用全部），tricube 权重 w=(1-(d/h)^3)^3，
        h = 1.2 × 最远邻点距离；以 xq 为心拟合 a·t²+b·t+c，取常数项 c 为位移、b 为斜率（转角 = atan(b)）。
"""
from __future__ import annotations

import math

import numpy as np

LOESS_K = 4            # LOESS 取最近 4 点（3~4 点）
LOESS_WIDEN = 1.2      # 带宽 = 1.2 × 最远邻点距离
METHOD = 'LOESS 局部二次（最近 4 点，tricube 权重）'


def _xy(x, y):
    x = np.asarray(x, dtype=float).ravel()
    y = np.asarray(y, dtype=float).ravel()
    if x.size != y.size or x.size < 3:
        raise ValueError('插值至少要 3 个已知点，且 x、y 个数要一致（收到 %d / %d）' % (x.size, y.size))
    if not (np.all(np.isfinite(x)) and np.all(np.isfinite(y))):
        raise ValueError('已知点里有不是有限数的值')
    o = np.argsort(x, kind='stable')
    if np.any(np.diff(x[o]) <= 1e-9):
        raise ValueError('已知点的位置 x 必须严格递增（不能有重合点）')
    return x[o], y[o], o


def _extrap(x, xq):
    return bool(xq < x[0] - 1e-9 or xq > x[-1] + 1e-9)


def loess_quad(x, y, xq, k=LOESS_K, widen=LOESS_WIDEN):
    """LOESS 局部二次：离 xq 最近 k 点（k=min(4,n)），tricube 权重 w=(1-(d/h)^3)^3，
    h = widen × 所选点里最远的距离（加 1e-12 防除零）；以 xq 为心拟合 a·t²+b·t+c，值=c、斜率=b。"""
    x, y, _o = _xy(x, y)
    n = x.size
    k = int(max(3, min(int(k), n)))
    xq = float(xq)
    d = np.abs(x - xq)
    near = np.argsort(d, kind='stable')[:k]
    near = np.sort(near)
    dd = d[near]
    h = float(dd.max()) * float(widen) + 1e-12
    w = (1.0 - np.clip(dd / h, 0.0, 1.0) ** 3) ** 3
    t = x[near] - xq
    A = np.c_[t ** 2, t, np.ones(k)]
    W = np.diag(w)
    coef = np.linalg.solve(A.T @ W @ A, A.T @ W @ y[near])
    return {'value': float(coef[2]), 'slope': float(coef[1]), 'idx': [int(i) for i in near],
            'weights': [float(v) for v in w], 'h_mm': float(h), 'k': k, 'span': float(k) / float(n),
            'extrap': _extrap(x, xq), 'kernel': 'tricube'}


def interpolate_at(x, y, xq, k=LOESS_K, widen=LOESS_WIDEN):
    """在待求点 xq 处用 LOESS 局部二次插值（唯一保留的算法）。x/y 按沿行位置递增排好（P1→Pn）。"""
    x = np.asarray(x, dtype=float).ravel()
    y = np.asarray(y, dtype=float).ravel()
    if x.size != y.size or x.size < 3:
        raise ValueError('插值至少要 3 个已知点')
    if not np.all(np.isfinite(y)):
        raise ValueError('已知点位移里有不是有限数的值')
    xq = float(xq)
    lo = loess_quad(x, y, xq, k=k, widen=widen)
    n = int(x.size)
    v = lo['value']
    slope = lo['slope']
    return {'ok': True, 'xq': xq, 'n': n, 'method': METHOD,
            'value': float(v), 'slope_rad': float(slope),
            'slope_deg': float(math.degrees(math.atan(slope))),
            'extrap': bool(lo['extrap']), 'point_idx': lo['idx'],
            'points': ','.join('P%d' % (i + 1) for i in lo['idx']),
            'weights': lo['weights'], 'h_mm': lo['h_mm'], 'k': lo['k'], 'span': lo['span'],
            'kernel': lo['kernel']}


def selftest():
    x = np.arange(8) * 3.0
    yq = 2 + 0.5 * x - 0.03 * x ** 2          # 纯二次曲线：局部二次应严格还原
    for q in (0.0, 4.3, 9.5, 13.7, 21.0):
        r = interpolate_at(x, yq, q)
        assert abs(r['value'] - (2 + 0.5 * q - 0.03 * q ** 2)) < 1e-9, ('loess value', q, r)
        assert abs(r['slope_rad'] - (0.5 - 0.06 * q)) < 1e-8, ('loess slope', q, r)
    r3 = interpolate_at([0.0, 3.0, 6.0], [0.0, 0.1, 0.3], 1.5)   # 只有 3 点也能算（k=3）
    assert abs(r3['value'] - (0.0 * 0.5 + 0.1 * 0.5 + 0.0)) < 0.2
    try:
        interpolate_at([0.0, 1.0], [0.0, 1.0], 0.5)
        raise AssertionError('两个已知点应报错')
    except ValueError:
        pass
    return 'bridge_interp selftest OK (LOESS only)'


if __name__ == '__main__':
    print(selftest())
