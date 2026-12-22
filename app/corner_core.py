# -*- coding: utf-8 -*-
"""棋盘格角点识别核心计算（只读图片，不写磁盘、不碰数据库）。

实验一的边界（2026-12-22 去重）：只做「检出内角点 + 亚像素坐标 + 每张检出率」；
跨帧跟踪、位移、毫米换算归实验四。检测顺序：经典 findChessboardCorners + cornerSubPix，
失败再试 SB；SB 结果按经典顺序翻转并统一到「0 号靠图像左上」。
"""
from __future__ import annotations

import base64
import csv
import io
import re
import time

import cv2
import numpy as np

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp")
MAX_IMAGES = 120
MAX_IMAGE_BYTES = 40 * 1024 * 1024
MAX_TOTAL_BYTES = 300 * 1024 * 1024
ANNOTATE_MAX_SIDE = 1400
CLAHE_CLIP = 2.0
CLAHE_TILE = (8, 8)
_SUBPIX = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.01)


def _round(value, nd=4):
    return None if value is None else round(float(value), nd)


def natural_key(name: str):
    """IMG_2 排在 IMG_10 前。"""
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", str(name))]


def _apply_clahe(gray):
    return cv2.createCLAHE(clipLimit=CLAHE_CLIP, tileGridSize=CLAHE_TILE).apply(gray)


def _grid_ok(corners, cols: int, rows: int) -> bool:
    pts = np.asarray(corners, dtype=np.float64).reshape(int(rows), int(cols), 2)
    d = []
    if cols > 1:
        d.append(np.linalg.norm(pts[:, 1:, :] - pts[:, :-1, :], axis=2).ravel())
    if rows > 1:
        d.append(np.linalg.norm(pts[1:, :, :] - pts[:-1, :, :], axis=2).ravel())
    vals = np.concatenate(d) if d else np.array([])
    vals = vals[vals > 1e-6]
    if vals.size < 4:
        return False
    med = float(np.median(vals))
    if not np.isfinite(med) or med <= 0:
        return False
    return bool(float(vals.max()) <= 3.0 * med and float(vals.min()) >= 0.2 * med)


def _detect_classic(gray, pattern):
    adaptive = int(getattr(cv2, "CALIB_CB_ADAPTIVE_THRESH", 1))
    normalize = int(getattr(cv2, "CALIB_CB_NORMALIZE_IMAGE", 2))
    quads = int(getattr(cv2, "CALIB_CB_FILTER_QUADS", 4))
    for flags in (adaptive | normalize, adaptive | normalize | quads, adaptive, 0):
        try:
            ok, cand = cv2.findChessboardCorners(gray, pattern, flags=flags)
        except cv2.error:
            continue
        if ok and cand is not None:
            try:
                cand = cv2.cornerSubPix(gray, cand, (5, 5), (-1, -1), _SUBPIX)
            except cv2.error:
                pass
            return np.ascontiguousarray(cand.reshape(-1, 2).astype(np.float32))
    return None


def _detect_sb(gray, pattern, cols: int, rows: int):
    fn = getattr(cv2, "findChessboardCornersSB", None)
    if fn is None:
        return None
    try:
        ok, corners = fn(gray, pattern, flags=0)
    except cv2.error:
        return None
    if not ok or corners is None:
        return None
    pts = corners.reshape(-1, 2).astype(np.float32)[::-1].copy()
    if not _grid_ok(pts, cols, rows):
        return None
    return np.ascontiguousarray(pts)


def _canonicalize(corners, cols: int, rows: int):
    pts = np.asarray(corners, dtype=np.float32).reshape(int(rows), int(cols), 2)
    cands = [pts, pts[::-1, ::-1]]
    if int(cols) == int(rows):
        cands += [np.rot90(pts, 1), np.rot90(pts, 3)]

    def key(a):
        c0 = a[0, 0]
        dx = float(a[0, 1, 0] - c0[0])
        dy = float(a[1, 0, 0] - c0[0])
        vx = float(a[0, 1, 1] - c0[1])
        vy = float(a[1, 0, 1] - c0[1])
        return (round(float(c0[0] + c0[1]), 3), -((dx - dy) + (vy - vx)))

    return np.ascontiguousarray(min(cands, key=key).reshape(-1, 2).astype(np.float32))


def detect_chessboard(gray, cols: int, rows: int, use_clahe=False, detector="auto"):
    g = _apply_clahe(gray) if use_clahe else gray
    pattern = (int(cols), int(rows))
    order = ["classic", "sb"] if detector != "sb" else ["sb"]
    if detector == "classic":
        order = ["classic"]
    for method in order:
        pts = _detect_classic(g, pattern) if method == "classic" else _detect_sb(g, pattern, cols, rows)
        if pts is None:
            continue
        pts = _canonicalize(pts, cols, rows)
        if _grid_ok(pts, cols, rows):
            return {"corners": pts, "method": method}
    return None


