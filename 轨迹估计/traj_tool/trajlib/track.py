"""F3 跨帧持续跟踪。

规则（需求 §2 F3）：
  - 首帧全图搜索，之后在上一帧位置附近局部搜索，搜索窗随上一帧位移自适应；
  - 连续 N 次检测失败 → LOST，下一帧起退回全图搜索；
  - 全图搜索出现多个候选时，按「与上一帧距离 + 置信度 + 极线一致性」三者择一，
    并把择一依据写进报告，不许默默取第一个。

跳变（JUMP）是三维量，只能三角化之后判断，因此放在 pipeline 里做，本模块只管像素域。
"""

import math

import numpy as np


class Tracker:
    def __init__(self, cfg, detector, side):
        self.cfg = cfg["track"]
        self.detector = detector
        self.side = side
        self.reset()

    def reset(self):
        self.uv = None
        self.prev_uv = None
        self.step_px = 0.0
        self.fails = 0
        self.lost = True
        self.frames_since_lost = 0

    def window(self):
        base = float(self.cfg["base_window_px"])
        w = base + float(self.cfg["velocity_window_factor"]) * self.step_px
        return min(float(self.cfg["max_window_px"]), w)

    def step(self, gray):
        """返回 (detection 或 None, info)。info 含搜索模式与候选数，供报告记录。"""
        info = {"mode": "full", "candidates": 0, "window": None}
        dets = []
        if self.uv is not None:
            pred = self.uv
            win = self.window()
            info.update(mode="local", window=win)
            dets = self.detector.detect_local(gray, pred, win)
        if not dets:
            info["mode"] = "full" if self.uv is None else "local->full"
            dets = self.detector.detect_full(gray)
        info["candidates"] = len(dets)

        ok = [d for d in dets if d.conf >= float(self.detector.cfg["conf_min_ok"])]
        if not ok:
            self.fails += 1
            self.frames_since_lost += 1
            if self.fails >= int(self.cfg["lost_after_failures"]):
                self.uv = None
                self.prev_uv = None
                self.step_px = 0.0
                self.lost = True
                info["mode"] += "+LOST"
            return None, info

        best = ok[0]
        if len(ok) > 1:
            best = self._select(ok, info)
        self._update(best)
        return best, info

    def _select(self, cands, info):
        """多候选择一：距离 + 置信度。极线一致性在 pipeline 里补（需要另一路）。"""
        w_d = float(self.cfg["select_w_distance"])
        w_c = float(self.cfg["select_w_confidence"])
        ref = self.uv if self.uv is not None else cands[0].uv
        scored = []
        for d in cands:
            dist = float(np.linalg.norm(d.uv - ref))
            s = -w_d * dist + w_c * d.conf
            scored.append((s, dist, d))
        scored.sort(key=lambda t: t[0], reverse=True)
        info["selection"] = {
            "rule": "distance+confidence",
            "n": len(cands),
            "chosen_uv": [round(float(scored[0][2].u), 3), round(float(scored[0][2].v), 3)],
            "runner_up": [round(float(scored[1][2].u), 3), round(float(scored[1][2].v), 3)],
            "chosen_dist_px": round(scored[0][1], 3),
            "runner_up_dist_px": round(scored[1][1], 3),
        }
        return scored[0][2]

    def _update(self, det):
        if self.uv is not None:
            self.step_px = float(np.linalg.norm(det.uv - self.uv))
        self.prev_uv = self.uv
        self.uv = det.uv
        self.fails = 0
        self.lost = False
        self.frames_since_lost = 0
