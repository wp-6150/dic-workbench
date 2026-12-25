#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""平板屏幕标定板 · OpenCV 闭环验证脚本（可直接运行）。

输出：
  calibration.json  内参/畸变、OpenCV 口径 RMS、逐图/逐角点误差、多轮稳定性、重复性
  error_map.png     全场平均残差矢量与热图（看系统误差方向，不只看一个数）
  rms_bar.png       逐图 RMS 柱图（含 0.10 / 0.35 / 0.50 px 判档线）

用法：
  .venv/Scripts/python.exe 标定/verify_tablet_screen.py --images 照片目录 \
      --pattern checker --cols 11 --rows 8 --square-mm 10 \
      --truth 平板导出的真值.json --static 静态重复性帧目录 --out out/平板闭环验证

判档口径与 docs/decisions-calibration.md D3 一致：
  A ≤0.10 px，B 0.10~0.35，C 0.35~0.50，X >0.50（不接受）。
注意：重投影误差对全局尺度因子不敏感；square_mm 的真值准确度必须另由
外部可溯源长度基准（同框钢尺/量块/坐标测量）闭合，不能用 RMS 代替。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

import cv2
import numpy as np

IMG_EXT = ("*.png", "*.jpg", "*.jpeg", "*.bmp", "*.tif", "*.tiff")


def imread_any(path: str) -> np.ndarray | None:
    """中文路径安全读取（cv2.imread 在 Windows 中文路径常返回 None）。"""
    buf = np.fromfile(path, dtype=np.uint8)
    return cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE) if buf.size else None


def detect(gray: np.ndarray, pattern: str, cols: int, rows: int) -> np.ndarray | None:
    if pattern == "checker":
        ok, pts = cv2.findChessboardCornersSB(gray, (cols, rows), flags=0)
        return pts.reshape(-1, 2).astype(np.float64) if ok else None
    flag = (cv2.CALIB_CB_ASYMMETRIC_GRID if pattern == "asym_dots"
            else cv2.CALIB_CB_SYMMETRIC_GRID) | cv2.CALIB_CB_CLUSTERING
    ok, pts = cv2.findCirclesGrid(gray, (cols, rows), flags=flag)
    return pts.reshape(-1, 2).astype(np.float64) if ok else None


def object_points(cols: int, rows: int, square_mm: float) -> np.ndarray:
    return np.array([(c * square_mm, r * square_mm, 0.0)
                     for r in range(rows) for c in range(cols)], dtype=np.float32)


def reprojection(K: np.ndarray, D: np.ndarray, rvec: np.ndarray, tvec: np.ndarray,
                 obj: np.ndarray, img_pts: np.ndarray) -> np.ndarray:
    proj, _ = cv2.projectPoints(obj, rvec, tvec, K, D)
    return proj.reshape(-1, 2) - img_pts


def calibrate_one(objs, imgs, size):
    ret, K, D, rvecs, tvecs = cv2.calibrateCamera(objs, imgs, size, None, None)
    errs = [reprojection(K, D, rv, tv, o, p)
            for o, p, rv, tv in zip(objs, imgs, rvecs, tvecs)]
    return {"rms_px": float(ret), "K": K, "D": D, "rvecs": rvecs,
            "tvecs": tvecs, "errs": errs,
            "mean_point_err_px": float(np.mean([np.linalg.norm(e, axis=1).mean() for e in errs]))}


def grade(rms: float) -> str:
    return "A" if rms <= 0.10 else "B" if rms <= 0.35 else "C" if rms <= 0.50 else "X"


