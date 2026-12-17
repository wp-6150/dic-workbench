# -*- coding: utf-8 -*-
"""标定板位姿分析：由每帧 28 个角点的三维坐标反解板面姿态，量出板与相机的夹角。

用途：解释「相机 X 分量 ≠ 实际位移」——板面 X 轴与相机 X 轴有夹角 α 时，板面内沿 X 的纯平移
在相机系里是 (Δs·cosα, ·, Δs·sinα)；只取 ΔX 会少 cosα。这里用 Kabsch 把名义板（列×行·方格）
刚体配准到三角化点，拿 R 的三列当板面 X/Y/Z 轴，给出：
  alpha_x_deg     板面 X 轴与相机 X 轴夹角（度）
  normal_tilt_deg 板面法向与相机 Z 轴夹角（度）
  shape_rms_mm    28 点对名义板的刚体配准残差（板面形状误差）
只依赖 numpy；没有 numpy 的纯接口测试环境不会调到 attach（写接口自测也都装了 numpy）。
"""
from __future__ import annotations

import math

import numpy as np


def _nominal(cols, rows, square_mm):
    idx = np.arange(cols * rows)
    return np.stack([(idx % cols) * square_mm, (idx // cols) * square_mm, np.zeros(cols * rows)], axis=1).astype(float)


def _kabsch(P, Q):
    pc, qc = P.mean(0), Q.mean(0)
    H = (P - pc).T @ (Q - qc)
    U, _, Vt = np.linalg.svd(H)
    d = np.sign(np.linalg.det(Vt.T @ U.T))
    R = Vt.T @ np.diag([1.0, 1.0, d]) @ U.T
    return R, qc - R @ pc


def fit_board(coords, cols, rows, square_mm):
    """coords: N×3（顺序与 board_object_points 相同：i = r*cols + c）。返回板面姿态字典。"""
    Q = np.asarray(coords, dtype=float)
    P = _nominal(cols, rows, square_mm)
    if Q.shape != P.shape or not np.all(np.isfinite(Q)):
        raise ValueError("角点三维坐标数量不对：要 %d×3" % len(P))
    R, t = _kabsch(P, Q)
    e = np.linalg.norm((R @ P.T).T + t - Q, axis=1)
    ax, ay, az = R[:, 0], R[:, 1], R[:, 2]
    clamp = lambda v: max(-1.0, min(1.0, v))
    return {
        "alpha_x_deg": round(math.degrees(math.acos(clamp(abs(float(ax[0]))))), 3),
        "normal_tilt_deg": round(math.degrees(math.acos(clamp(abs(float(az[2]))))), 3),
        "x_axis": [round(float(v), 5) for v in ax],
        "y_axis": [round(float(v), 5) for v in ay],
        "z_axis": [round(float(v), 5) for v in az],
        "shape_rms_mm": round(float(np.sqrt(np.mean(e ** 2))), 4),
        "shape_max_mm": round(float(e.max()), 4),
    }


def attach(res):
    """把逐帧板面姿态 + 汇总挂到 /api/traj/run 结果 res['board_pose']。失败静默跳过（非关键字段）。"""
    try:
        cols, rows, sq = int(res.get("cols")), int(res.get("rows")), float(res.get("square_mm"))
        frames = res.get("frames") or []
        out = []
        for f in frames:
            if not f.get("ok") or len(f.get("coords_mm") or []) != cols * rows:
                out.append({"index": f.get("index"), "ok": False})
                continue
            d = fit_board(f["coords_mm"], cols, rows, sq)
            out.append({"index": f.get("index"), "ok": True, **d})
        good = [x for x in out if x.get("ok")]
        if not good:
            return
        ax = [x["alpha_x_deg"] for x in good]
        nt = [x["normal_tilt_deg"] for x in good]
        sr = [x["shape_rms_mm"] for x in good]
        res["board_pose"] = {
            "cols": cols, "rows": rows, "square_mm": sq, "frames": out,
            "summary": {"n": len(good), "alpha_x_deg": round(sum(ax) / len(ax), 3),
                        "alpha_x_min": min(ax), "alpha_x_max": max(ax),
                        "normal_tilt_deg": round(sum(nt) / len(nt), 3),
                        "normal_tilt_min": min(nt), "normal_tilt_max": max(nt),
                        "shape_rms_mm": round(sum(sr) / len(sr), 4), "shape_rms_max": max(sr),
                        "note": "板面 X 轴取名义板列方向（右），法向取名义板 Z 轴；刚体配准（Kabsch）到三角化角点。"},
        }
    except Exception:
        return
