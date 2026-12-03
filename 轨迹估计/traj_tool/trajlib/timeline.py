"""F6 时间轴、断段与差分速度。

铁律（需求 §4.1）：横轴只用 t_trigger_mono_ns，t_wall_ns 只作展示。
缺帧或间隔过大只分段，绝不插值填补（§2 F6）。
"""

import numpy as np


def assign_segments(times_ns, seqs, cfg):
    """返回 (segment_ids, gap_flags)。段号从 1 起。"""
    n = len(times_ns)
    if n == 0:
        return [], []
    seg = [1] * n
    if n >= 2:
        diffs = np.diff(np.asarray(times_ns, dtype=np.int64))
        median = float(np.median(diffs))
        thresh = float(cfg["time"]["segment_gap_factor"]) * median if median > 0 else None
        cur = 1
        for i in range(1, n):
            gap = int(diffs[i - 1])
            discontinuity = (seqs[i] != seqs[i - 1] + 1)
            too_long = thresh is not None and gap > thresh
            if discontinuity or too_long:
                cur += 1
            seg[i] = cur
    return seg, []


def compute_velocity(rows, cfg):
    """相邻点差分。必须同时给出所用 dt；dt 过大时标 NOT_MEANINGFUL，不给假数值。"""
    limit = float(cfg["time"]["velocity_not_meaningful_dt_s"])
    out = []
    for i, r in enumerate(rows):
        rec = {
            "pair_seq": r["pair_seq"],
            "segment_id": r["segment_id"],
            "dt_s": None, "vx_mm_s": None, "vy_mm_s": None, "vz_mm_s": None,
            "speed_mm_s": None, "ax_mm_s2": None, "ay_mm_s2": None, "az_mm_s2": None,
            "vel_status": "NOT_MEANINGFUL",
            "reason": "",
        }
        if i == 0:
            rec["reason"] = "首帧无前一点"
            out.append(rec)
            continue
        prev = rows[i - 1]
        if prev["segment_id"] != r["segment_id"]:
            rec["reason"] = "跨段（缺帧或时间断开）"
            out.append(rec)
            continue
        if r["X_m"] is None or prev["X_m"] is None:
            rec["reason"] = "本帧或前帧无三维点"
            out.append(rec)
            continue
        dt = r["t_rel_s"] - prev["t_rel_s"]
        rec["dt_s"] = dt
        if dt <= 0:
            rec["reason"] = "dt 非正"
            out.append(rec)
            continue
        vx = (r["X_m"] - prev["X_m"]) * 1000.0 / dt
        vy = (r["Y_m"] - prev["Y_m"]) * 1000.0 / dt
        vz = (r["Z_m"] - prev["Z_m"]) * 1000.0 / dt
        rec.update(vx_mm_s=vx, vy_mm_s=vy, vz_mm_s=vz,
                   speed_mm_s=float(np.sqrt(vx * vx + vy * vy + vz * vz)))
        if dt > limit:
            rec["vel_status"] = "NOT_MEANINGFUL"
            rec["reason"] = f"帧间隔 {dt:.3f}s > {limit:.3f}s 上限，该数据不是连续运动"
        else:
            rec["vel_status"] = "OK"
            if i >= 2 and out[i - 1]["vel_status"] == "OK" and out[i - 1]["dt_s"]:
                dt0 = out[i - 1]["dt_s"]
                rec["ax_mm_s2"] = (rec["vx_mm_s"] - out[i - 1]["vx_mm_s"]) / max(1e-9, dt0)
                rec["ay_mm_s2"] = (rec["vy_mm_s"] - out[i - 1]["vy_mm_s"]) / max(1e-9, dt0)
                rec["az_mm_s2"] = (rec["vz_mm_s"] - out[i - 1]["vz_mm_s"]) / max(1e-9, dt0)
        out.append(rec)
    return out


def median_gap(times_ns):
    if len(times_ns) < 2:
        return 0.0
    return float(np.median(np.diff(np.asarray(times_ns, dtype=np.int64)))) / 1e9
