# -*- coding: utf-8 -*-
"""把某一张照片的角点画回原图，用来目视核对"角点找准了没有"。

为什么必须有这一步：角点偏一格或镜像，重投影误差照样很小、fx 也照样像样，
只有画回原图用眼睛看才判得出来。

用法：
    py -3.11 overlay_corners.py --calibration <calibration.json> --frame P0001_L --out out.png
    py -3.11 overlay_corners.py --calibration <...> --frame P0001_L --crop --out out.png  (裁到板子范围)
"""
from __future__ import annotations
import argparse, json, os, sys
import numpy as np, cv2


def imread_color(path):
    buf = np.fromfile(path, np.uint8)          # 中文路径必须走 fromfile/imdecode
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calibration", required=True)
    ap.add_argument("--frame", required=True, help="frame_key，例如 P0001_L")
    ap.add_argument("--image", help="不填就按 calibration 里的 source.session + frames[].file 拼")
    ap.add_argument("--out", required=True)
    ap.add_argument("--crop", action="store_true", help="裁到板子范围再放大，便于看细节")
    ap.add_argument("--thickness", type=int, default=2)
    args = ap.parse_args()

    cal = json.load(open(args.calibration, encoding="utf-8"))
    fr = next((f for f in cal.get("frames", []) if f["frame_key"] == args.frame), None)
    if fr is None:
        sys.exit("[失败] 这份结果里没有 frame %s（可用：%s）"
                 % (args.frame, [f["frame_key"] for f in cal.get("frames", [])][:8]))
    img_path = args.image
    if not img_path:
        sess = cal["source"]["session"]
        parts = (fr.get("file") or "").split("/")
        img_path = os.path.join(sess, *parts) if sess and parts[0] else os.path.join(sess, "raw", *parts)
    img = imread_color(img_path)
    if img is None:
        sys.exit("[失败] 读不到照片：%s" % img_path)

    pts = np.array(fr["corners"], np.float64)
    cols, rows = cal["board"]["cols"], cal["board"]["rows"]
    vis = img.copy()
    # 网格线：按行列连起来，一眼看出顺序对不对（错一格会立刻显形）
    for r in range(rows):
        row = pts[r * cols:(r + 1) * cols]
        cv2.polylines(vis, [row.astype(np.int32).reshape(-1, 1, 2)], False, (0, 200, 255), args.thickness)
    for c in range(cols):
        col = pts[c::cols]
        cv2.polylines(vis, [col.astype(np.int32).reshape(-1, 1, 2)], False, (0, 200, 255), args.thickness)
    for i, (x, y) in enumerate(pts):
        cv2.circle(vis, (int(round(x)), int(round(y))), 5, (0, 0, 255), -1)
        cv2.circle(vis, (int(round(x)), int(round(y))), 7, (255, 255, 255), 1)
        if i % 5 == 0:
            cv2.putText(vis, str(i), (int(x) + 7, int(y) - 7), cv2.FONT_HERSHEY_SIMPLEX,
                        0.5, (0, 255, 0), 1, cv2.LINE_AA)
    bar = "frame=%s  side=%s  cam=%s  detector=%s  err=%.3f px  board=%dx%d @ %.2f mm" % (
        fr["frame_key"], fr["side"], fr.get("camera_index"), fr.get("detector"),
        fr["reproj_err_px"], cols, rows, cal["board"]["square_mm"])
    cv2.rectangle(vis, (0, 0), (vis.shape[1], 46), (0, 0, 0), -1)
    cv2.putText(vis, bar, (12, 31), cv2.FONT_HERSHEY_SIMPLEX, 0.85, (255, 255, 255), 2, cv2.LINE_AA)

    if args.crop:
        pad = 60
        x0, y0 = pts.min(axis=0) - pad
        x1, y1 = pts.max(axis=0) + pad
        x0, y0 = max(0, int(x0)), max(0, int(y0))
        x1, y1 = min(vis.shape[1], int(x1)), min(vis.shape[0], int(y1))
        vis = vis[y0:y1, x0:x1]
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)
    ok, buf = cv2.imencode(".png", vis)
    buf.tofile(args.out)
    print("[落盘] %s  (%dx%d)  %s" % (args.out, vis.shape[1], vis.shape[0], bar))
    return 0


if __name__ == "__main__":
    sys.exit(main())
