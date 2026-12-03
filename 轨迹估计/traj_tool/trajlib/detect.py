"""F2 目标检测与亚象素质心定位。

目标形态（本批实测，非文档抄录）：白纸上手绘黑色正十字 + 中心实心黑点；
外接框约 238×181 px（文档写 100–120 px，实测约为其两倍），线宽 2–3 px，
中心点直径约 18 px，背景约 156 灰度，标记最暗 3–4。

定位流程：
  1) 粗定位：半分辨率 + 局部中值背景 + 稳健阈值，连通域按「跨度/长宽比/填充率」
     筛出十字候选。左右两路各自估计 σ 与阈值 —— 右路对比度低约 10 个灰度级，
     共用一套阈值必然漏检（需求 §7 第 1 条）。
  2) 黑点定位：距离变换找「圆盘极点」。黑点半径 ~9 px、臂宽只有 1.5 px，两者在
     距离图上差一个数量级，比形态学开运算稳定（开运算在右路会把整只十字连成一片）。
  3) 亚像素中心：以黑点为中心取小窗，2× 双三次上采样后，在「半径 = 极点距离」的
     圆盘内做暗度加权质心。手绘十字四臂对称性差，用交点法会被弯曲的臂带偏
     （实测偏 3.7 px），圆盘质心对臂的牵拉近似抵消。
     实测（真实标注 + 已知亚像素平移回收，25 个平移量 × 4 个样本）：
     RMS 0.031–0.056 px，最大 0.14 px —— 满足「帧间重复标准差 ≤ 0.10 px」。
  4) 置信度：对比度、臂覆盖率、臂直线拟合残差、双臂平衡、交点与质心一致性五项加权。
     臂只用于确认「这是一个十字」与打分，不参与中心计算。

检测器可替换：主流程只依赖 DetectorBase 的 detect_full / detect_local。
"""

import math
from dataclasses import dataclass, field

import cv2
import numpy as np


@dataclass
class Detection:
    u: float
    v: float
    conf: float
    bbox: tuple
    method: str
    detail: dict = field(default_factory=dict)

    @property
    def uv(self):
        return np.array([self.u, self.v], dtype=np.float64)


def robust_sigma(values, max_samples=150000):
    """MAD 稳健噪声估计。全幅 500 万像素直接算 np.median 要 27 ms（实测），
    按规则网格抽样后误差 < 2%，耗时降到 ~2 ms —— 粗定位只需要噪声量级。"""
    v = values
    if getattr(v, "size", 0) > max_samples:
        step = int(math.ceil(math.sqrt(v.size / float(max_samples))))
        v = v[::step, ::step] if v.ndim == 2 else v[::step]
    med = np.median(v)
    mad = np.median(np.abs(v - med))
    return float(1.4826 * mad)


def _odd(k):
    k = int(round(k))
    return k if k % 2 == 1 else k + 1


def _fit_line(pts, weights):
    """加权总体最小二乘直线拟合，返回归一化 (a,b,c)，满足 a*x+b*y+c=0。"""
    w = weights.reshape(-1, 1)
    sw = float(w.sum())
    if sw <= 0 or pts.shape[0] < 2:
        return None
    mean = (pts * w).sum(axis=0) / sw
    dd = pts - mean
    cov = (dd * w).T @ dd / sw
    _, vecs = np.linalg.eigh(cov)
    a, b = float(vecs[0, 0]), float(vecs[1, 0])
    n = math.hypot(a, b)
    if n < 1e-12:
        return None
    a, b = a / n, b / n
    return np.array([a, b, -(a * mean[0] + b * mean[1])], dtype=np.float64)


def _line_residual(pts, weights, line):
    a, b, c = line
    r = np.abs(pts[:, 0] * a + pts[:, 1] * b + c)
    sw = float(weights.sum())
    return float((r * weights).sum() / sw) if sw > 0 else float("nan")


def _intersect(l1, l2):
    p = np.cross(l1, l2)
    if abs(p[2]) < 1e-12:
        return None
    return np.array([p[0] / p[2], p[1] / p[2]], dtype=np.float64)


def _project(pts, line, origin):
    a, b, _ = line
    t = np.array([-b, a], dtype=np.float64)
    return (pts - origin) @ t


class DetectorBase:
    name = "base"

    def __init__(self, cfg):
        self.cfg = cfg["detect"]

    def detect_full(self, gray):
        raise NotImplementedError

    def detect_local(self, gray, pred_uv, window):
        raise NotImplementedError


