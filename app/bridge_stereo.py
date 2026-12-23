# -*- coding: utf-8 -*-
"""实验五 · 外参兜底重解（从 bridge_core 拆出，给核心文件腾出 20 KB 余量）：
标定来源写的外参与本次照片对不上时，内参用选定的（固定），
只用本次会话的成对照片重解 R、T（cv2.stereoCalibrate + CALIB_FIX_INTRINSIC）。"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import numpy as np

CAPTURE_DIR = Path(__file__).resolve().parent.parent / "采集台"


def _modules():
    p = str(CAPTURE_DIR)
    if p not in sys.path:
        sys.path.insert(0, p)
    import traj_core as tc
    import traj_stereo as ts
    return tc, ts


def _reorder4(corners, cols, rows):
    g = np.asarray(corners, dtype=np.float64).reshape(int(rows), int(cols), 2)
    return [g.reshape(-1, 2), g[::-1, ::-1].reshape(-1, 2), g[::-1, :].reshape(-1, 2), g[:, ::-1].reshape(-1, 2)]


def resolve_stereo_extrinsic(session_dir, calib, cols, rows, square_mm):
    """用本次会话自己的成对照片 + 标定的内参重解 R、T。返回 (新的标定副本, 立体 RMS, 用上的对数)。"""
    import cv2
    tc, ts = _modules()
    geo = ts.stereo_from_calib(calib)
    KL, DL, KR, DR = geo["KL"], geo["DL"], geo["KR"], geo["DR"]
    cli = tc._cli()
    d = Path(session_dir)
    pairs, _mode = cli.build_pairs(cli.list_images(str(d / "raw" / "left")),
                                   cli.list_images(str(d / "raw" / "right")), [])
    if not pairs:
        raise ValueError("本次会话没有能配对的左右照片，解不出外参")
    obj = cli.board_object_points(cols, rows, square_mm).astype(np.float32)
    objs, img_l, img_r = [], [], []
    prev_l, shape0 = None, None
    for _key, lp, rp in pairs:
        gl, gr = cli.imread_gray(str(lp)), cli.imread_gray(str(rp))
        if gl is None or gr is None:
            continue
        rl, _ml = cli.detect_corners(gl, (cols, rows), "auto")
        rr, _mr = cli.detect_corners(gr, (cols, rows), "auto")
        if rl is None or rr is None or len(rl) != cols * rows or len(rr) != cols * rows:
            continue
        cand_l = _reorder4(rl, cols, rows)
        left = cand_l[0] if prev_l is None else min(
            cand_l, key=lambda c: float(np.median(np.linalg.norm(c - prev_l, axis=1))))
        right = min(_reorder4(rr, cols, rows), key=lambda c: float((c - left).std(axis=0).sum()))
        objs.append(obj)
        img_l.append(np.ascontiguousarray(left, dtype=np.float32))
        img_r.append(np.ascontiguousarray(right, dtype=np.float32))
        prev_l = left
        if shape0 is None:
            shape0 = (int(gl.shape[1]), int(gl.shape[0]))
    n = len(objs)
    if n < 3:
        raise ValueError("本次会话能同时检出 %d×%d 内角点的配对只有 %d 对（至少 3 对），解不出外参" % (cols, rows, n))
    size = shape0
    sz = calib.get("image_size") if isinstance(calib, dict) else None
    if isinstance(sz, (list, tuple)) and len(sz) == 2:
        try:
            size = (int(sz[0]), int(sz[1]))
        except (TypeError, ValueError):
            pass
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 500, 1e-10)
    s_rms, _, _, _, _, R, T, _, _ = cv2.stereoCalibrate(
        objs, img_l, img_r, KL.copy(), DL.reshape(1, -1), KR.copy(), DR.reshape(1, -1), size,
        flags=cv2.CALIB_FIX_INTRINSIC, criteria=crit)
    R = np.asarray(R, dtype=np.float64)
    T = np.asarray(T, dtype=np.float64).reshape(3)
    s_rms = float(s_rms)
    if not np.isfinite(s_rms) or s_rms > 1.0:
        raise ValueError("用本次 %d 对照片重解外参的立体误差 %.2f px（超过 1.0 px），这些照片解不出可靠的外参" % (n, s_rms))
    cal2 = copy.deepcopy(calib)
    cal2["stereo"] = {"R": R.tolist(), "T_mm": T.tolist(), "baseline_mm": float(np.linalg.norm(T)),
                      "rms_px": s_rms,
                      "rel_rotation_deg": float(np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1)))),
                      "used_pairs": [str(k) for k, _l, _r in pairs], "resolved_from_session": True}
    return cal2, s_rms, n


def grid_badness(X, cols, rows, square_mm):
    """三维网格相邻角点间距相对真实格边长的最大偏离（0.01 表示都在 ±1% 内）。"""
    Xa = np.asarray(X, dtype=float).reshape(int(rows), int(cols), 3)
    parts = []
    if int(cols) > 1:
        parts.append(np.linalg.norm(Xa[:, 1:, :] - Xa[:, :-1, :], axis=2).ravel())
    if int(rows) > 1:
        parts.append(np.linalg.norm(Xa[1:, :, :] - Xa[:-1, :, :], axis=2).ravel())
    if not parts:
        return 0.0
    vals = np.concatenate(parts) / float(square_mm)
    return float(max(abs(float(vals.max()) - 1.0), abs(float(vals.min()) - 1.0)))


def fix_grid_pairing(fr, cols, rows, square_mm, calib):
    """左右角点配对后三维网格被明显拉歪时（棋盘格左右对称，右侧角点可能被镜像着配上，重投影误差照样很小）：
    把右侧角点在 4 种重排里各三角化一次，取「相邻角点三维间距最接近真实格子边长」的那种。失败返回 None。"""
    import traj_geom as tg
    _tc, ts = _modules()
    geo = ts.stereo_from_calib(calib)
    KL, DL, KR, DR = geo["KL"], geo["DL"], geo["KR"], geo["DR"]
    Rm, T = geo["Rmat"], geo["T"]
    L = np.asarray(fr.get("corners"), dtype=np.float64).reshape(-1, 2)
    Rraw = np.asarray(fr.get("corners_r"), dtype=np.float64).reshape(int(rows), int(cols), 2)
    best = None
    for k, g in enumerate([Rraw, Rraw[::-1, ::-1], Rraw[::-1, :], Rraw[:, ::-1]]):
        pts = np.ascontiguousarray(g.reshape(-1, 2))
        X, why = tg.triangulate(L, pts, KL, DL, KR, DR, Rm, T)
        if why:
            continue
        rms = tg.reproj_rms(X, L, pts, KL, DL, KR, DR, Rm, T)
        bad = grid_badness(X, cols, rows, square_mm)
        comb = float(rms[2])
        if best is None or (bad, comb) < best[0]:
            best = ((bad, comb), k, X, pts, comb)
    if best is None or best[0][0] > 0.35:
        return None
    _score, k, X, pts, comb = best
    return {"coords_mm": np.round(X, 4).tolist(), "corners_r": np.round(pts, 3).tolist(),
            "reproj_rms_px": round(comb, 3),
            "flip_r": ("原序", "整体倒序(180°)", "上下翻转", "左右翻转")[k],
            "grid_fixed": True}
