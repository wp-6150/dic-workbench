
# -*- coding: utf-8 -*-
"""临时诊断：为什么同一批照片里，有的重投影误差 0.3px、有的几 px。

只读，不改任何数据。用会话里已经存好的角点 + 原图统计量做关联分析。
"""
import os, json, sys
import numpy as np
import cv2

ROOT = r"D:\daxue\毕设\DIC课设工作台\数据\runs"
sys.path.insert(0, r"D:\daxue\毕设\DIC课设工作台\标定")
import calib_cli as C

def stats_of(gray, pts, size):
    W, H = size
    lap = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    edge = float(np.percentile(mag, 99.5)) or 1.0
    cov = []
    for (x, y) in pts:
        xi, yi = int(round(x)), int(round(y))
        cov.append(mag[max(0, yi-2):yi+3, max(0, xi-2):xi+3].mean() / edge)
    cov = np.array(cov)
    w = pts[:, 0].max() - pts[:, 0].min()
    h = pts[:, 1].max() - pts[:, 1].min()
    area = float(w * h / (W * H))
    border = float(min(pts[:, 0].min(), pts[:, 1].min(), W-1-pts[:, 0].max(), H-1-pts[:, 1].max()))
    # 角点网格间距的抖动：好的检测应该等距
    d = np.linalg.norm(np.diff(pts[:pts.shape[0]], axis=0), axis=1)
    return dict(lap=lap, cov=float(cov.mean()), covmin=float(cov.min()), area=area,
                border=border, n=pts.shape[0])

def tilt_of(pose):
    rv = np.array(pose["rvec"], float).reshape(3, 1)
    R, _ = cv2.Rodrigues(rv)
    n = R @ np.array([[0.0], [0.0], [1.0]])
    return float(np.degrees(np.arccos(min(1.0, abs(float(n[2, 0]))))))

print("%-24s %-10s %6s %6s %7s %7s" % ("session", "board", "n", "rms", "med", "max"))
allrows = []
for sess in sorted(os.listdir(ROOT)):
    cal = os.path.join(ROOT, sess, "calib", "calibration.json")
    if not os.path.isfile(cal):
        continue
    try:
        j = json.load(open(cal, encoding="utf-8"))
    except Exception as e:
        print(sess, "BAD", e); continue
    b = j.get("board") or {}
    size = tuple(j.get("image_size") or (0, 0))
    errs = []
    for f in j.get("frames") or []:
        p = os.path.join(ROOT, sess, *f["file"].split("/"))
        g = C.imread_gray(p)
        if g is None:
            continue
        pts = np.array(f["corners"], np.float32)
        s = stats_of(g, pts, size)
        s.update(sess=sess, side=f["side"], key=f.get("pair_key"), err=float(f["reproj_err_px"]),
                 tilt=tilt_of(f["pose"]))
        errs.append(s)
        allrows.append(s)
    if not errs:
        continue
    e = np.array([r["err"] for r in errs])
    mono = j.get("mono") or {}
    rms = ", ".join("%s %.2f" % (k, (v or {}).get("rms_px", 0)) for k, v in mono.items())
    print("%-24s %-10s %6d %6s %7.3f %7.3f  fx=%s" % (
        sess, "%dx%d/%gmm" % (b.get("cols", 0), b.get("rows", 0), b.get("square_mm", 0)),
        len(errs), rms, float(np.median(e)), float(e.max()),
        ", ".join("%.0f" % (v or {}).get("fx", 0) for v in mono.values())))

if not allrows:
    print("没有可分析的数据"); sys.exit(0)

err = np.array([r["err"] for r in allrows])
print("\n=== 全部 %d 张，误差 中位 %.3f 均值 %.3f 最大 %.3f ===" % (len(err), np.median(err), err.mean(), err.max()))
q = [np.percentile(err, p) for p in (50, 90)]
good = [r for r in allrows if r["err"] <= q[0]]
bad = [r for r in allrows if r["err"] >= q[1]]
print("\n指标                误差小的那半   误差最大的 10%%   （比值）")
for k in ("lap", "cov", "covmin", "area", "border", "tilt"):
    a = np.array([r[k] for r in good]); b = np.array([r[k] for r in bad])
    print("%-16s %12.3f %14.3f   x%.2f" % (k, a.mean(), b.mean(), (b.mean() / a.mean()) if a.mean() else float("nan")))

print("\n=== 误差最大的 12 张 ===")
print("%-24s %-9s %-5s %7s %9s %6s %6s %6s %6s" % ("session", "key", "side", "err", "lap", "cov", "covmin", "area", "tilt"))
for r in sorted(allrows, key=lambda x: -x["err"])[:12]:
    print("%-24s %-9s %-5s %7.3f %9.1f %6.2f %6.2f %6.3f %6.1f" % (
        r["sess"][:24], str(r["key"])[:9], r["side"], r["err"], r["lap"], r["cov"], r["covmin"], r["area"], r["tilt"]))