def draw_error_map(mean_vec: np.ndarray, mean_norm: np.ndarray, out: str):
    """均方根残差热图 + 平均残差矢量方向；系统偏移会成片同向，随机噪声不会。"""
    cell, pad = 24, 40
    h, w = mean_norm.shape
    scale = np.nanpercentile(mean_norm, 99) if np.isfinite(mean_norm).any() else 1.0
    scale = max(float(scale), 0.05)
    rgb = np.full((h * cell + 2 * pad, w * cell + 2 * pad, 3), 24, np.uint8)
    for r in range(h):
        for c in range(w):
            v = float(mean_norm[r, c])
            if not np.isfinite(v):
                continue
            t = min(1.0, v / scale)
            color = (int(60 + 195 * t), int(60 + 90 * (1 - t)), int(255 * (1 - t)))
            y0, x0 = pad + r * cell, pad + c * cell
            cv2.rectangle(rgb, (x0 + 1, y0 + 1), (x0 + cell - 2, y0 + cell - 2), color, -1)
            vx, vy = mean_vec[r, c]
            mag = float(np.hypot(vx, vy))
            if mag > 1e-6:
                L = min(8.0, mag * 20) / mag
                cv2.arrowedLine(rgb, (x0 + cell // 2, y0 + cell // 2),
                                (int(x0 + cell // 2 + vx * L), int(y0 + cell // 2 + vy * L)),
                                (255, 255, 255), 1, tipLength=0.35)
    cv2.putText(rgb, "mean reprojection residual (px), arrow = bias direction",
                (pad, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (230, 230, 230), 1)
    cv2.imencode(".png", rgb)[1].tofile(out)


def draw_rms_bar(per_image: list, out: str):
    vals = [x["rms_px"] for x in per_image]
    W, H, pad, top = max(640, 24 * len(vals) + 80), 320, 40, 50
    im = np.full((H, W, 3), 24, np.uint8)
    mx = max(max(vals or [0.1]), 0.55)
    for t, col in ((0.10, (0, 220, 120)), (0.35, (0, 160, 255)), (0.50, (0, 0, 255))):
        y = H - 40 - int((t / mx) * (H - 90))
        cv2.line(im, (pad, y), (W - 10, y), col, 1)
        cv2.putText(im, "%.2f" % t, (2, y + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.4, col, 1)
    bw = max(4, (W - 2 * pad) // max(1, len(vals)) - 2)
    for i, v in enumerate(vals):
        x = pad + i * (bw + 2)
        h = int((v / mx) * (H - 90))
        col = (0, 0, 255) if v > 0.50 else (0, 160, 255) if v > 0.35 else (0, 220, 120)
        cv2.rectangle(im, (x, H - 40 - h), (x + bw, H - 40), col, -1)
    cv2.putText(im, "per-image RMS (px)  A<=0.10  B<=0.35  C<=0.50  X>0.50",
                (pad, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (230, 230, 230), 1)
    cv2.imencode(".png", im)[1].tofile(out)


def stability(objs, imgs, size, folds=3):
    if len(objs) < folds * 2:
        return {"note": "照片不足，未做多轮稳定性"}
    runs = []
    for k in range(folds):
        sel = [i for i in range(len(objs)) if i % folds == k]
        r = calibrate_one([objs[i] for i in sel], [imgs[i] for i in sel], size)
        runs.append({"fold": k + 1, "n": len(sel), "rms_px": r["rms_px"],
                     "fx": float(r["K"][0, 0]), "fy": float(r["K"][1, 1]),
                     "cx": float(r["K"][0, 2]), "cy": float(r["K"][1, 2]),
                     "k1": float(r["D"][0, 0]), "k2": float(r["D"][0, 1]),
                     "p1": float(r["D"][0, 2]), "p2": float(r["D"][0, 3])})
    keys = ("fx", "fy", "cx", "cy", "k1", "k2", "p1", "p2")
    std = {k: float(np.std([r[k] for r in runs], ddof=1)) for k in keys}
    std["fx_rel_pct"] = 100.0 * std["fx"] / np.mean([r["fx"] for r in runs])
    return {"folds": runs, "std": std, "target": "科研级 σ_fx/fx < 0.1%；普通 < 0.5%"}


def static_repeat(paths, pattern, cols, rows):
    pts = []
    for p in paths:
        g = imread_any(p)
        if g is None:
            continue
        d = detect(g, pattern, cols, rows)
        if d is not None and len(d) == cols * rows:
            pts.append(d)
    if len(pts) < 3:
        return {"note": "有效静态帧 <3，未统计重复性"}
    # 同名角点对齐：SB 在对称棋盘上可能整板 180° 反序，先按参考帧翻正再统计
    ref = pts[0].reshape(rows, cols, 2)
    aligned = [pts[0]]
    for p in pts[1:]:
        q = p.reshape(rows, cols, 2)
        cands = (q, q[::-1, ::-1])
        best = min(cands, key=lambda z: float(np.median(np.linalg.norm(
            z.reshape(-1, 2) - ref.reshape(-1, 2), axis=1))))
        aligned.append(best.reshape(-1, 2))
    a = np.stack(aligned)
    su, sv = a[:, :, 0].std(axis=0, ddof=1), a[:, :, 1].std(axis=0, ddof=1)
    sig = np.hypot(su, sv) / np.sqrt(2)
    return {"frames": len(pts), "features": cols * rows,
            "mean_sigma_px": float(sig.mean()), "max_sigma_px": float(sig.max()),
            "mean_su_px": float(su.mean()), "mean_sv_px": float(sv.mean()),
            "target": "科研级 0.02~0.05 px（同帧同点、板与相机不动）；普通 <0.10~0.15 px"}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--images", required=True, help="多姿态标定照片目录")
    ap.add_argument("--pattern", choices=("checker", "dots", "asym_dots"), default="checker")
    ap.add_argument("--cols", type=int, default=11, help="内角点数（列）；圆点阵列为圆点数")
    ap.add_argument("--rows", type=int, default=8)
    ap.add_argument("--square-mm", type=float, default=10.0, help="方格物理边长 mm（须实测）")
    ap.add_argument("--truth", help="tablet.html 导出的真值 JSON（可选，核对尺度来源）")
    ap.add_argument("--static", help="静态重复性帧目录（可选，板与相机全程不动）")
    ap.add_argument("--out", default="out/平板闭环验证")
    a = ap.parse_args()

    paths = sorted(p for e in IMG_EXT for p in glob.glob(os.path.join(a.images, e)))
    if not paths:
        raise SystemExit("没找到照片: %s" % a.images)
    obj0 = object_points(a.cols, a.rows, a.square_mm)
    objs, imgs, used, size = [], [], [], None
    for p in paths:
        g = imread_any(p)
        if g is None:
            continue
        d = detect(g, a.pattern, a.cols, a.rows)
        if d is None or len(d) != a.cols * a.rows:
            continue
        size = (g.shape[1], g.shape[0])
        objs.append(obj0.copy())
        imgs.append(d.astype(np.float32))
        used.append(os.path.basename(p))
    if len(objs) < 5:
        raise SystemExit("有效标定图只有 %d 张（至少 5 张，建议 ≥15 张多姿态）" % len(objs))

    r = calibrate_one(objs, imgs, size)
    all_err = np.stack(r["errs"])  # (N, K, 2)
    vec = all_err.mean(axis=0).reshape(a.rows, a.cols, 2)
    norm = np.linalg.norm(all_err, axis=2).mean(axis=0).reshape(a.rows, a.cols)
    per_image = [{"file": f, "rms_px": float(np.sqrt((e ** 2).sum(axis=1).mean())),
                  "mean_px": float(np.linalg.norm(e, axis=1).mean()),
                  "max_px": float(np.linalg.norm(e, axis=1).max())}
                 for f, e in zip(used, r["errs"])]

    os.makedirs(a.out, exist_ok=True)
    draw_error_map(vec, norm, os.path.join(a.out, "error_map.png"))
    draw_rms_bar(per_image, os.path.join(a.out, "rms_bar.png"))
    report = {
        "schema": "dic-tablet-verify/1", "pattern": a.pattern,
        "cols": a.cols, "rows": a.rows, "square_mm": a.square_mm,
        "n_images": len(objs), "image_size": list(size),
        "rms_px": r["rms_px"], "mean_point_err_px": r["mean_point_err_px"],
        "grade": grade(r["rms_px"]), "rms_definition": "cv2.calibrateCamera retval (全点 RMS)",
        "K": r["K"].tolist(), "dist": r["D"].tolist(),
        "per_image": per_image,
        "mean_residual_field_vx_vy": vec.tolist(),
        "mean_residual_norm_px": norm.tolist(),
        "multi_round_stability": stability(objs, imgs, size),
        "static_repeatability": (static_repeat(
            sorted(p for e in IMG_EXT for p in glob.glob(os.path.join(a.static, e))),
            a.pattern, a.cols, a.rows) if a.static else None),
    }
    if a.truth:
        t = json.load(open(a.truth, encoding="utf-8"))
        cal = t.get("calibration", {})
        sq_px = t.get("pattern", {}).get("square_px")
        mm_from_truth = cal.get("mm_per_px", 0) * sq_px if sq_px else None
        report["scale_closure"] = {
            "source": cal.get("source"), "truth_mm_per_px": cal.get("mm_per_px"),
            "square_mm_from_truth": mm_from_truth, "square_mm_input": a.square_mm,
            "rel_diff_pct": (100.0 * (a.square_mm - mm_from_truth) / mm_from_truth)
            if mm_from_truth else None,
            "note": "RMS 对全局尺度不敏感；本项只核对尺度来源是否一致，不能替代外部长度基准实测。",
        }
    with open(os.path.join(a.out, "calibration.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print("有效图 %d/%d，RMS %.4f px（%s 档），逐图最差 %.4f px" % (
        len(objs), len(paths), r["rms_px"], report["grade"], max(x["rms_px"] for x in per_image)))
    print("多轮 σ_fx/fx = %.4f%%；结果在 %s" % (
        report["multi_round_stability"].get("std", {}).get("fx_rel_pct", float("nan")), a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
