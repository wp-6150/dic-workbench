# -*- coding: utf-8 -*-
"""造假数据：按真实相机的几何参数，渲染一对"左/右相机看到同一块棋盘格"的照片。

为什么需要它：真相机要今天下午才拍，但程序的正确性不能等到那时才发现。
用已知的内参、已知的基线去渲染，再让 calib_cli.py 把它们反解出来 ——
解出来的数和真值差多少，就是这套程序的账。

仿真几何按 profile.json 的真实参数缩半：
    真实 2592×1944、25 mm 镜头、2.2 µm 像素 → fx = 25/0.0022 ≈ 11364 px
    这里宽度取一半（1296）→ fx 也减半，视场角与真实相机**完全一致**
基线按 150 mm（可用 --baseline 改）。

用法：
    py -3.11 make_synthetic_session.py --out "…\_synthetic\sess01" --pairs 12
"""
from __future__ import annotations

import argparse
import json
import os

import cv2
import numpy as np


def imread_gray(path):
    buf = np.fromfile(path, dtype=np.uint8)      # 中文路径不能用 cv2.imread
    return cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)


def make_board_texture(cols, rows, sq_mm, px_per_mm=12.0):
    w_mm, h_mm = (cols + 1) * sq_mm, (rows + 1) * sq_mm
    W, H = int(round(w_mm * px_per_mm)), int(round(h_mm * px_per_mm))
    img = np.full((H, W), 255, np.uint8)
    step = sq_mm * px_per_mm
    for i in range(rows + 1):
        for j in range(cols + 1):
            if (i + j) % 2 == 0:
                y0, x0 = int(round(i * step)), int(round(j * step))
                img[y0:y0 + int(round(step)), x0:x0 + int(round(step))] = 0
    return img, w_mm, h_mm


