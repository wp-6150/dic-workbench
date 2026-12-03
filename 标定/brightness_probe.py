# -*- coding: utf-8 -*-
"""亮度对棋盘格角点识别的影响：把同一张图做几种"变坏"，看哪种预处理能救回来、
以及救回来时角点位置偏了多少（偏了就等于给标定注入系统误差）。

为什么要测"角点位移"而不只看"能不能检出"：
  检测不出来的照片一眼就知道要补拍；**检测得出来但角点偏了 0.3 px** 的照片最危险——
  重投影误差照样很小，fx 却已经偏了几个千分之一。

用法：
    py -3.11 brightness_probe.py --session <会话目录> [--limit 6]
输出：屏幕表格 + 同目录 brightness_probe.csv
"""
from __future__ import annotations
import argparse, csv, os, sys
import numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from calib_cli import detect_corners, imread_gray, list_images


def clamp8(a):
    return np.clip(a, 0, 255).astype(np.uint8)


def v_gamma(img, g):
    return clamp8(((img.astype(np.float32) / 255.0) ** g) * 255.0)


def v_contrast(img, k):
    return clamp8((img.astype(np.float32) - 128) * k + 128)


def v_gradient(img, lo=0.35):
    h, w = img.shape
    ramp = np.linspace(lo, 1.0, w, dtype=np.float32)[None, :]
    return clamp8(img.astype(np.float32) * ramp)


def v_blur(img, s=2.0):
    return cv2.GaussianBlur(img, (0, 0), s)


def p_normalize(img):
    lo, hi = np.percentile(img, [2, 98])
    if hi - lo < 1:
        return img
    return clamp8((img.astype(np.float32) - lo) * (255.0 / (hi - lo)))


def p_clahe(img):
    return cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(img)


def p_adaptive(img):
    # 自适应阈值只在"对比度足够"时有意义，作为对照，不作为默认
    return cv2.adaptiveThreshold(img, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY, 31, 5)


DEGRADE = {
    "原始（对照）": lambda im: im,
    "压暗 gamma0.45": lambda im: v_gamma(im, 0.45),
    "过曝 gamma2.2": lambda im: v_gamma(im, 2.2),
    "低对比 k0.25": lambda im: v_contrast(im, 0.25),
    "光照不均 0.35→1": lambda im: v_gradient(im),
    "轻微虚焦 sigma2": lambda im: v_blur(im),
}
PREP = {
    "不处理": lambda im: im,
    "分位数拉伸": p_normalize,
    "CLAHE": p_clahe,
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--cols", type=int, default=9)
    ap.add_argument("--rows", type=int, default=6)
    ap.add_argument("--limit", type=int, default=6)
    args = ap.parse_args()

    left = os.path.join(args.session, "raw", "left")
    files = list_images(left)[: args.limit]
    if not files:
        print("[失败] 没找到照片：", left); return 1
    pat = (args.cols, args.rows)

    rows = []
    for f in files:
        base_img = imread_gray(f)
        ref, _ = detect_corners(base_img, pat)
        if ref is None:
            print("[跳过] 原图就检不出：", os.path.basename(f)); continue
        for dname, dfn in DEGRADE.items():
            dimg = dfn(base_img)
            for pname, pfn in PREP.items():
                img = pfn(dimg)
                got, _ = detect_corners(img, pat)
                if got is None:
                    rows.append(dict(file=os.path.basename(f), degrade=dname, prep=pname,
                                     ok=0, drift_mean=None, drift_max=None))
                    continue
                d = np.linalg.norm(got - ref, axis=1)
                rows.append(dict(file=os.path.basename(f), degrade=dname, prep=pname,
                                 ok=1, drift_mean=float(d.mean()), drift_max=float(d.max())))
        print("  测完", os.path.basename(f))

    print("\n%-16s %-12s %6s %8s %8s" % ("怎么变坏的", "怎么处理", "检出", "平均位移", "最大位移"))
    print("-" * 60)
    keys = []
    for r in rows:
        k = (r["degrade"], r["prep"])
        if k not in keys:
            keys.append(k)
    summary = []
    for k in keys:
        part = [r for r in rows if (r["degrade"], r["prep"]) == k]
        ok = sum(r["ok"] for r in part)
        dr = [r["drift_mean"] for r in part if r["ok"]]
        dmax = [r["drift_max"] for r in part if r["ok"]]
        line = "%-16s %-12s %3d/%-3d %8s %8s" % (
            k[0], k[1], ok, len(part),
            ("%.3f" % np.mean(dr)) if dr else "—",
            ("%.3f" % np.mean(dmax)) if dmax else "—")
        print(line)
        summary.append(dict(degrade=k[0], prep=k[1], ok=ok, total=len(part),
                           drift_mean=(float(np.mean(dr)) if dr else None),
                           drift_max=(float(np.mean(dmax)) if dmax else None)))

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "brightness_probe.csv")
    with open(out, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["degrade", "prep", "ok", "total", "drift_mean", "drift_max"])
        w.writeheader(); w.writerows(summary)
    print("\n[落盘]", out)
    print("[判据] 平均位移 > 0.1 px 就不能全量套用；> 0.3 px 基本等于不能用。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
