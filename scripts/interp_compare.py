# -*- coding: utf-8 -*-
"""实验五真实照片 → 「8 点局部位移插值四算法对比 + 探头 ROI + 垂线交点」批量计算与出图。

用法（项目虚拟环境，带 cv2 + numpy；本机没装 scipy，三次样条用同定义的 not-a-knot 实现，见 spline_not_a_knot）：
  .venv/Scripts/python.exe scripts/interp_compare.py            # 两组真实会话全部 9 级
  .venv/Scripts/python.exe scripts/interp_compare.py --selftest # 只跑算法自检
输出：out/迭代50-局部插值算法比较/（results.json、总览.md、<会话>/<pair>_annotated.png|_zoom.png|_plate.png）

数据来源全部复用工作台现成实现，不另写一份：
  · 角点检测/左右配对/三角化 → 采集台 traj_stereo.run_stereo_tracking（经 bridge_core._modules）
  · 左右内参替换 → bridge_core.overlay_intrinsics（左 20261216Tzuo / 右 20261216Tyou）
  · 探头（测头）识别 → bridge_probe.detect_probe（高亮探杆像素簇 → 外接框 + 质心）
  · 位移 = 三维坐标相对 0 点（P0001）的差，相机系 Y 向下为正（挠度向下为正）
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'app'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bridge_core as bc  # noqa: E402
from bridge_probe import detect_probe  # noqa: E402

OUT_DIR = ROOT / 'out' / '迭代50-局部插值算法比较'
CALIB_SESSION = '20261223T154356_R0L2'
MONO_L, MONO_R = '20261216Tzuo', '20261216Tyou'
SESSIONS = [('20261223T160133_R0L2', '第一组'), ('20261223T155657_R0L2', '第二组')]
COLS, ROWS, SQUARE_MM = 11, 8, 3.0
P_COLS = [1, 2, 3, 4, 5, 6, 7, 8]    # P1~P8 = 第 0 行（图像最下方、离探头最近那行）的第 1~8 列（0 基列号）
ROW_TARGET = 0                         # 作为 P1~P8 的行：探头上方最近的一行（图像最下面一行）
S_TARGET = np.array([(c - P_COLS[0]) * SQUARE_MM for c in P_COLS], float)  # P1..P8 沿行 mm：0,3,…,21
EPS_MM = 0.02                          # 三点线性偏差允许误差 ε（mm）
WLS_SIGMA = 3.0                        # WLS 高斯权重 σ（mm）
LOESS_K, LOESS_WIDEN = 4, 1.2          # LOESS：最近 4 点，带宽 = 1.2 × 最远邻点距离
DIAL = {'20261223T160133_R0L2': [7.01, 7.24, 7.47, 7.72, 7.96, 7.73, 7.48, 7.24, 7.00],
        '20261223T155657_R0L2': [7.00, 7.24, 7.47, 7.72, 7.96, 7.72, 7.47, 7.24, 7.00]}
PHASE = ['加载'] * 5 + ['卸载'] * 4


# ================= 四种插值算法 + 偏差估计（纯函数，可自检） ==================
def spline_not_a_knot(x, y, xq):
    """三次样条，not-a-knot 边界（等价 scipy.interpolate.CubicSpline(x, y, bc_type='not-a-knot')）。
    求各节点二阶导 M_i 的三对角方程组，再按分段三次式求值；xq 超出范围按端段多项式外推。"""
    x = np.asarray(x, float); y = np.asarray(y, float); n = len(x); h = np.diff(x)
    A = np.zeros((n, n)); b = np.zeros(n)
    for i in range(1, n - 1):
        A[i, i - 1] = h[i - 1]; A[i, i] = 2 * (h[i - 1] + h[i]); A[i, i + 1] = h[i]
        b[i] = 6 * ((y[i + 1] - y[i]) / h[i] - (y[i] - y[i - 1]) / h[i - 1])
    A[0, 0] = h[1]; A[0, 1] = -(h[0] + h[1]); A[0, 2] = h[0]
    A[n - 1, n - 3] = h[n - 2]; A[n - 1, n - 2] = -(h[n - 2] + h[n - 3]); A[n - 1, n - 1] = h[n - 3]
    M = np.linalg.solve(A, b)
    i = int(np.clip(np.searchsorted(x, xq, side='right') - 1, 0, n - 2))
    hi = h[i]; t = xq - x[i]
    v = (M[i] * (x[i + 1] - xq) ** 3 / (6 * hi) + M[i + 1] * t ** 3 / (6 * hi)
         + (y[i] - M[i] * hi * hi / 6) * (x[i + 1] - xq) / hi + (y[i + 1] - M[i + 1] * hi * hi / 6) * t / hi)
    return float(v), bool(xq < x[0] or xq > x[-1])


def loess_quad(x, y, xq, k=LOESS_K, widen=LOESS_WIDEN):
    """LOESS 局部二次：取 |x-xq| 最近 k 点，tricube 权重 w=(1-(d/h)^3)^3，h=widen×最近 k 点最远距离，
    以 xq 为心拟合 a t^2 + b t + c，取常数项 c。"""
    x = np.asarray(x, float); y = np.asarray(y, float)
    d = np.abs(x - xq); order = np.argsort(d, kind='stable')[:k]; dd = d[order]
    h = float(dd.max()) * widen + 1e-12
    w = (1.0 - np.clip(dd / h, 0, 1) ** 3) ** 3
    t = x[order] - xq
    A = np.c_[t ** 2, t, np.ones(len(order))]; W = np.diag(w)
    coef = np.linalg.solve(A.T @ W @ A, A.T @ W @ y[order])
    return float(coef[2]), order.tolist(), float(h), w.tolist(), bool(xq < x.min() or xq > x.max())


def lagrange3(x, y, xq):
    """分段抛物线：xq 落在 [x_j, x_{j+1}) 时用 (j, j+1, j+2) 三点；到右端则退为 (j-1, j, j+1)。"""
    x = np.asarray(x, float); y = np.asarray(y, float); n = len(x)
    j = int(np.clip(np.searchsorted(x, xq, side='right') - 1, 0, n - 2))
    idx = [j, j + 1, j + 2] if j + 2 <= n - 1 else [j - 1, j, j + 1]
    val = 0.0
    for a in idx:
        L = 1.0
        for b in idx:
            if b != a:
                L *= (xq - x[b]) / (x[a] - x[b])
        val += y[a] * L
    return float(val), idx, bool(xq < x.min() or xq > x.max())


def wls3(x, y, xq, sigma=WLS_SIGMA):
    """三点线性加权最小二乘：最近 3 点，w=exp(-(d/σ)^2)，拟合 y=ax+b，再算 a·xq+b（不强制过点）。"""
    x = np.asarray(x, float); y = np.asarray(y, float)
    d = np.abs(x - xq); order = np.argsort(d, kind='stable')[:3]; dd = d[order]
    w = np.exp(-(dd / sigma) ** 2)
    A = np.c_[x[order], np.ones(len(order))]; W = np.diag(w)
    coef = np.linalg.solve(A.T @ W @ A, A.T @ W @ y[order])
    fit = A @ coef
    return (float(coef[0] * xq + coef[1]), order.tolist(), w.tolist(), float(coef[0]), float(coef[1]),
            float(np.abs(fit - y[order]).max()), bool(xq < x.min() or xq > x.max()))


def deviation_e(x, y, xq):
    """3 mm 等距三点线性偏差估计：取离 xq 最近的 3 点（相邻三格），e=(y_- - 2y_0 + y_+)/2；另给全行内点 e。"""
    x = np.asarray(x, float); y = np.asarray(y, float)
    near = sorted(np.argsort(np.abs(x - xq), kind='stable')[:3].tolist())
    i0 = near[1]
    e = float((y[i0 - 1] - 2 * y[i0] + y[i0 + 1]) / 2.0)
    e_all = [float((y[i - 1] - 2 * y[i] + y[i + 1]) / 2.0) for i in range(1, len(y) - 1)]
    return e, near, e_all


def selftest():
    x = np.arange(8) * 3.0
    yc = 1 + 2 * x - 0.3 * x ** 2 + 0.02 * x ** 3
    for q in (0.0, 4.3, 9.5, 13.7, 21.0):
        v, _ = spline_not_a_knot(x, yc, q)
        assert abs(v - (1 + 2 * q - 0.3 * q ** 2 + 0.02 * q ** 3)) < 1e-9, ('spline', q, v)
    yq = 2 + 0.5 * x - 0.03 * x ** 2
    for q in (0.4, 9.5, 19.3):
        v, idx, _ = lagrange3(x, yq, q)
        assert abs(v - (2 + 0.5 * q - 0.03 * q ** 2)) < 1e-9, ('lagrange', q)
        assert len(idx) == 3 and idx == sorted(idx) and idx[-1] - idx[0] == 2
    v, idx, h, w, _ = loess_quad(x, yq, 9.5)
    assert abs(v - (2 + 0.5 * 9.5 - 0.03 * 9.5 ** 2)) < 1e-9 and min(w) > 0 and len(idx) == 4, ('loess', v, w)
    yl = 0.4 + 0.02 * x
    v, idx, w, a, b, res, _ = wls3(x, yl, 9.5)
    assert abs(v - (0.4 + 0.02 * 9.5)) < 1e-12 and res < 1e-12
    v, idx, w, a, b, res, _ = wls3(x, yq, 9.5)
    assert res > 1e-4, ('wls residual', res)
    yy = -(x ** 2) / 10.0
    e, near, e_all = deviation_e(x, yy, 9.5)
    assert near == [2, 3, 4] and abs(e - (-0.9)) < 1e-9, ('e', e, near)
    _, ex = spline_not_a_knot(x, yc, 25.0)
    assert ex is True
    return 'selftest ok: spline/lagrange/loess/wls/deviation/extrap 6 项全过'


# ================= 几何：仿射标定、行线/列线、垂线交点 ==================
def affine_fit(C):
    """用全部 88 个角点拟合 (列 c, 行 r) → 像素 (u, v) 的仿射映射（每格 = 3 mm）。"""
    idx = np.array([[c, r] for r in range(ROWS) for c in range(COLS)], float)
    A = np.c_[idx, np.ones(len(idx))]
    cu = np.linalg.lstsq(A, C[:, 0], rcond=None)[0]
    cv = np.linalg.lstsq(A, C[:, 1], rcond=None)[0]
    M = np.array([[cu[0], cu[1]], [cv[0], cv[1]]]); off = np.array([cu[2], cv[2]])
    rms_u = float(np.sqrt(np.mean((C[:, 0] - A @ cu) ** 2)))
    rms_v = float(np.sqrt(np.mean((C[:, 1] - A @ cv) ** 2)))
    return {'M': M, 'off': off, 'Minv': np.linalg.inv(M), 'rms_u': rms_u, 'rms_v': rms_v,
            'mm_per_px_row': float(SQUARE_MM / np.linalg.norm(M[:, 0])),
            'mm_per_px_col': float(SQUARE_MM / np.linalg.norm(M[:, 1]))}


def to_grid(aff, u, v):
    return aff['Minv'] @ (np.array([u, v], float) - aff['off'])


def row_lines(C):
    out = []
    for r in range(ROWS):
        pts = C[r * COLS:(r + 1) * COLS]
        A = np.c_[pts[:, 0], np.ones(COLS)]
        a, b = np.linalg.lstsq(A, pts[:, 1], rcond=None)[0]
        res = float(np.abs(pts[:, 1] - (a * pts[:, 0] + b)).max())
        out.append({'a': float(a), 'b': float(b), 'res_max': res})
    return out


def col_lines(C):
    out = []
    for c in range(COLS):
        pts = C[[r * COLS + c for r in range(ROWS)]]
        A = np.c_[pts[:, 1], np.ones(ROWS)]
        al, be = np.linalg.lstsq(A, pts[:, 0], rcond=None)[0]
        res = float(np.abs(pts[:, 0] - (al * pts[:, 1] + be)).max())
        out.append({'alpha': float(al), 'beta': float(be), 'res_max': res,
                    'angle_deg': float(math.degrees(math.atan(al)))})
    return out


def conf_label(res_max):
    return '高' if res_max <= 0.6 else ('中' if res_max <= 1.2 else '低')


# ================= 每张图的一条记录 ==================
def analyze_frame(cli, sd, f, Xref, rec_meta):
    rec = dict(rec_meta)
    rec.update({'pair': f['pair'], 'file': f['file'], 'ok': False, 'why': ''})
    if not f.get('ok'):
        rec['why'] = str(f.get('why') or '左右照片没算成'); return rec
    C = np.asarray(f['corners'], float); X = np.asarray(f['coords_mm'], float)
    img_path = sd / f['file']
    gray = cli.imread_gray(str(img_path))
    probe = detect_probe(gray)
    if not probe.get('ok'):
        rec['why'] = '探头识别失败：%s（需人工给定 ROI）' % probe.get('reason'); return rec
    px = float(probe['center'][0])
    aff = affine_fit(C); rl = row_lines(C); cl = col_lines(C)
    uP, vP = C[[ROW_TARGET * COLS + c for c in P_COLS], 0], C[[ROW_TARGET * COLS + c for c in P_COLS], 1]
    idxP = [ROW_TARGET * COLS + c for c in P_COLS]
    dy = X[idxP, 1] - Xref[idxP, 1]
    dx = X[idxP, 0] - Xref[idxP, 0]
    # 垂线与 8 条行（横）网格线的交点 I1..I8，从上到下（行 7 → 行 0）
    inter = []
    for k in range(1, ROWS + 1):
        r = ROWS - k
        v = rl[r]['a'] * px + rl[r]['b']
        g = to_grid(aff, px, v)
        row_pts = C[r * COLS:(r + 1) * COLS]
        gap = float(np.abs(row_pts[:, 0] - px).min())
        inter.append({'id': 'I%d' % k, 'row': r, 'line': '行%d' % r, 'u': float(px), 'v': float(v),
                      'X_mm': float((g[0] - P_COLS[0]) * SQUARE_MM), 'Y_mm': float(r * SQUARE_MM),
                      'res_px': rl[r]['res_max'], 'conf': conf_label(rl[r]['res_max']), 'gap_px': gap})
    # 竖网格线 vs 探头垂线：平行/重合 → 无交点
    vtop, vbot = float(C[:, 1].min()), float(C[:, 1].max())
    vlines = []
    for c in range(COLS):
        L = cl[c]; al, be = L['alpha'], L['beta']
        d_top = al * vtop + be - px; d_bot = al * vbot + be - px
        dmin = min(abs(d_top), abs(d_bot))
        if abs(al) < 1e-5:
            st = '重合' if abs(be - px) < 0.5 else '平行-无交点'
            vstar = None; note = '垂线与第%d列竖网格线夹角≈0' % c
            if st == '重合': note = '垂线与第%d列竖网格线几乎重合（间距 %.2f px）→ 无唯一交点' % (c, abs(be - px))
        else:
            vstar = (px - be) / al
            if vtop - 1 <= vstar <= vbot + 1:
                st = '相交'; note = '交点在板内 v=%.1f px' % vstar
            else:
                st = '无交点'; note = '两线夹角 %.2f°，交点外推到板外 v=%.0f px（板内最小水平间距 %.1f px ≈ %.2f mm）' % (L['angle_deg'], vstar, dmin, dmin * aff['mm_per_px_row'])
        vlines.append({'col': c, 'angle_deg': L['angle_deg'], 'v_star': None if vstar is None else float(vstar),
                       'status': st, 'note': note, 'dmin_px': float(dmin)})
    # 待求点：取 P1~P8 所在行（行 0）与垂线的交点 I8
    tgt = inter[ROWS - 1]
    xq = tgt['X_mm']
    xq_lin = float((uP[0] - px) / (uP[0] - uP[-1]) * (S_TARGET[-1] - S_TARGET[0]))
    # 四种算法
    cs_v, cs_ex = spline_not_a_knot(S_TARGET, dy, xq)
    lo_v, lo_idx, lo_h, lo_w, lo_ex = loess_quad(S_TARGET, dy, xq)
    la_v, la_idx, la_ex = lagrange3(S_TARGET, dy, xq)
    wl_v, wl_idx, wl_w, wl_a, wl_b, wl_res, wl_ex = wls3(S_TARGET, dy, xq)
    e_v, e_idx, e_all = deviation_e(S_TARGET, dy, xq)
    # 8 行稳定性：每一行（行0..7 的 col1..8）都代入同一个 xq 做样条，看行间起伏
    row_vals = []
    for r in range(ROWS):
        ii = [r * COLS + c for c in P_COLS]
        yr = X[ii, 1] - Xref[ii, 1]
        row_vals.append(float(spline_not_a_knot(S_TARGET, yr, xq)[0]))
    rec.update({
        'ok': True,
        'img_wh': [int(gray.shape[1]), int(gray.shape[0])],
        'probe': {'bbox': [int(v) for v in probe['bbox']], 'center': [float(probe['center'][0]), float(probe['center'][1])],
                  'thr': probe.get('thr'), 'pixels': probe.get('pixels'), 'span': probe.get('span')},
        'affine': {'rms_u': aff['rms_u'], 'rms_v': aff['rms_v'], 'mm_per_px_row': aff['mm_per_px_row'],
                   'mm_per_px_col': aff['mm_per_px_col']},
        'target': {'u': float(px), 'v': float(tgt['v']), 'x_mm': float(xq), 'x_mm_linear': xq_lin},
        'P': [{'name': 'P%d' % (i + 1), 'col': P_COLS[i], 'index': int(idxP[i]),
               'u': float(uP[i]), 'v': float(vP[i]), 's_mm': float(S_TARGET[i]),
               'dy_mm': float(dy[i]), 'dx_mm': float(dx[i]), 'X3_mm': [float(v) for v in X[idxP[i]]]} for i in range(8)],
        'I': inter, 'vlines': vlines,
        'grid': {'rows': [[x['a'], x['b']] for x in rl], 'cols': [[x['alpha'], x['beta']] for x in cl]},
        'algos': {
            'cs': {'name': '三次样条 CubicSpline', 'value': cs_v, 'extrap': cs_ex,
                   'points': 'P1~P8（全部 8 点）', 'note': 'not-a-knot 边界，C2 连续' },
            'loess': {'name': 'LOESS 局部二次', 'value': lo_v, 'extrap': lo_ex,
                      'points': ','.join('P%d' % (i + 1) for i in lo_idx),
                      'note': 'tricube w=(1-(d/h)^3)^3；k=4（span=4/8=50%%）；h=%.2f mm；权重 %s' % (lo_h, ' / '.join('%.3f' % w for w in lo_w))},
            'para': {'name': '分段抛物线（三点拉格朗日）', 'value': la_v, 'extrap': la_ex,
                     'points': ','.join('P%d' % (i + 1) for i in la_idx),
                     'note': '待求点落在区间 P%d–P%d，取该区间 + 右邻点 P%d 共 3 点' % (la_idx[0] + 1, la_idx[1] + 1, la_idx[2] + 1) if la_idx[2] == la_idx[0] + 2 else '取 P%d,P%d,P%d' % tuple(i + 1 for i in la_idx)},
            'wls': {'name': '三点线性加权 WLS', 'value': wl_v, 'extrap': wl_ex,
                    'points': ','.join('P%d' % (i + 1) for i in wl_idx),
                    'note': '高斯 w=exp(-(d/%.0f mm)^2)；权重 %s；拟合 y=ax+b 不过点（三点最大残差 %.4f mm）' % (WLS_SIGMA, ' / '.join('%.3f' % w for w in wl_w), wl_res),
                    'weights': wl_w, 'slope': wl_a, 'intercept': wl_b, 'resid_max': wl_res},
        },
        'loess_detail': {'idx': lo_idx, 'h_mm': lo_h, 'weights': lo_w},
        'e': {'value': e_v, 'triple': [i + 1 for i in e_idx], 'exceed': bool(abs(e_v) > EPS_MM), 'all': e_all,
              'eps_mm': EPS_MM},
        'row_spread': {'cs': row_vals, 'min': min(row_vals), 'max': max(row_vals)},
    })
    return rec


def fmt_table(rec):
    L = []
    L.append('| 交点 | 像素 (u,v) px | 标定 mm (X,Y) | 棋盘格线 | 置信度 |')
    L.append('|---|---|---|---|---|')
    for it in rec['I']:
        L.append('| %s | (%.1f, %.1f) | (%.2f, %.2f) | %s（第 %d 行角点） | %s（行线残差 %.2f px） |' % (
            it['id'], it['u'], it['v'], it['X_mm'], it['Y_mm'], it['line'], it['row'] + 1, it['conf'], it['res_px']))
    return '\n'.join(L)


def main():
    if '--selftest' in sys.argv:
        print(selftest()); return
    print(selftest())
    tc, ts = bc._modules()
    calib = tc.load_calib(bc.resolve_session_dir(CALIB_SESSION))
    calib, note = bc.overlay_intrinsics(calib, bc.resolve_session_dir(MONO_L), bc.resolve_session_dir(MONO_R))
    cli = tc._cli()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    allrecs = []
    for sess, gname in SESSIONS:
        sd = bc.resolve_session_dir(sess)
        res = ts.run_stereo_tracking(str(sd), COLS, ROWS, SQUARE_MM, calib=calib)
        fr = res['frames']; Xref = np.asarray(fr[0]['coords_mm'], float)
        for i, f in enumerate(fr):
            meta = {'group': gname, 'session': sess, 'no': i + 1, 'phase': PHASE[i] if i < len(PHASE) else '', 'dial': DIAL[sess][i] if i < 9 else None}
            rec = analyze_frame(cli, sd, f, Xref, meta)
            allrecs.append(rec)
            if rec['ok']:
                print(gname, rec['pair'], 'x=%.3f mm' % rec['target']['x_mm'],
                      'cs=%.4f loess=%.4f para=%.4f wls=%.4f e=%.4f%s' % (
                          rec['algos']['cs']['value'], rec['algos']['loess']['value'], rec['algos']['para']['value'],
                          rec['algos']['wls']['value'], rec['e']['value'], ' [e超限]' if rec['e']['exceed'] else ''))
            else:
                print(gname, rec['pair'], 'FAILED:', rec['why'])
    (OUT_DIR / 'results.json').write_text(json.dumps(allrecs, ensure_ascii=False, indent=1), encoding='utf-8')
    print('saved', OUT_DIR / 'results.json')
    try:
        import interp_plot
        interp_plot.render_all(allrecs, ROOT, OUT_DIR)
        print('figures rendered')
    except ImportError as exc:
        print('interp_plot missing:', exc)


if __name__ == '__main__':
    main()
