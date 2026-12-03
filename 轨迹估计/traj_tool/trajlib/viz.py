"""F7 可视化：只用 OpenCV 绘制，不依赖 matplotlib（要求见 §2 F7）。

图上的文字一律 ASCII —— OpenCV 的 Hershey 字体不含中文字形，写中文会变成问号，
中文说明留在 report.md 里。

排版约定（都是踩过的坑）：
  - 单位写进标题行（"X(t) [m]"），不再单画一个 y 轴标签，避免和顶端刻度标签压字；
  - 刻度标签按画布边界夹紧，最左/最右的标签不再被裁掉；
  - 堆叠图的总高度额外留出底部余量，最后一张的 x 轴标题不会被切。
"""

import math

import cv2
import numpy as np

from .imageio import write_png

FONT = cv2.FONT_HERSHEY_SIMPLEX
FS_TICK = 0.45
FS_TITLE = 0.58
FS_AXIS = 0.45


class _Axes:
    def __init__(self, canvas, rect, xlim, ylim, cfg, equal=False):
        self.c = canvas
        self.x0, self.y0, self.x1, self.y1 = [int(v) for v in rect]
        self.cfg = cfg
        self.xlim = xlim
        self.ylim = ylim
        if equal:
            self._equalize()

    def _equalize(self):
        (xa, xb), (ya, yb) = self.xlim, self.ylim
        sx, sy = max(1e-12, xb - xa), max(1e-12, yb - ya)
        px, py = max(1, self.x1 - self.x0), max(1, self.y1 - self.y0)
        scale = min(px / sx, py / sy)
        cx, cy = (xa + xb) / 2, (ya + yb) / 2
        self.xlim = (cx - px / scale / 2, cx + px / scale / 2)
        self.ylim = (cy - py / scale / 2, cy + py / scale / 2)

    def pt(self, x, y):
        xa, xb = self.xlim
        ya, yb = self.ylim
        u = self.x0 + (x - xa) / max(1e-12, xb - xa) * (self.x1 - self.x0)
        v = self.y1 - (y - ya) / max(1e-12, yb - ya) * (self.y1 - self.y0)
        return int(round(u)), int(round(v))

    def _label(self, text, x, y, anchor="c"):
        (tw, th), _ = cv2.getTextSize(text, FONT, FS_TICK, 1)
        W = self.c.shape[1]
        H = self.c.shape[0]
        if anchor == "c":
            x -= tw // 2
        x = max(2, min(W - tw - 2, x))
        y = max(th + 1, min(H - 2, y))
        cv2.putText(self.c, text, (x, y), FONT, FS_TICK, tuple(self.cfg["fg_bgr"]), 1, cv2.LINE_AA)

    def draw(self, title, xticks=5, yticks=5):
        cfg = self.cfg
        fg, grid = tuple(cfg["fg_bgr"]), tuple(cfg["grid_bgr"])
        cv2.rectangle(self.c, (self.x0, self.y0), (self.x1, self.y1), fg, 1)
        for x in _nice_ticks(self.xlim[0], self.xlim[1], xticks):
            u, _ = self.pt(x, self.ylim[0])
            cv2.line(self.c, (u, self.y0), (u, self.y1), grid, 1)
            if self.x0 + 10 <= u <= self.x1 - 10:
                self._label(_tick_text(x), u, self.y1 + 20, anchor="c")
        for y in _nice_ticks(self.ylim[0], self.ylim[1], yticks):
            _, v = self.pt(self.xlim[0], y)
            cv2.line(self.c, (self.x0, v), (self.x1, v), grid, 1)
            # 顶端/底端的刻度标签会和标题或边框压字，宁可只留网格线
            if self.y0 + 16 <= v <= self.y1 - 4:
                self._label(_tick_text(y), self.x0 - 8, v + 5, anchor="r")
        cv2.putText(self.c, title, (self.x0, self.y0 - 20), FONT, FS_TITLE, fg, 1, cv2.LINE_AA)

    def xlabel(self, text):
        self._label(text, (self.x0 + self.x1) // 2, self.y1 + 44, anchor="c")


def _nice_ticks(lo, hi, n=5):
    """1/2/2.5/5 × 10^k 的整齐刻度，避免出现 552.343 这种读数。"""
    span = max(1e-12, hi - lo)
    raw = span / max(1, n)
    mag = 10.0 ** math.floor(math.log10(raw))
    step = mag
    for m in (1.0, 2.0, 2.5, 5.0, 10.0):
        step = m * mag
        if span / step <= n * 1.25:
            break
    start = math.ceil(lo / step - 1e-9) * step
    ticks = []
    v = start
    while v <= hi + step * 0.5 and len(ticks) < 40:
        ticks.append(round(v, 12))
        v += step
    return ticks


def _tick_text(v):
    if abs(v) < 1e-12:
        return "0"
    if abs(v) >= 1000 or abs(v) < 1e-3:
        return f"{v:.3g}"
    return f"{v:g}"


def _blank(w, h, v):
    return np.full((h, w, 3), tuple(v["bg_bgr"]), dtype=np.uint8)


def _segments(rows):
    out = {}
    for i, r in enumerate(rows):
        if r.get("X_m") is None:
            continue
        out.setdefault(r["segment_id"], []).append((i, r["X_m"], r["Y_m"], r["Z_m"]))
    return sorted(out.items())


def plot_trajectory_views(rows, cfg, path):
    v = cfg["viz"]
    w, h = int(v["panel_w"]), int(v["panel_h"])
    canvas = _blank(w * 3, h, v)
    segs = _segments(rows)
    axes_def = [(1, 2, "X", "Y"), (1, 3, "X", "Z"), (2, 3, "Y", "Z")]
    for k, (ia, ib, la, lb) in enumerate(axes_def):
        rect = (k * w + int(v["margin_l"]), int(v["margin_t"]),
                (k + 1) * w - int(v["margin_r"]), h - int(v["margin_b"]))
        vals = [p for _, pts in segs for p in pts]
        if not vals:
            ax = _Axes(canvas, rect, (0, 1), (0, 1), v)
            ax.draw(f"{la}{lb}  [m]  no valid point")
            ax.xlabel(f"{la} (m)")
            continue
        xs = [p[ia] for p in vals]
        ys = [p[ib] for p in vals]
        pad = 0.05 * max(1e-6, max(max(xs) - min(xs), max(ys) - min(ys)))
        ax = _Axes(canvas, rect, (min(xs) - pad, max(xs) + pad),
                   (min(ys) - pad, max(ys) + pad), v, equal=True)
        ax.draw(f"{la}{lb}  [m]   start=green end=red")
        ax.xlabel(f"{la} (m)")
        for seg_id, pts in segs:
            poly = np.array([ax.pt(p[ia], p[ib]) for p in pts], dtype=np.int32)
            if len(poly) >= 2:
                cv2.polylines(canvas, [poly], False, tuple(v["line_bgr"]),
                              int(v["line_thickness"]), cv2.LINE_AA)
            for j, p in enumerate(pts):
                c = tuple(v["pt_bgr"])
                if j == 0:
                    c = tuple(v["start_bgr"])
                elif j == len(pts) - 1:
                    c = tuple(v["end_bgr"])
                cv2.circle(canvas, ax.pt(p[ia], p[ib]), int(v["point_radius"]), c, -1, cv2.LINE_AA)
    return write_png(path, canvas)


def _series_panel(canvas, rect, rows, key, cfg, title, unit, color=None):
    v = cfg["viz"]
    xs = [r["t_rel_s"] for r in rows if r.get(key) is not None]
    ys = [r[key] for r in rows if r.get(key) is not None]
    tmax = max([r["t_rel_s"] for r in rows], default=1.0) or 1.0
    xlim = (0.0, tmax)
    if not ys:
        ax = _Axes(canvas, rect, xlim, (0, 1), v)
        ax.draw(f"{title}  [{unit}]  no valid value")
        ax.xlabel("t (s)")
        return
    lo, hi = min(ys), max(ys)
    pad = 0.10 * (hi - lo) if hi > lo else max(1e-6, abs(hi) * 0.05 + 1e-6)
    ax = _Axes(canvas, rect, xlim, (lo - pad, hi + pad), v)
    ax.draw(f"{title}  [{unit}]")
    ax.xlabel("t (s)")
    color = tuple(color or v["line_bgr"])
    prev = None
    for r in rows:
        if r.get(key) is None:
            prev = None
            continue
        p = ax.pt(r["t_rel_s"], r[key])
        if prev is not None and r["segment_id"] == prev[0]:
            cv2.line(canvas, prev[1], p, color, int(v["line_thickness"]), cv2.LINE_AA)
        cv2.circle(canvas, p, int(v["point_radius"]) - 1, color, -1, cv2.LINE_AA)
        prev = (r["segment_id"], p)


def _stacked(rows, cfg, path, specs):
    v = cfg["viz"]
    w = int(v["panel_w"])
    panel_h = int(v["panel_h"] * 0.62)
    mb = int(v["margin_b"])
    canvas = _blank(w, panel_h * len(specs) + mb, v)
    for k, (key, title, unit, color) in enumerate(specs):
        top = k * panel_h
        rect = (int(v["margin_l"]), top + int(v["margin_t"]),
                w - int(v["margin_r"]), top + panel_h - 30)
        _series_panel(canvas, rect, rows, key, cfg, title, unit, color)
    return write_png(path, canvas)


def plot_time_series(rows, cfg, path):
    v = cfg["viz"]
    specs = [
        ("X_m", "X(t)", "m", v["line_bgr"]),
        ("Y_m", "Y(t)", "m", [80, 120, 40]),
        ("Z_m", "Z(t)", "m", [160, 60, 160]),
    ]
    return _stacked(rows, cfg, path, specs)


def plot_quality(rows, cfg, path):
    v = cfg["viz"]
    specs = [
        ("disp_px", "disparity", "px", v["line_bgr"]),
        ("epi_err_px", "epipolar residual", "px", [40, 120, 160]),
        ("conf_mean", "confidence", "-", [60, 150, 60]),
    ]
    return _stacked(rows, cfg, path, specs)


def draw_overlay(img_bgr, row, cfg, path, side="L"):
    s = float(cfg["output"]["overlay_scale"])
    small = cv2.resize(img_bgr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    fg = (30, 30, 30)
    uv = row.get("uv_raw_" + side)
    if uv:
        u, v = uv[0] * s, uv[1] * s
        cv2.drawMarker(small, (int(round(u)), int(round(v))), (0, 0, 255),
                       cv2.MARKER_CROSS, 18, 1, cv2.LINE_AA)
        cv2.putText(small, side, (int(u) + 10, int(v) - 10), FONT, 0.55, (0, 0, 255), 1, cv2.LINE_AA)
    txt = f"P{row['pair_seq']:04d}  {row['status']}  t={row['t_rel_s']:.3f}s"
    cv2.putText(small, txt, (10, 24), FONT, 0.6, fg, 2, cv2.LINE_AA)
    if row.get("X_m") is not None:
        txt2 = f"X={row['X_m']:.4f} Y={row['Y_m']:.4f} Z={row['Z_m']:.4f} m  d={row['disp_px']:.2f}px"
        cv2.putText(small, txt2, (10, 48), FONT, 0.5, fg, 1, cv2.LINE_AA)
    return write_png(path, small)
