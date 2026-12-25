# -*- coding: utf-8 -*-
"""实验五 · 测头识别（纯计算：只吃灰度图与角点坐标，不碰文件与网络）。

主方法 detect_probe(gray, corners, cols, rows, square_mm)：
  以棋盘格最下面一行角点为锚，在它下方划搜索区；用嵌在 app/assets/probe_template.png 的
  百分表探杆（探头）灰度模板做归一化互相关（NCC，对整体偏暗/偏亮不敏感），匹配到的模板中心
  横坐标就是测头中线（过测头中心的垂线）。模板按「每毫米多少像素」（棋盘格像素格距 ÷ 格边长）缩放，
  所以两种标靶（5*5 5mm / 12*9 3mm）和不同拍摄距离都能对上。

没有角点时退回旧的高亮金属块检测（_detect_probe_bright），只为旧脚本兼容；实验五主流程不再用亮块。
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

ASSET_DIR = Path(__file__).resolve().parent / "assets"
TEMPLATE_PATH = ASSET_DIR / "probe_template.png"
# 模板取自 20261224T144120_R0L2 的左相机照片：3 mm 格在画面上是 37.0 px → 12.3336 px/mm
TEMPLATE_PX_PER_MM = 12.3336
MIN_SCORE = 0.22          # NCC 最低相似度：实拍真测头 0.27~1.00，非测头区域最高 0.18
ROI_X_MARGIN = 2.0        # 搜索区左右各外扩多少个格距
ROI_TOP = 0.4             # 搜索区上沿 = 最下面一行角点下方 0.4 个格距（避开角点本身）
ROI_BOTTOM = 12.0         # 搜索区下沿最多往下 12 个格距（3mm 靶约 440 px，够装下整根探杆）

_TPL = None

# 旧「高亮反光块」方法的常量（仅无角点时的兼容回退用）
BRIGHT_FLOOR = 140
BRIGHT_CEIL = 200
COMP_MIN_AREA = 30
COMP_MAX_W = 70
COMP_MIN_H = 12
COMP_ASPECT = 1.6
CLUSTER_DX = 28.0
MIN_SPAN = 120
MIN_PARTS = 2


def _template():
    global _TPL
    if _TPL is None:
        buf = np.fromfile(str(TEMPLATE_PATH), dtype=np.uint8) if TEMPLATE_PATH.is_file() else None
        img = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE) if buf is not None and buf.size else None
        if img is None:
            return None
        _TPL = img
    return _TPL


def grid_spacing_px(corners, cols, rows):
    """所有相邻角点像素距离的中位数 = 一格在画面上的边长（px）。"""
    C = np.asarray(corners, dtype=np.float64).reshape(int(rows), int(cols), 2)
    parts = []
    if int(cols) > 1:
        parts.append(np.linalg.norm(C[:, 1:, :] - C[:, :-1, :], axis=2).ravel())
    if int(rows) > 1:
        parts.append(np.linalg.norm(C[1:, :, :] - C[:-1, :, :], axis=2).ravel())
    if not parts:
        return 0.0
    return float(np.median(np.concatenate(parts)))


def detect_probe(gray, corners=None, cols=None, rows=None, square_mm=None):
    """找测头并给出中线。
    成功：{ok, bbox, center, tip, centerline_x, score, scale, method, template_px_per_mm}；
    失败：{ok: False, reason, ...}。给了角点走模板匹配（主方法）；没给角点退回旧高亮块方法。"""
    if gray is None or getattr(gray, "size", 0) == 0:
        return {"ok": False, "reason": "图像是空的"}
    g = gray if gray.ndim == 2 else cv2.cvtColor(gray, cv2.COLOR_BGR2GRAY)
    if not g.flags["C_CONTIGUOUS"]:
        g = np.ascontiguousarray(g)
    if corners is None or cols is None or rows is None or square_mm is None:
        return _detect_probe_bright(g)
    C = np.asarray(corners, dtype=np.float64).reshape(-1, 2)
    cols, rows = int(cols), int(rows)
    if C.shape[0] != cols * rows:
        return {"ok": False, "reason": "角点数（%d）和格子规格 %d×%d 对不上，定不了测头搜索范围" % (C.shape[0], cols, rows)}
    sq = float(square_mm)
    if not np.isfinite(sq) or sq <= 0:
        return {"ok": False, "reason": "每格边长不是正数，定不了测头模板的缩放比例"}
    tpl0 = _template()
    if tpl0 is None:
        return {"ok": False, "reason": "测头模板图 app/assets/probe_template.png 读不到"}
    sq_px = grid_spacing_px(C, cols, rows)
    if sq_px <= 1.0:
        return {"ok": False, "reason": "检出的角点像素间距太小（%.2f px），定不了测头比例" % sq_px}
    scale = (sq_px / sq) / TEMPLATE_PX_PER_MM
    if not np.isfinite(scale) or scale < 0.35 or scale > 3.0:
        return {"ok": False, "reason": "标靶比例对不上测头模板（缩放 %.2f 倍，正常 0.7~1.3）" % scale}
    th = max(8, int(round(tpl0.shape[0] * scale)))
    tw = max(8, int(round(tpl0.shape[1] * scale)))
    tpl = cv2.resize(tpl0, (tw, th), interpolation=cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR)
    G = np.asarray(C).reshape(rows, cols, 2)
    vrow = G[:, :, 1].mean(axis=1)
    bottom_v = float(vrow.max())          # 画面里最下面的一行（v 向下为正）
    xs, ys = C[:, 0], C[:, 1]
    H, W = g.shape[:2]
    x0 = int(max(0, np.floor(xs.min() - ROI_X_MARGIN * sq_px)))
    x1 = int(min(W, np.ceil(xs.max() + ROI_X_MARGIN * sq_px)))
    y0 = int(max(0, np.floor(bottom_v + ROI_TOP * sq_px)))
    y1 = int(min(H, np.ceil(bottom_v + max(ROI_BOTTOM * sq_px, 440.0 * scale))))
    if x1 - x0 < tw or y1 - y0 < th:
        return {"ok": False, "reason": "棋盘格下方画面不够大，装不下测头模板（搜索区 %d×%d px，模板 %d×%d px）" % (max(0, x1 - x0), max(0, y1 - y0), tw, th)}
    roi = np.ascontiguousarray(g[y0:y1, x0:x1])
    res = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
    _, score, _, loc = cv2.minMaxLoc(res)
    score = float(score)
    if not np.isfinite(score) or score < MIN_SCORE:
        return {"ok": False, "score": round(valid_score(score), 4), "thr": MIN_SCORE,
                "reason": "棋盘格下方没找到测头（模板相似度 %.2f 低于 %.2f；测头可能不在画面里、被挡住，或标靶格长填错了）" % (valid_score(score), MIN_SCORE)}
    bx0 = x0 + int(loc[0]); by0 = y0 + int(loc[1])
    bx1, by1 = bx0 + tw, by0 + th
    cx = bx0 + tw / 2.0
    cy = by0 + th / 2.0
    return {"ok": True, "bbox": [int(bx0), int(by0), int(bx1), int(by1)],
            "center": [round(float(cx), 1), round(float(cy), 1)],
            "tip": [round(float(cx), 1), int(by0)],
            "centerline_x": round(float(cx), 1),
            "score": round(score, 4), "scale": round(float(scale), 4), "thr": MIN_SCORE,
            "method": "探杆灰度模板归一化互相关（抗亮度变化），模板中心横坐标即测头中线",
            "template_px_per_mm": TEMPLATE_PX_PER_MM}


SIL_THR = 22.0          # 剪影：与墙的灰度差超过它才算「探头」（探头比墙暗很多或亮很多）
SIL_MIN_ROWS = 25       # 剪影至少要有这么多行有效
SIL_MAX_SHIFT = 12.0    # 剪影中线与模板中心差超过它就不认（多半被夹头/暗背景骗了）


def detect_probe_frame(gray, corners, cols, rows, square_mm, hint=None):
    """在单张照片上认测头中线（逐级跟踪；hint = 上一级的结果，第 1 级是 0 点的 detect_probe 结果）。

    为什么不再整场共用 0 点那一条：实测测头会随加载一起移动（144120 最大级横移约 7 px、下移约 15 px），
    0 点那条线到后面就偏出探头了。
    步骤：① 在 hint 附近的小窗口里用同一个探杆模板做归一化互相关（NCC，抗亮度变化）粗定位，
    窗口留得比位移大，跟得上测头的下移/横移；② 用剪影修中线：探头左右两边是墙（灰度均匀），
    逐行从窗口两侧找「不是墙」的左右边界，只收边界都落在窗口内、宽度合理的行，
    取这些行左右边界中点的中位数 = 测头中线（T 形横档那一带最宽、最稳）；
    ③ 剪影不过关（行太少或与 NCC 中心差太远：背景太暗、被夹头挡住）就退回 NCC 的模板中心。
    返回与 detect_probe 同形：{ok, bbox, center, tip, centerline_x, score, scale, source, rows, method}。"""
    if gray is None or getattr(gray, "size", 0) == 0:
        return {"ok": False, "reason": "图像是空的"}
    g = gray if gray.ndim == 2 else cv2.cvtColor(gray, cv2.COLOR_BGR2GRAY)
    if not g.flags["C_CONTIGUOUS"]:
        g = np.ascontiguousarray(g)
    if not isinstance(hint, dict) or not hint.get("ok"):
        return detect_probe(g, corners, cols, rows, square_mm)
    C = np.asarray(corners, dtype=np.float64).reshape(-1, 2)
    cols, rows = int(cols), int(rows)
    if C.shape[0] != cols * rows:
        return {"ok": False, "reason": "角点数（%d）和格子规格 %d×%d 对不上，定不了测头搜索范围" % (C.shape[0], cols, rows)}
    tpl0 = _template()
    if tpl0 is None:
        return {"ok": False, "reason": "测头模板图 app/assets/probe_template.png 读不到"}
    sq = float(square_mm) if square_mm else 0.0
    sq_px = grid_spacing_px(C, cols, rows)
    scale = hint.get("scale")
    if not scale:
        scale = (sq_px / sq) / TEMPLATE_PX_PER_MM if (sq > 0 and sq_px > 1.0) else 1.0
    scale = float(scale)
    if not np.isfinite(scale) or scale < 0.35 or scale > 3.0:
        return {"ok": False, "reason": "标靶比例对不上测头模板（缩放 %.2f 倍）" % scale}
    th = max(8, int(round(tpl0.shape[0] * scale)))
    tw = max(8, int(round(tpl0.shape[1] * scale)))
    tpl = cv2.resize(tpl0, (tw, th), interpolation=cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR)
    hx, hy = [float(v) for v in (hint.get("center") or [0, 0])[:2]]
    H, W = g.shape[:2]
    x0 = int(max(0, round(hx - tw / 2.0 - 0.75 * tw)))
    x1 = int(min(W, round(hx + tw / 2.0 + 0.75 * tw)))
    y0 = int(max(0, round(hy - th / 2.0 - 0.6 * th)))
    y1 = int(min(H, round(hy + th / 2.0 + 0.6 * th)))
    if x1 - x0 <= tw or y1 - y0 <= th:
        return {"ok": False, "reason": "测头搜索窗太小，装不下模板"}
    roi = np.ascontiguousarray(g[y0:y1, x0:x1])
    res = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
    _, score, _, loc = cv2.minMaxLoc(res)
    score = float(score)
    bx0 = x0 + int(loc[0]); by0 = y0 + int(loc[1])
    bx1, by1 = bx0 + tw, by0 + th
    cx = bx0 + tw / 2.0
    cy = by0 + th / 2.0
    src, n_rows = "ncc", 0
    # ② 剪影修中线：探头左右两边是墙壁
    xa = int(max(0, bx0 - 4)); xb = int(min(W, bx1 + 4))
    ya = int(max(0, by0)); yb = int(min(H, by1))
    if xb - xa >= 24 and yb - ya >= 24:
        win = g[ya:yb, xa:xb].astype(np.float32)
        ww = win.shape[1]
        mids = []
        for i in range(win.shape[0]):
            row = win[i]
            bgL = float(np.median(row[:10])); bgR = float(np.median(row[-10:]))
            if abs(bgL - bgR) > 20.0:
                continue
            bg = 0.5 * (bgL + bgR)
            idx = np.nonzero(np.abs(row - bg) > SIL_THR)[0]
            if idx.size == 0:
                continue
            L = int(idx.min()); R = int(idx.max())
            if L <= 1 or R >= ww - 2:
                continue
            wd = R - L + 1
            if wd < 0.25 * ww or wd > 0.9 * ww:
                continue
            mids.append((0.5 * (L + R) + xa, wd))
        n_rows = len(mids)
        if n_rows >= SIL_MIN_ROWS:
            m = np.asarray(mids, dtype=np.float64)
            wmed = float(np.median(m[:, 1]))
            sel = (m[:, 1] >= 0.6 * wmed) & (m[:, 1] <= 1.5 * wmed)
            if int(sel.sum()) >= SIL_MIN_ROWS:
                scx = float(np.median(m[sel, 0]))
                if abs(scx - cx) <= SIL_MAX_SHIFT:
                    cx = scx
                    src = "silhouette"
    return {"ok": True, "bbox": [int(bx0), int(by0), int(bx1), int(by1)],
            "center": [round(float(cx), 1), round(float(cy), 1)],
            "tip": [round(float(cx), 1), int(by0)],
            "centerline_x": round(float(cx), 1),
            "score": round(score, 4), "scale": round(float(scale), 4), "thr": MIN_SCORE,
            "source": src, "rows": int(n_rows),
            "method": ("逐级跟踪：模板小窗粗定位 + 墙背景剪影修中线（T 形横档）" if src == "silhouette"
                       else "逐级跟踪：模板小窗定位（剪影没通过，用模板中心）"),
            "template_px_per_mm": TEMPLATE_PX_PER_MM}


def valid_score(v):
    return float(v) if np.isfinite(v) else 0.0


def _detect_probe_bright(g):
    """旧方法：高亮金属反光块按横坐标聚成竖直探杆（强光照片可用；很暗时找不到）。仅无角点兼容用。"""
    thr = int(max(BRIGHT_FLOOR, min(BRIGHT_CEIL, float(np.percentile(g, 99.7)))))
    mask = (g >= thr).astype(np.uint8)
    num, lab, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    comps = []
    for i in range(1, num):
        x, y, w, h, area = [int(v) for v in stats[i]]
        if area < COMP_MIN_AREA or w > COMP_MAX_W or h < COMP_MIN_H or h < COMP_ASPECT * w:
            continue
        comps.append({"i": i, "cx": float(cents[i][0]), "cy": float(cents[i][1]), "y": y, "h": h, "area": area})
    if not comps:
        return {"ok": False, "thr": thr, "reason": "没找到竖直的亮金属块（测头不在画面里、被挡住或光线太暗）"}
    clusters = []
    for c in sorted(comps, key=lambda q: q["cx"]):
        for cl in clusters:
            if abs(c["cx"] - cl["mx"]) <= CLUSTER_DX:
                cl["items"].append(c)
                cl["mx"] = float(np.mean([q["cx"] for q in cl["items"]]))
                break
        else:
            clusters.append({"items": [c], "mx": c["cx"]})
    best = None
    for cl in clusters:
        items = cl["items"]
        if len(items) < MIN_PARTS:
            continue
        y0 = min(q["y"] for q in items)
        y1 = max(q["y"] + q["h"] for q in items)
        span = y1 - y0
        if span < MIN_SPAN:
            continue
        area = sum(q["area"] for q in items)
        score = area + span * 3
        if best is None or score > best["score"]:
            best = {"score": score, "items": items, "span": span}
    if best is None:
        return {"ok": False, "thr": thr, "reason": "亮块没有连成一根竖直的探杆（可能是别的反光，或测头没拍全）"}
    sel = np.isin(lab, [q["i"] for q in best["items"]])
    ys, xs = np.nonzero(sel)
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0 = int(ys.min())
    top_xs = xs[ys == ys.min()]
    cx = float(xs.mean())
    return {"ok": True, "thr": thr,
            "bbox": [x0, y0, x1, int(ys.max()) + 1],
            "center": [round(cx, 1), round(float(ys.mean()), 1)],
            "tip": [round(float(top_xs.mean()), 1), y0],
            "centerline_x": round(cx, 1),
            "pixels": int(xs.size), "parts": len(best["items"]), "span": int(best["span"]),
            "method": "高亮金属块按横坐标聚成竖直探杆（旧方法）"}