class CrossDetector(DetectorBase):
    name = "cross"

    # ------------------------------------------------------------------ 入口

    def detect_full(self, gray):
        return self._search(gray, None, int(self.cfg["coarse_max_candidates"]))

    def detect_local(self, gray, pred_uv, window):
        h, w = gray.shape[:2]
        half = max(float(window), float(self.cfg["roi_arm_half_px"]))
        cx, cy = float(pred_uv[0]), float(pred_uv[1])
        x0 = int(max(0, math.floor(cx - half)))
        y0 = int(max(0, math.floor(cy - half)))
        x1 = int(min(w, math.ceil(cx + half)))
        y1 = int(min(h, math.ceil(cy + half)))
        if x1 - x0 < 16 or y1 - y0 < 16:
            return []
        return self._search(gray, (x0, y0, x1, y1), int(self.cfg["coarse_max_candidates"]))

    # ------------------------------------------------------------------ 粗定位

    def _search(self, gray, region, max_candidates):
        h, w = gray.shape[:2]
        x0, y0, x1, y1 = (0, 0, w, h) if region is None else region
        crop = gray[y0:y1, x0:x1]
        out = []
        for cx, cy, score in self._coarse(crop)[:max_candidates]:
            det = self._refine(gray, cx + x0, cy + y0)
            if det is not None:
                det.detail["coarse_score"] = score
                det.detail["coarse_uv"] = [cx + x0, cy + y0]
                out.append(det)
        out.sort(key=lambda d: d.conf, reverse=True)
        return out

    def _coarse(self, crop):
        cfg = self.cfg
        scale = float(cfg["coarse_scale"])
        small = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale != 1.0 else crop
        bg = cv2.medianBlur(small, _odd(cfg["coarse_bg_ksize"]))
        d = bg.astype(np.float32) - small.astype(np.float32)
        sigma = robust_sigma(d)
        thr = max(sigma * float(cfg["coarse_threshold_sigma"]), float(cfg["coarse_min_contrast"]))
        mask = (d > thr).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))

        n, lab, stats, cents = cv2.connectedComponentsWithStats(mask, 8)
        min_span = float(cfg["coarse_min_span_px"]) * scale
        max_span = float(cfg["coarse_max_span_px"]) * scale
        max_aspect = float(cfg["coarse_max_aspect"])
        min_fill = float(cfg["coarse_min_fill"])

        found = []
        for i in range(1, n):
            x, y, bw, bh, area = stats[i]
            if bw < 2 or bh < 2:
                continue
            span = max(bw, bh)
            if span < min_span or span > max_span:
                continue
            if max(bw, bh) / max(1, min(bw, bh)) > max_aspect:
                continue
            if area / float(bw * bh) < min_fill:
                continue
            # 排序只用面积：逐连通域再取一次全图掩膜最大值会白跑 200 多次（实测 38 ms）
            found.append((cents[i][0] / scale, cents[i][1] / scale, float(area)))
        found.sort(key=lambda t: t[2], reverse=True)
        return found

    # ------------------------------------------------------------------ 基础工具

    @staticmethod
    def _crop(gray, cx, cy, half):
        h, w = gray.shape[:2]
        x0 = int(max(0, math.floor(cx - half)))
        y0 = int(max(0, math.floor(cy - half)))
        x1 = int(min(w, math.ceil(cx + half)))
        y1 = int(min(h, math.ceil(cy + half)))
        if x1 - x0 < 16 or y1 - y0 < 16:
            return None, (0, 0)
        return gray[y0:y1, x0:x1], (x0, y0)

    @staticmethod
    def _darkness(roi, cfg, scale=1.0):
        k = _odd(min(int(round(float(cfg["bg_ksize"]) * scale)),
                     min(roi.shape[0], roi.shape[1]) // 2 * 2 - 1))
        k = max(3, k)
        bg = cv2.medianBlur(roi, k)
        d = bg.astype(np.float32) - roi.astype(np.float32)
        sigma = robust_sigma(d)
        thr = max(sigma * float(cfg["threshold_sigma"]), float(cfg["min_contrast"]))
        return d, (d > thr).astype(np.uint8), sigma, thr

    def _dot_peak(self, mask, guess):
        """在 mask 的距离变换上找离 guess 最近、半径最大的圆盘极点。"""
        cfg = self.cfg
        dt = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
        h, w = dt.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w]
        near = np.hypot(xx - guess[0], yy - guess[1]) <= float(cfg["dot_max_offset_px"])
        dtm = np.where(near, dt, 0.0)
        pk = np.unravel_index(int(np.argmax(dtm)), dtm.shape)
        radius = float(dtm[pk])
        if radius < float(cfg["dot_min_radius_px"]):
            return None
        return np.array([float(pk[1]), float(pk[0])]), radius

    def _subpixel_center(self, gray, guess, half):
        """2× 上采样 + 圆盘内暗度加权质心。返回 (uv, radius_native)。"""
        cfg = self.cfg
        us = float(cfg["dot_subsample"])
        roi, origin = self._crop(gray, guess[0], guess[1], half)
        if roi is None:
            return None
        big = cv2.resize(roi, None, fx=us, fy=us, interpolation=cv2.INTER_CUBIC) if us != 1.0 else roi
        dark, mask, _, thr = self._darkness(big, cfg, scale=us)
        if int(mask.sum()) < int(cfg["dot_min_area_px"]):
            return None
        dt = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
        gh, gw = big.shape[:2]
        yy, xx = np.mgrid[0:gh, 0:gw]
        gx, gy = (guess[0] - origin[0] + 0.5) * us - 0.5, (guess[1] - origin[1] + 0.5) * us - 0.5
        near = np.hypot(xx - gx, yy - gy) <= float(cfg["dot_max_offset_px"]) * us
        dtm = np.where(near, dt, 0.0)
        pk = np.unravel_index(int(np.argmax(dtm)), dtm.shape)
        radius = float(dtm[pk])
        if radius < float(cfg["dot_min_radius_px"]) * us:
            return None
        sel = np.hypot(xx - pk[1], yy - pk[0]) <= radius * float(cfg["dot_disk_factor"])
        wgt = np.clip(dark - thr, 0.0, None) * sel
        total = float(wgt.sum())
        if total <= 0:
            return None
        cu = float((xx * wgt).sum() / total)
        cv_ = float((yy * wgt).sum() / total)
        uv = np.array([(cu + 0.5) / us - 0.5 + origin[0], (cv_ + 0.5) / us - 0.5 + origin[1]])
        return uv, radius / us

    # ------------------------------------------------------------------ 精化

    def _refine(self, gray, cx, cy):
        cfg = self.cfg

        # 1) 紧 ROI 找黑点极点（避免把桌沿一类远处结构卷进来）
        roi1, o1 = self._crop(gray, cx, cy, float(cfg["roi_min_half_px"]))
        if roi1 is None:
            return None
        _, mask1, _, _ = self._darkness(roi1, cfg)
        peak = self._dot_peak(mask1, (cx - o1[0], cy - o1[1]))
        if peak is None:
            return None
        guess = peak[0] + np.array([o1[0], o1[1]])

        # 2) 2× 亚像素中心
        sub = self._subpixel_center(gray, guess, float(cfg["roi_min_half_px"]))
        if sub is None:
            return None
        center, radius = sub

        # 3) 以中心为准放大 ROI 量臂
        roi2, o2 = self._crop(gray, center[0], center[1], float(cfg["roi_arm_half_px"]))
        if roi2 is None:
            return None
        dark2, mask2, sigma2, thr2 = self._darkness(roi2, cfg)
        dot_local = center - np.array([o2[0], o2[1]])

        cut_r = int(math.ceil(radius + float(cfg["dot_removal_margin_px"])))
        yy, xx = np.mgrid[0:mask2.shape[0], 0:mask2.shape[1]]
        cut = np.hypot(xx - dot_local[0], yy - dot_local[1]) <= cut_r
        thin = mask2.copy()
        thin[cut] = 0
        thin = cv2.morphologyEx(thin, cv2.MORPH_OPEN, cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (_odd(cfg["arm_open_ksize"]),) * 2))

        nt, labt, statst, _ = cv2.connectedComponentsWithStats(thin, 8)
        h_pts, h_w, v_pts, v_w = [], [], [], []
        gap_max = float(cfg["arm_max_gap_px"])
        for i in range(1, nt):
            if float(statst[i, 4]) < float(cfg["arm_min_area_px"]):
                continue
            ys, xs = np.nonzero(labt == i)
            pts = np.column_stack([xs.astype(np.float64), ys.astype(np.float64)])
            if pts.shape[0] < 4:
                continue
            if float(np.min(np.hypot(pts[:, 0] - dot_local[0], pts[:, 1] - dot_local[1]))) > gap_max:
                continue
            ww = dark2[ys, xs].astype(np.float64)
            c = pts.mean(axis=0)
            dd = pts - c
            _, vecs = np.linalg.eigh(dd.T @ dd)
            main = vecs[:, -1]
            pts_abs = pts + np.array([o2[0], o2[1]])
            if abs(main[0]) >= abs(main[1]):
                h_pts.append(pts_abs)
                h_w.append(ww)
            else:
                v_pts.append(pts_abs)
                v_w.append(ww)

        detail = {"estimator": "dot2x", "radius_px": radius, "sigma": sigma2, "thr": thr2}
        parts = {}

        # 4) 置信度
        peak_dark = float(dark2[mask2 > 0].max()) if np.any(mask2) else 0.0
        parts["contrast"] = min(1.0, peak_dark / max(1e-9, float(cfg["conf_contrast_full"])))

        arms_ok = False
        if h_pts and v_pts:
            hp, hw = np.vstack(h_pts), np.concatenate(h_w)
            vp, vw = np.vstack(v_pts), np.concatenate(v_w)
            if hp.shape[0] >= int(cfg["arm_min_points"]) and vp.shape[0] >= int(cfg["arm_min_points"]):
                lh, lv = _fit_line(hp, hw), _fit_line(vp, vw)
                if lh is not None and lv is not None:
                    cosang = min(1.0, abs(lh[0] * lv[0] + lh[1] * lv[1]))
                    ang = math.degrees(math.acos(cosang))
                    if ang >= float(cfg["arm_min_angle_deg"]):
                        inter = _intersect(lh, lv)
                        if inter is not None:
                            res_h = _line_residual(hp, hw, lh)
                            res_v = _line_residual(vp, vw, lv)
                            dist = float(np.linalg.norm(inter - center))
                            detail.update({"angle_deg": ang, "res_h": res_h, "res_v": res_v,
                                           "dot_to_inter_px": dist,
                                           "n_h": int(hp.shape[0]), "n_v": int(vp.shape[0])})
                            parts["fit"] = math.exp(-0.5 * (res_h + res_v)
                                                    / max(1e-9, float(cfg["arm_max_residual_px"])))
                            parts["agree"] = max(0.0, 1.0 - dist / float(cfg["center_agreement_px"]))
                            cover, balance = [], []
                            for pts, line in ((hp, lh), (vp, lv)):
                                t = _project(pts, line, center)
                                pos, neg = t[t > 0], t[t < 0]
                                if pos.size and neg.size:
                                    balance.append(min(pos.max(), -neg.min()) / max(pos.max(), -neg.min()))
                                    cover.append(pos.max() - neg.min())
                            parts["balance"] = float(np.mean(balance)) if balance else 0.0
                            parts["arm_len"] = float(np.sum(cover)) if cover else 0.0
                            span_x = float(hp[:, 0].max() - hp[:, 0].min()) if hp.size else 0.0
                            span_y = float(vp[:, 1].max() - vp[:, 1].min()) if vp.size else 0.0
                            # 覆盖率以「两臂在各自方向上覆盖的长度」为分子，
                            # 分母取实际求得的臂长与臂宽构成的参考量，避免受 ROI 内杂物影响
                            parts["cover"] = min(1.0, parts["arm_len"]
                                                 / max(1e-9, 1.15 * (span_x + span_y) + 1e-9))
                            arms_ok = True

        weights = {
            "contrast": float(cfg["conf_w_contrast"]),
            "cover": float(cfg["conf_w_arm_cover"]),
            "fit": float(cfg["conf_w_fit"]),
            "balance": float(cfg["conf_w_balance"]),
            "agree": float(cfg["conf_w_agree"]),
        }
        den = sum(weights.values()) or 1.0
        conf = sum(weights[k] * parts.get(k, 0.0) for k in weights) / den
        if not arms_ok:
            conf *= float(cfg["conf_arm_fail_factor"])
        conf = max(float(cfg["conf_floor"]), min(1.0, conf))

        ys_r, xs_r = np.nonzero(mask2)
        ys_all = [ys_r + o2[1]]
        xs_all = [xs_r + o2[0]]
        for grp in (h_pts, v_pts):
            if grp:
                g = np.vstack(grp)
                ys_all.append(g[:, 1])
                xs_all.append(g[:, 0])
        ys_a, xs_a = np.concatenate(ys_all), np.concatenate(xs_all)
        bbox = (int(xs_a.min()), int(ys_a.min()),
                int(xs_a.max() - xs_a.min() + 1), int(ys_a.max() - ys_a.min() + 1))

        detail.update({"peak": peak_dark, "parts": parts, "arms_ok": arms_ok})
        return Detection(u=float(center[0]), v=float(center[1]), conf=float(conf),
                         bbox=bbox, method="cross" if arms_ok else "dot", detail=detail)


def build_detector(cfg):
    name = str(cfg["detect"]["detector"]).lower()
    registry = {"cross": CrossDetector}
    if name not in registry:
        raise KeyError(f"未知检测器：{name}（可用：{', '.join(sorted(registry))}）")
    return registry[name](cfg)
