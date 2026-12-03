# -*- coding: utf-8 -*-
"""分离两件事：是"角点检测有偏"还是"标定本身病态"？

做法：用生成时的**真值**（K、D、每对位姿）把内角点投回图上，跟检测出来的角点比。
· 若真值模型下的误差 ≈ 0.0X px  → 检测器无偏，之前看到的 cx/fx 偏差属于"参数之间互相顶替"的病态，
  只能靠加姿态/加距离/加图数解决，不是程序 bug。
· 若真值模型下误差就有 0.5 px 以上 → 渲染或检测有系统偏差，得先查那一头。

用法：py -3.11 check_synthetic.py --session "…\_synthetic\sess07"
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from calib_cli import board_object_points, detect_corners, imread_gray  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--cols", type=int, default=9)
    ap.add_argument("--rows", type=int, default=6)
    ap.add_argument("--square", type=float, default=18.0)
    args = ap.parse_args()

    with open(os.path.join(args.session, "_truth.json"), encoding="utf-8") as f:
        truth = json.load(f)
    KL = np.array(truth["K_L"]); DL = np.array(truth["D_L"])
    KR = np.array(truth["K_R"]); DR = np.array(truth["D_R"])
    R = np.array(truth["R"]); T = np.array(truth["T_mm"]).reshape(3)
    objp = board_object_points(args.cols, args.rows, args.square)
    pattern = (args.cols, args.rows)

    print("[真值] fx_L=%.2f  fx_R=%.2f  基线=%.2f mm"
          % (KL[0, 0], KR[0, 0], float(np.linalg.norm(T))))
    worst = 0.0
    n = 0
    for p in truth["poses"]:
        rvec = np.array(p["rvec"]); tvec = np.array(p["tvec"]).reshape(3)
        name = "P%04d" % p["index"]
        Rm, _ = cv2.Rodrigues(rvec)
        rvecR, _ = cv2.Rodrigues(R @ Rm)
        tvecR = R @ tvec + T
        for cam, (K, D, rv, tv) in (("L", (KL, DL, rvec, tvec)),
                                   ("R", (KR, DR, rvecR, tvecR))):
            path = os.path.join(args.session, "raw", "left" if cam == "L" else "right",
                                "%s_%s.png" % (name, cam))
            img = imread_gray(path)
            if img is None:
                continue
            corners, how = detect_corners(img, pattern)
            if corners is None:
                continue
            proj, _ = cv2.projectPoints(objp, rv, tv.reshape(3, 1), K, D)
            d = np.linalg.norm(proj.reshape(-1, 2) - corners, axis=1)
            worst = max(worst, float(d.mean())); n += 1
            print("   %s %s  真值反投影 %.4f px  最大 %.4f px  检测器 %s"
                  % (name, cam, d.mean(), d.max(), how))
    print("\n[结论] %d 张里最差 %.4f px。"
          "若这个数很小（< 0.1 px），说明检测无偏、之前的参数偏差属于病态而非 bug。" % (n, worst))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
