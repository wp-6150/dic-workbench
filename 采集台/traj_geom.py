# -*- coding: utf-8 -*-
"""棋盘格位姿与双目几何（纯算法，不依赖 Flask 路由）。

从 traj_core 拆出来的公共几何：单相机位姿候选与挑选（solve_pose）、
双目三角化（triangulate）以及三角化后的重投影误差（reproj_rms）。
"""
from __future__ import annotations

import cv2
import numpy as np


def _pose_candidates(obj, img, K, D, prev):
    """收集候选位姿：IPPE 的全部解 + 无初值迭代解 + 以上一帧为初值的迭代解（后两者只为连续性/兜底）。"""
    cands = []
    try:
        _, rvs, tvs, _ = cv2.solvePnPGeneric(obj, img, K, D, flags=cv2.SOLVEPNP_IPPE)
        rvs = list(rvs) if rvs is not None else []
        tvs = list(tvs) if tvs is not None else []
        for rv, tv in zip(rvs[:4], tvs[:4]):
            cands.append((np.asarray(rv, float).reshape(3, 1), np.asarray(tv, float).reshape(3, 1)))
    except cv2.error:
        pass
    try:
        ok, rv, tv = cv2.solvePnP(obj, img, K, D, flags=cv2.SOLVEPNP_ITERATIVE)
        if ok:
            cands.append((np.asarray(rv, float).reshape(3, 1), np.asarray(tv, float).reshape(3, 1)))
    except cv2.error:
        pass
    if prev is not None:
        try:
            ok, rv, tv = cv2.solvePnP(obj, img, K, D, rvec=prev[0].astype(np.float64).copy(),
                                      tvec=prev[1].astype(np.float64).copy(), useExtrinsicGuess=True,
                                      flags=cv2.SOLVEPNP_ITERATIVE)
            if ok:
                cands.append((np.asarray(rv, float).reshape(3, 1), np.asarray(tv, float).reshape(3, 1)))
        except cv2.error:
            pass
    return cands


def solve_pose(obj, corners, K, D, prev=None):
    """解棋盘格在相机系的位姿 (rvec, tvec) 与重投影 RMS（px）。返回 (rvec, tvec, rms, why)。

    规则：角点必须全在相机前方（Z>0，滤掉镜像假解）；先比重投影 RMS（差 0.05 px 以内算打平）；
    打平时优先离上一帧位姿最近的解（连续性），没有上一帧就取旋转量更小（更接近正对镜头）的解。
    """
    obj32 = np.ascontiguousarray(obj, dtype=np.float32)
    img = np.ascontiguousarray(corners, dtype=np.float32).reshape(-1, 1, 2)
    obj64 = obj32.astype(np.float64)
    pts = corners.reshape(-1, 2).astype(np.float64)
    best = None
    for rv, tv in _pose_candidates(obj32, img, K, D, prev):
        R = cv2.Rodrigues(rv)[0]
        P = obj64 @ R.T + tv.reshape(1, 3)
        if not np.all(np.isfinite(P)) or float(P[:, 2].min()) <= 0.0:
            continue
        proj = cv2.projectPoints(obj32, rv, tv, K, D)[0].reshape(-1, 2).astype(np.float64)
        e = proj - pts
        rms = float(np.sqrt(np.mean(np.sum(e * e, axis=1))))
        tilt = float(np.linalg.norm(rv))
        near = None
        if prev is not None:
            near = float(np.linalg.norm(rv - prev[0])) * 50.0 + float(np.linalg.norm(tv - prev[1]))
        if best is None or rms < best["rms"] - 0.05:
            best = {"rms": rms, "rv": rv, "tv": tv, "tilt": tilt, "near": near}
        elif abs(rms - best["rms"]) <= 0.05:
            if near is not None and best["near"] is not None:
                better = near < best["near"] - 1e-6
            else:
                better = tilt < best["tilt"] - 1e-6
            if better:
                best = {"rms": rms, "rv": rv, "tv": tv, "tilt": tilt, "near": near}
    if best is None:
        return None, None, None, "位姿解不出来（角点不在相机前方，可能整块板反了或识别错误）"
    return best["rv"], best["tv"], best["rms"], None


def K_matrix(intr):
    return np.array([[intr["fx"], 0.0, intr["cx"]], [0.0, intr["fy"], intr["cy"]], [0.0, 0.0, 1.0]],
                    dtype=np.float64)


def D_vec(intr):
    return np.array(intr["dist"], dtype=np.float64).reshape(-1, 1)


def triangulate(ptsL, ptsR, KL, DL, KR, DR, R, T):
    """去畸变后三角化。返回 (X N×3 左相机系 mm 或 None, why)。R、T 把左相机系点变到右相机系：X_R = R·X_L + T。"""
    aL = np.asarray(ptsL, dtype=np.float64).reshape(-1, 1, 2)
    aR = np.asarray(ptsR, dtype=np.float64).reshape(-1, 1, 2)
    if len(aL) == 0 or len(aL) != len(aR):
        return None, "左右角点数不一致"
    try:
        uL = cv2.undistortPoints(aL, KL, DL).reshape(-1, 2)
        uR = cv2.undistortPoints(aR, KR, DR).reshape(-1, 2)
        P1 = np.hstack([np.eye(3), np.zeros((3, 1))])
        P2 = np.hstack([np.asarray(R, float).reshape(3, 3), np.asarray(T, float).reshape(3, 1)])
        Xh = cv2.triangulatePoints(P1, P2, uL.T.astype(np.float64), uR.T.astype(np.float64))
    except cv2.error as e:
        return None, "三角化失败：%s" % e
    X = (Xh[:3] / Xh[3]).T
    if not np.all(np.isfinite(X)) or float(X[:, 2].min()) <= 0.0:
        return None, "三角化结果不在相机前方（左右角点配错了，或外参不对）"
    return X, None


def reproj_rms(X, ptsL, ptsR, KL, DL, KR, DR, R, T):
    """把三角化的点分别投影回左右相机，与检测角点比较。返回 (rmsL, rmsR, rms_all, max_px)。"""
    X32 = np.ascontiguousarray(X, dtype=np.float32).reshape(-1, 1, 3)
    aL = np.asarray(ptsL, dtype=np.float64).reshape(-1, 2)
    aR = np.asarray(ptsR, dtype=np.float64).reshape(-1, 2)
    rvR, _ = cv2.Rodrigues(np.asarray(R, float).reshape(3, 3))
    pL = cv2.projectPoints(X32, np.zeros(3), np.zeros(3), KL, DL)[0].reshape(-1, 2).astype(np.float64)
    pR = cv2.projectPoints(X32, rvR, np.asarray(T, float).reshape(3, 1), KR, DR)[0].reshape(-1, 2).astype(np.float64)
    eL = np.linalg.norm(pL - aL, axis=1)
    eR = np.linalg.norm(pR - aR, axis=1)
    e = np.concatenate([eL, eR])
    rms = float(np.sqrt(np.mean(e * e)))
    return float(np.sqrt(np.mean(eL * eL))), float(np.sqrt(np.mean(eR * eR))), rms, float(e.max())