def _decode_image(data: bytes):
    if not data:
        return None
    arr = np.frombuffer(data, dtype=np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


def _annotate(image, corners, seq: int):
    h, w = image.shape[:2]
    scale = min(1.0, float(ANNOTATE_MAX_SIDE) / float(max(h, w))) if max(h, w) else 1.0
    canvas = cv2.resize(image, (max(1, int(w * scale)), max(1, int(h * scale)))) if scale < 1 else image.copy()
    pts = np.asarray(corners, dtype=np.float32).reshape(-1, 2) * scale
    for i, p in enumerate(pts):
        c = (int(round(float(p[0]))), int(round(float(p[1]))))
        cv2.circle(canvas, c, 3, (0, 180, 255), -1)
        cv2.putText(canvas, str(i), (c[0] + 4, c[1] - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (40, 80, 255), 1, cv2.LINE_AA)
    cv2.putText(canvas, "image %d" % seq, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (30, 30, 30), 1, cv2.LINE_AA)
    ok, buf = cv2.imencode(".jpg", canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
    if not ok:
        return None
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


def _csv_text(images_out):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["序号", "图片名称", "检测到", "检测器", "角点数", "宽", "高", "角点坐标(px)", "错误"])
    for im in images_out:
        pts = im.get("corners") or []
        w.writerow([
            im.get("seq"), im.get("name"), "是" if im.get("ok") else "否",
            im.get("method") or "", im.get("corner_count") or 0,
            im.get("width") or "", im.get("height") or "",
            "; ".join("%.3f,%.3f" % (p[0], p[1]) for p in pts),
            im.get("error") or "",
        ])
    return buf.getvalue()


def analyze_batch(items, *, cols: int, rows: int, use_clahe=False, detector="auto"):
    """items=[{name, data}]；返回每张图的检出状态与角点像素坐标（不再算位移/比例尺）。"""
    started = time.perf_counter()
    metas = []
    for i, item in enumerate(items):
        meta = {"index": i, "seq": i + 1, "name": item["name"], "ok": False,
                "method": None, "width": 0, "height": 0, "corners": None, "error": ""}
        image = _decode_image(item["data"])
        if image is None:
            meta["error"] = "图片解码失败（不是可读的图片，或文件已损坏）"
        else:
            meta["width"], meta["height"] = int(image.shape[1]), int(image.shape[0])
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            res = detect_chessboard(gray, cols, rows, use_clahe=use_clahe, detector=detector)
            if res:
                meta.update({"ok": True, "method": res["method"], "corners": res["corners"]})
            else:
                meta["error"] = "未检测到 %d×%d 内角点（请确认内角点数量、棋盘格完整入镜、清晰度与光照）" % (cols, rows)
        metas.append(meta)
    count = len(metas)
    detected = [m["index"] for m in metas if m["ok"]]
    if not detected:
        first = "；".join("%s：%s" % (m["name"], m["error"]) for m in metas[:3])
        raise ValueError("所有图片都没有检测到 %d×%d 内角点（%s）" % (cols, rows, first))
    images_out, failed = [], []
    for m in metas:
        pts = None
        if m["ok"]:
            pts = [[_round(p[0], 4), _round(p[1], 4)] for p in m["corners"].tolist()]
        else:
            failed.append({"seq": m["seq"], "name": m["name"], "error": m["error"]})
        images_out.append({"index": m["index"], "seq": m["seq"], "name": m["name"],
                           "ok": m["ok"], "detected": m["ok"], "error": m["error"],
                           "method": m["method"], "width": m["width"], "height": m["height"],
                           "corner_count": (len(pts) if pts is not None else 0), "corners": pts})
    annotated = []
    pick = [detected[0]] + ([detected[-1]] if detected[-1] != detected[0] else [])
    for idx in pick:
        m = metas[idx]
        image = _decode_image(items[idx]["data"])
        if image is None or not m["ok"]:
            continue
        try:
            url = _annotate(image, m["corners"], m["seq"])
        except Exception:
            url = None
        if url:
            annotated.append({"index": idx, "seq": m["seq"], "name": m["name"], "data_url": url})
    notes = []
    if failed:
        notes.append("%d/%d 张未检出角点；表中保留序号与原因。" % (len(failed), count))
    methods = sorted({str(m["method"]) for m in metas if m["ok"]})
    if len(methods) > 1:
        notes.append("本批同时用到经典与 SB 检测器；SB 结果已翻转为经典顺序。")
    rate = round(len(detected) / float(count), 4) if count else 0.0
    return {
        "ok": True, "schema": "dic-corner/2",
        "engine": {"opencv": cv2.__version__, "numpy": np.__version__},
        "params": {"cols": cols, "rows": rows, "use_clahe": bool(use_clahe), "detector": detector},
        "image_count": count, "detected_count": len(detected), "failed_count": len(failed),
        "detection_rate": rate,
        "images": images_out, "failed": failed, "annotated": annotated,
        "csv": _csv_text(images_out),
        "csv_filename": "角点检测_%s.csv" % time.strftime("%Y%m%d-%H%M%S"),
        "notes": notes,
        "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
    }