def render(texture, tex_w_mm, sq_mm, K, D, rvec, tvec, size):
    """把平面贴图按"针孔 + 畸变"投到画面上。
    做法是从像素反推光线：像素 → 去畸变 → 相机系方向 → 与该板平面求交 → 取贴图颜色。
    这样出来的图严格满足 K、D、位姿，角点检测器能原样解回去。"""
    w, h = size
    xs, ys = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    pts = np.stack([xs.ravel(), ys.ravel()], 1).reshape(-1, 1, 2)
    und = cv2.undistortPoints(pts, K, D).reshape(-1, 2)
    rays = np.concatenate([und, np.ones((und.shape[0], 1), np.float32)], 1).astype(np.float64)

    Rm, _ = cv2.Rodrigues(np.asarray(rvec, np.float64).reshape(3, 1))
    t = np.asarray(tvec, np.float64).reshape(3)
    n = Rm[:, 2]
    denom = rays @ n
    num = float(n @ t)
    with np.errstate(divide="ignore", invalid="ignore"):
        s = num / denom
    Xc = rays * s[:, None]
    Xb = (Xc - t) @ Rm                      # 行向量写法：Xb = R^T (Xc - t)，原点在第 1 个内角点
    bu = (Xb[:, 0] + sq_mm) / tex_w_mm      # 贴图原点在板子左上角 → 加回一格
    bv = (Xb[:, 1] + sq_mm) / ((texture.shape[0] / texture.shape[1]) * tex_w_mm)
    mapx = (bu * texture.shape[1]).astype(np.float32).reshape(h, w)
    mapy = (bv * texture.shape[0]).astype(np.float32).reshape(h, w)
    out = cv2.remap(texture, mapx, mapy, cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_CONSTANT, borderValue=255)
    valid = (bu >= 0) & (bu <= 1) & (bv >= 0) & (bv <= 1) & np.isfinite(s) & (s > 0)
    out[~valid.reshape(h, w)] = 110          # 板子以外当中灰色桌面
    out = cv2.GaussianBlur(out, (3, 3), 0)
    noise = np.random.normal(0, 2.0, out.shape)
    return np.clip(out.astype(np.float32) + noise, 0, 255).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--pairs", type=int, default=12)
    ap.add_argument("--cols", type=int, default=9)
    ap.add_argument("--rows", type=int, default=6)
    ap.add_argument("--square", type=float, default=18.0)
    ap.add_argument("--width", type=int, default=1296)
    ap.add_argument("--height", type=int, default=972)
    ap.add_argument("--baseline", type=float, default=150.0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--dist-min", type=float, default=0.0, help="工作距离下限 mm（默认按几何自动定）")
    ap.add_argument("--dist-max", type=float, default=0.0, help="工作距离上限 mm")
    args = ap.parse_args()

    rng = np.random.default_rng(args.seed)
    size = (args.width, args.height)
    scale = args.width / 2592.0                 # 与真实相机同一视场角
    fx = (25.0 / 0.0022) * scale
    cx, cy = args.width / 2.0, args.height / 2.0
    K_L = np.array([[fx, 0, cx], [0, fx, cy], [0, 0, 1]], np.float64)
    D_L = np.array([-0.105, 0.062, 0.00035, -0.00022, -0.016], np.float64)
    # 右相机：与左相机同一型号，内参略有差异（焦距差 0.15%，主轴差 3 px），更贴近真实
    K_R = np.array([[fx * 1.0015, 0, cx + 3.0], [0, fx * 1.0015, cy - 2.0], [0, 0, 1]], np.float64)
    D_R = np.array([-0.103, 0.060, 0.00041, -0.00018, -0.015], np.float64)
    R_true = cv2.Rodrigues(np.array([0.0004, -0.0032, 0.0011], np.float64))[0]   # 约 0.19°
    T_true = np.array([-args.baseline, 0.0, 0.0])                                 # 右相机在左相机右侧 150 mm

    tex, tex_w_mm, tex_h_mm = make_board_texture(args.cols, args.rows, args.square)
    board_w_mm = tex_w_mm

    left_dir = os.path.join(args.out, "raw", "left")
    right_dir = os.path.join(args.out, "raw", "right")
    os.makedirs(left_dir, exist_ok=True)
    os.makedirs(right_dir, exist_ok=True)

    # 板子要装进视场：视场宽度 = 距离 × 宽度/fx
    # 双目重叠视场：单相机视场宽 = Z × W/f；两台相机错开一个基线后，
    # 两边都能完整看到的宽度 = Z×W/f − 基线。要让整块板落在重叠区里，必须
    #     Z ≥ (板宽×1.25 + 基线) × f / W
    # 这条约束对真实相机更狠（fx 大一倍，比例相同，结论一样）：150 mm 基线 + 25 mm 镜头下，
    # 想两台同时看全 A4 板，工作距离至少要 1.6 m，稳妥 1.8–2.0 m。
    per_mm = args.width / fx                      # 每 1 mm 距离对应的视场毫米数
    dist_mm = (board_w_mm * 1.25 + args.baseline) / per_mm
    fov_w = dist_mm * per_mm
    overlap_w = fov_w - args.baseline
    print("[几何] fx=%.1f px  工作距离 %.0f mm  单相机视场宽 %.0f mm  重叠区宽 %.0f mm  板宽 %.0f mm"
          % (fx, dist_mm, fov_w, overlap_w, board_w_mm))

    manifest = []
    poses = []
    for i in range(args.pairs):
        # 姿态：棋盘格倾角 ±18°、绕板法向 ±12°，平移在视场内 ±12%
        # 倾角要给足：只有小角度的照片会让 fx 与 cx 高度相关（互相顶替），
        # 结果就是"误差很小、参数却偏 1%"——这是标定最会骗人的地方。
        rx = np.radians(rng.uniform(-30, 30))
        ry = np.radians(rng.uniform(-30, 30))
        rz = np.radians(rng.uniform(-15, 15))
        rvec = np.array([rx, ry, rz], np.float64)
        tx = rng.uniform(-0.04, 0.04) * overlap_w     # 平移只敢在"重叠区"里晃
        ty = rng.uniform(-0.04, 0.04) * overlap_w * args.height / args.width
        lo = args.dist_min or dist_mm * 0.98
        hi = args.dist_max or dist_mm * 1.12
        tz = rng.uniform(lo, hi)
        tvec = np.array([tx, ty, tz], np.float64)
        poses.append({"index": i + 1, "rvec": rvec.tolist(), "tvec": tvec.tolist()})

        for cam, (K, D, R, T) in (("L", (K_L, D_L, None, None)),
                                  ("R", (K_R, D_R, R_true, T_true))):
            rv, tv = rvec, tvec
            if R is not None:
                Rm, _ = cv2.Rodrigues(rvec)
                rv, _ = cv2.Rodrigues(R @ Rm)
                tv = R @ tvec + T
            img = render(tex, tex_w_mm, args.square, K, D, rv, tv, size)
            name = "P%04d_%s.png" % (i + 1, cam)
            folder = left_dir if cam == "L" else right_dir
            cv2.imencode(".png", img)[1].tofile(os.path.join(folder, name))
            manifest.append({"session_id": os.path.basename(args.out), "index": i + 1,
                             "side": cam, "file": "raw/%s/%s" % ("left" if cam == "L" else "right", name),
                             "note": "synthetic"})

    # 故意造一对废片：第 3 对被遮住一半（用来验证"筛废片"这条路真的能筛出来）
    bad = 3
    if bad <= args.pairs:
        for cam in ("L", "R"):
            p = os.path.join(left_dir if cam == "L" else right_dir, "P%04d_%s.png" % (bad, cam))
            img = imread_gray(p).copy()
            h = img.shape[0]
            img[int(h * 0.35):int(h * 0.65), :] = 255   # 横贯画面的白带：9×6 一定凑不齐
            cv2.imencode(".png", img)[1].tofile(p)
        print("[造废片] P%04d 左右各盖一条白带（第 %d 对，用来验证筛废片这条路）" % (bad, bad))

    with open(os.path.join(args.out, "manifest.jsonl"), "w", encoding="utf-8") as f:
        for m in manifest:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    truth = {"K_L": K_L.tolist(), "D_L": D_L.tolist(), "K_R": K_R.tolist(), "D_R": D_R.tolist(),
             "R": R_true.tolist(), "T_mm": T_true.tolist(),
             "baseline_mm": args.baseline, "distance_mm": dist_mm, "fx_true": fx,
             "poses": poses}
    with open(os.path.join(args.out, "_truth.json"), "w", encoding="utf-8") as f:
        json.dump(truth, f, ensure_ascii=False, indent=2)
    print("[完成] %d 对 → %s" % (args.pairs, args.out))
    print("[真值] 见 _truth.json（验收时拿它对照解出来的数）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
