# -*- coding: utf-8 -*-
"""
采集数据体检与放行判定（只读）

只回答一个问题：这一场会话能不能进标定。三态结论：放行 / 补拍 / 重采。

只读铁律：
  本脚本只 open() 三样东西——session.json、manifest.jsonl、以及 manifest 里 file 字段
  指到的那张 PNG。不写、不删、不重命名会话目录里任何东西；报告一律写到会话目录之外，
  且写之前会显式检查目标路径不在会话目录内，越界直接拒绝运行。
  文件路径一律从 manifest 的 file 字段取，绝不按 left/right 之类规则去拼——
  这样 v6 的 left/ 平铺布局和 v8 的 raw/left/ 布局都能读，且元数据始终是唯一事实来源。

不用标靶、不用角点、不用边缘：图像侧只取全图统计量（均值、标准差、饱和/欠曝像素比例、
降采样后的全图平均绝对差）。任何需要"看懂画面内容"的判断都不在这里做。

阈值来源只有三种，代码里逐条标注：
  预算  由 1 mm 精度预算反推
  实测  由已知实测值推定
  待定  无依据，需 N 对样本后由分布定（脚本只报分布，不假装有判据）

用法：
  python qc_release.py --session <会话目录>
  python qc_release.py --session <会话目录> --deep          额外读图算饱和/欠曝/相邻对差异
  python qc_release.py --session <会话目录> --no-write      只打印，不落报告

退出码：0 放行 / 10 补拍 / 11 重采 / 2 无法读取会话
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:                                    # 写日志文件时按控制台编码（936）落盘，不强行改 UTF-8；
    sys.stdout.reconfigure(errors="replace")   # 只兜住打不出来的字符，免得一条报错带崩整段输出
except Exception:
    pass

try:
    import cv2
    import numpy as np
except Exception as e:
    print("缺少库：", e)
    sys.exit(1)


# ============================================================ 判据配置
# 换相机/换物距时只改这里。每个阈值后面写清楚来源，来源为"待定"的不要当判据用。
PENDING_N = 40          # 待定阈值需要的样本对数：P95 在 n<20 时估计方差极大，取 40 留余量（统计推算）

# 1 mm 精度预算：把总误差拆开，同步项只准吃掉 10%
BUDGET_MM = 1.0
SYNC_SHARE = 0.10

# 光学与几何：像元与焦距是厂方标称，物距只有设计区间（本轮尚未逐会话实测）
PIXEL_UM = 2.2                          # 厂方 datasheet
FOCAL_MM = 25.0                         # 厂方铭牌
WD_RANGE_MM = (1000.0, 1200.0)          # 方案 v7 设计约束，非实测

FPS_EXPECTED_HZ = 22.0                  # 实测（两台同时跑的下沿）
SYNC_BUDGET_MS = 2.0                    # 预算
SYNC_MEASURED_PEAK_MS = 0.6             # 实测峰值
LUMA_RIPPLE_BAD_PCT = 26.29             # 实测（编号 1，坏）
LUMA_RIPPLE_GOOD_PCT = 0.35             # 实测（编号 2，好）
LUMA_RIPPLE_LIMIT_PCT = 1.0             # 实测两点定界：好机 0.35%、坏机 26.29%
LUMA_DIFF_LIMIT = 15.0                  # 方案 v7 配置
LUMA_FLOOR = 20.0                       # 待定：无实测分布，仅沿用旧配置做告警

SAT_LEVEL = 250                         # 定义式：8 位灰度 >=250 记为饱和
DARK_LEVEL = 5                          # 定义式：<=5 记为欠曝
SAT_PCT_LIMIT = None                    # 待定
DARK_PCT_LIMIT = None                   # 待定
DRIFT_PCT_LIMIT = None                  # 待定

FRAME_PERIOD_MS = 1000.0 / FPS_EXPECTED_HZ     # 推算
WRITE_SLOW_MS = FRAME_PERIOD_MS * 1.0          # 推算：单帧落盘超一个帧周期算慢
WRITE_SLOW_P95_MS = FRAME_PERIOD_MS * 2.0      # 推算

EXIT_OK, EXIT_PATCH, EXIT_REDO, EXIT_UNREADABLE = 0, 10, 11, 2

MUST, WARN, INFO = "必须通过", "警告", "信息"


def gsd_um_per_px(wd_mm: Optional[float]) -> Optional[float]:
    if wd_mm is None:
        return None
    return PIXEL_UM * float(wd_mm) / FOCAL_MM


def gsd_bounds() -> Tuple[float, float]:
    lo, hi = WD_RANGE_MM
    a = PIXEL_UM * lo / FOCAL_MM
    b = PIXEL_UM * hi / FOCAL_MM
    return min(a, b), max(a, b)


def sync_budget_derive() -> Dict[str, Any]:
    """把 2.0 ms 这个数从 1 mm 预算反推出来，而不是拍脑袋。"""
    lo, hi = gsd_bounds()
    allow_mm = BUDGET_MM * SYNC_SHARE
    creep_mm_s = allow_mm / (SYNC_BUDGET_MS / 1000.0)
    return {"budget_mm": allow_mm, "creep_mm_s": creep_mm_s,
            "px_at_near": allow_mm * 1000.0 / lo, "px_at_far": allow_mm * 1000.0 / hi,
            "gsd_near": lo, "gsd_far": hi}


# ============================================================ 结果容器

@dataclass
class Item:
    key: str
    level: str
    title: str
    value: Any
    threshold: Any
    source: str
    note: str = ""
    offenders: List[Any] = field(default_factory=list)


@dataclass
class Verdict:
    level: str
    headline: str
    reasons: List[str]
    patch_pairs: List[int] = field(default_factory=list)


# ============================================================ 读

def load_session(session_dir: Path) -> Dict[str, Any]:
    p = session_dir / "session.json"
    if not p.exists():
        raise FileNotFoundError("缺少 session.json：%s" % p)
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def load_manifest(session_dir: Path) -> List[Dict[str, Any]]:
    p = session_dir / "manifest.jsonl"
    if not p.exists():
        raise FileNotFoundError("缺少 manifest.jsonl：%s" % p)
    rows: List[Dict[str, Any]] = []
    with open(p, "r", encoding="utf-8") as f:
        for ln, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise ValueError("manifest.jsonl 第 %d 行不是合法 JSON：%s" % (ln, e))
    return rows


def read_gray(path: Path) -> Optional[np.ndarray]:
    """中文路径安全：imread 走 fromfile 这条不受路径编码影响的路。只读。"""
    try:
        buf = np.fromfile(str(path), dtype=np.uint8)
        if buf.size == 0:
            return None
        img = cv2.imdecode(buf, cv2.IMREAD_UNCHANGED)
    except Exception:
        return None
    if img is None:
        return None
    if img.ndim == 3:
        return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.shape[2] == 3 else img[:, :, 0]
    return img


# ============================================================ 2 完整性

def check_completeness(metas: List[Dict[str, Any]], session_dir: Path,
                       sides: List[str]) -> List[Item]:
    out: List[Item] = []
    by_pair: Dict[int, Dict[str, Dict[str, Any]]] = {}
    for m in metas:
        by_pair.setdefault(int(m["pair_seq"]), {})[m["side"]] = m

    seqs = sorted(by_pair)
    expect = list(range(seqs[0], seqs[0] + len(seqs))) if seqs else []
    gaps = [s for s in (range(seqs[0], seqs[-1] + 1) if seqs else []) if s not in by_pair]
    out.append(Item("seq_gap", MUST, "pair_seq 连续性", "缺号 %s" % (gaps or "无"),
                    "连续无缺号", "定义式：序号即完整性指标",
                    note="缺号说明那一次触发失败或该对被删" if gaps else "", offenders=gaps))

    bad_pair = [p for p, d in by_pair.items() if sorted(d) != sorted(sides)]
    out.append(Item("pair_paired", MUST, "每对 L/R 齐全",
                    "缺侧的对 %s" % (bad_pair or "无"),
                    "每对含 %s" % "/".join(sides), "定义式",
                    note="缺侧的对不能用于双目", offenders=bad_pair))

    dup = len(metas) - len({(int(m["pair_seq"]), m["side"]) for m in metas})
    out.append(Item("dup", MUST, "重复记录", dup, 0, "定义式",
                    offenders=[p for p in by_pair if len(by_pair[p]) > len(sides)]))

    size_bad, hash_bad, zero, undecodable, wrong_shape = [], [], [], [], []
    for m in metas:
        p = session_dir / m["file"]
        if not p.exists():
            size_bad.append(m["file"])
            continue
        sz = p.stat().st_size
        if sz == 0:
            zero.append(m["file"])
            continue
        if sz != m.get("file_size"):
            size_bad.append(m["file"])
    out.append(Item("size", MUST, "file_size 与记录一致",
                    "%d 个不符" % len(size_bad), "0 个不符", "定义式",
                    offenders=size_bad))
    out.append(Item("zero", MUST, "零字节文件", len(zero), 0, "定义式", offenders=zero))

    # 哈希与尺寸这两条要真读文件才能判，成本可控（只读一遍）
    import hashlib
    for m in metas:
        p = session_dir / m["file"]
        if not p.exists() or p.stat().st_size == 0:
            continue
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if m.get("sha256") and h.hexdigest() != m["sha256"]:
            hash_bad.append(m["file"])
    out.append(Item("sha", MUST, "sha256 与记录一致",
                    "%d 个不符" % len(hash_bad), "0 个不符", "定义式",
                    note="不符 = 文件被替换或被截断" if hash_bad else "", offenders=hash_bad))

    # 半截图：PNG 能解出来但尺寸不对，或尾部截断导致解码失败
    for m in metas[:]:
        p = session_dir / m["file"]
        if not p.exists() or p.stat().st_size == 0:
            continue
        g = read_gray(p)
        if g is None:
            undecodable.append(m["file"])
        elif (g.shape[1], g.shape[0]) != (m.get("width"), m.get("height")):
            wrong_shape.append(m["file"])
    out.append(Item("decode", MUST, "PNG 可完整解码", "%d 个失败" % len(undecodable),
                    0, "定义式", note="解不出来通常是写盘被中断", offenders=undecodable))
    out.append(Item("shape", MUST, "解码尺寸与记录一致", "%d 个不符" % len(wrong_shape),
                    0, "定义式", offenders=wrong_shape))

    # 记录自洽：sync_delta_ms 必须等于该对自己两个 t_grab_done 的极差
    inconsistent = []
    grab: Dict[int, Dict[str, int]] = {}
    for m in metas:
        if m.get("t_grab_done_mono_ns") is not None:
            grab.setdefault(int(m["pair_seq"]), {})[m["side"]] = int(m["t_grab_done_mono_ns"])
    for m in metas:
        if m.get("sync_delta_ms") is None:
            continue
        d = grab.get(int(m["pair_seq"]), {})
        if len(d) < 2:
            continue
        calc = (max(d.values()) - min(d.values())) / 1e6
        if abs(calc - float(m["sync_delta_ms"])) > 0.01:
            inconsistent.append("P%04d（记 %s / 算 %.3f）"
                                % (int(m["pair_seq"]), m["sync_delta_ms"], calc))
    out.append(Item("sync_consistent", MUST,
                    "sync_delta_ms 与原始时刻自洽",
                    "%d 处不自洽" % len(inconsistent), "0 处", "定义式",
                    note="不一致说明记录被改过，或两侧写的不是同一个值",
                    offenders=sorted(set(inconsistent))))

    on_disk = sorted(p for p in session_dir.rglob("*")
                     if p.is_file() and p.suffix.lower() == ".png"
                     and (".tmp." not in p.name))
    listed = {str(Path(m["file"])) for m in metas}
    extra = [str(p.relative_to(session_dir)).replace("\\", "/") for p in on_disk
             if str(p.relative_to(session_dir)) not in listed]
    out.append(Item("orphan", MUST, "目录内 PNG 数 == manifest 行数",
                    "PNG %d 个 / 记录 %d 行 / 多出 %d 个"
                    % (len(on_disk), len(metas), len(extra)),
                    "两者相等", "定义式",
                    note="多出来的文件没有任何记录指向它，无法追溯" if extra else "",
                    offenders=extra))
    return out


# ============================================================ 3 同步

def check_sync(metas: List[Dict[str, Any]]) -> List[Item]:
    out: List[Item] = []
    vals = [float(m["sync_delta_ms"]) for m in metas if m.get("sync_delta_ms") is not None]
    pairs: Dict[int, float] = {}
    for m in metas:
        if m.get("sync_delta_ms") is not None:
            pairs[int(m["pair_seq"])] = float(m["sync_delta_ms"])
    if not vals:
        out.append(Item("sync", WARN, "同步差", "无有效记录", SYNC_BUDGET_MS, "预算",
                        note="sync_delta_ms 全为 None：采集时没记到 grab 时刻"))
        return out

    s = sorted(vals)
    def q(p):
        if len(s) == 1:
            return s[0]
        k = (len(s) - 1) * p
        lo, hi = int(k), min(int(k) + 1, len(s) - 1)
        return s[lo] + (s[hi] - s[lo]) * (k - lo)

    over = sorted(p for p, v in pairs.items() if v > SYNC_BUDGET_MS)
    out.append(Item("sync_all", MUST, "单对同步差超判废线",
                    "超限 %d 对（占比 %.1f%%）" % (len(over), 100.0 * len(over) / len(pairs)),
                    "<= %.2f ms" % SYNC_BUDGET_MS,
                    "预算：1mm 精度里同步项只准占 %.0f%%（%.2f mm），"
                    "等价于两帧之间残余蠕动 <= %.0f mm/s"
                    % (SYNC_SHARE * 100, BUDGET_MM * SYNC_SHARE, sync_budget_derive()["creep_mm_s"]),
                    offenders=over))
    out.append(Item("sync_p50", INFO, "同步差中位", round(q(0.50), 3),
                    round(SYNC_MEASURED_PEAK_MS, 3), "实测峰值参考"))
    out.append(Item("sync_p95", WARN, "同步差 P95", round(q(0.95), 3),
                    SYNC_MEASURED_PEAK_MS, "实测：2026-11-24 峰值 0.6 ms",
                    note="P95 明显高于实测峰值 = 这一场比基线差"))
    out.append(Item("sync_max", INFO, "同步差最大", round(max(vals), 3), "-", "-"))

    # 簇：跨越帧边界的离散异常，特征是落在 ~一个帧周期的整数倍附近
    cluster = sorted(p for p, v in pairs.items() if abs(v - FRAME_PERIOD_MS) <= 10.0)
    out.append(Item("sync_cluster", INFO,
                    "疑似跨帧边界（落在 1 个帧周期 %.1f ms 附近）" % FRAME_PERIOD_MS,
                    len(cluster), "-", "推算 1/fps",
                    note="这些对的同步差是离散的一帧量级，不是渐变", offenders=cluster))
    return out


# ============================================================ 4 图像质量

def check_images(metas: List[Dict[str, Any]], session_dir: Path,
                 sides: List[str], deep: bool) -> List[Item]:
    out: List[Item] = []
    luma = [float(m["mean_luma"]) for m in metas if m.get("mean_luma") is not None]
    stds = [float(m["std_luma"]) for m in metas if m.get("std_luma") is not None]

    if luma:
        below = sum(1 for v in luma if v < LUMA_FLOOR)
        out.append(Item("luma_floor", INFO, "平均亮度下限",
                        "最低 %.1f（%d 帧）；低于旧经验线 %.0f 的有 %d 帧"
                        % (min(luma), len(luma), LUMA_FLOOR, below), "待定",
                        "待定：无实测分布。旧配置的 20 只在说明里当提示，不参与判定",
                        offenders=[int(m["pair_seq"]) + "/" + m["side"] for m in metas
                                   if m.get("mean_luma") is not None and m["mean_luma"] < LUMA_FLOOR]))
    else:
        out.append(Item("luma_floor", INFO, "平均亮度下限", "无记录", "-", "待定"))

    if stds:
        out.append(Item("std", INFO, "亮度标准差范围",
                        "%.2f – %.2f" % (min(stds), max(stds)), "待定", "待定",
                        note="过低说明画面几乎是平的（镜头盖/白墙），需 %d 对样本后定" % PENDING_N))

    # 左右亮度差：同一次触发内两路平均亮度之差
    by_pair: Dict[int, Dict[str, Dict[str, Any]]] = {}
    for m in metas:
        by_pair.setdefault(int(m["pair_seq"]), {})[m["side"]] = m
    diffs = []
    for p, d in by_pair.items():
        if len(d) == len(sides) and all(d[s].get("mean_luma") is not None for s in sides):
            vals = [d[s]["mean_luma"] for s in sides]
            diffs.append((p, max(vals) - min(vals)))
    if diffs:
        worst = max(diffs, key=lambda kv: kv[1])
        over = [p for p, v in diffs if v > LUMA_DIFF_LIMIT]
        out.append(Item("luma_diff", WARN, "左右平均亮度差",
                        "最大 %.1f（P%04d）；超 %.0f 的对：%d 个"
                        % (worst[1], worst[0], LUMA_DIFF_LIMIT, len(over)),
                        "<= %.1f" % LUMA_DIFF_LIMIT, "方案 v7 配置",
                        note="两路角点定位噪声不同，标定残差会左右不对称",
                        offenders=over))

    # 同侧相邻对的亮度漂移：看镜头光路/照明在采集期间是否在变
    drift_bad: List[str] = []
    drift_rows: List[Tuple[int, str, float]] = []
    for s in sides:
        seq = [m for m in sorted(metas, key=lambda x: int(x["pair_seq"])) if m["side"] == s]
        for a, b in zip(seq, seq[1:]):
            if a.get("mean_luma") is None or b.get("mean_luma") is None:
                continue
            prev = a["mean_luma"]
            d = (b["mean_luma"] - prev) / max(1e-6, prev) * 100.0
            drift_rows.append((int(b["pair_seq"]), s, d))
    if drift_rows:
        worst = max(drift_rows, key=lambda r: abs(r[2]))
        if DRIFT_PCT_LIMIT is not None:
            drift_bad = ["P%04d/%s" % (p, s) for p, s, d in drift_rows if abs(d) > DRIFT_PCT_LIMIT]
        out.append(Item("drift", INFO, "同侧相邻对亮度漂移",
                        "最大 %.2f%%（P%04d/%s）" % (worst[2], worst[0], worst[1]),
                        "待定" if DRIFT_PCT_LIMIT is None else "%.1f%%" % DRIFT_PCT_LIMIT,
                        "待定：需 %d 对样本后由分布定" % PENDING_N,
                        note="漂移大 = 照明在变或光圈在动，与'手没停稳'无关",
                        offenders=drift_bad))

    if not deep:
        out.append(Item("sat", INFO, "过曝/欠曝比例",
                        "未计算（需要 --deep 才读图）", "待定", "待定"))
        return out

    sat_vals: List[Tuple[int, str, float]] = []
    dark_vals: List[Tuple[int, str, float]] = []
    for m in metas:
        g = read_gray(session_dir / m["file"])
        if g is None:
            continue
        sat_vals.append((int(m["pair_seq"]), m["side"],
                         float((g >= SAT_LEVEL).mean() * 100.0)))
        dark_vals.append((int(m["pair_seq"]), m["side"],
                          float((g <= DARK_LEVEL).mean() * 100.0)))
    if sat_vals:
        w = max(sat_vals, key=lambda r: r[2])
        out.append(Item("sat", WARN, "饱和像素比例（>=%d）" % SAT_LEVEL,
                        "最大 %.2f%%（P%04d/%s）" % (w[2], w[0], w[1]),
                        "待定" if SAT_PCT_LIMIT is None else "%.2f%%" % SAT_PCT_LIMIT,
                        "待定：需 %d 对样本后由分布定" % PENDING_N,
                        note="饱和像素的灰度被削平，那里定位出的角点会系统偏内"))
        w2 = max(dark_vals, key=lambda r: r[2])
        out.append(Item("dark", WARN, "欠曝像素比例（<=%d）" % DARK_LEVEL,
                        "最大 %.2f%%（P%04d/%s）" % (w2[2], w2[0], w2[1]),
                        "待定" if DARK_PCT_LIMIT is None else "%.2f%%" % DARK_PCT_LIMIT,
                        "待定：需 %d 对样本后由分布定" % PENDING_N,
                        note="欠曝区信噪比低，角点会跳"))

    # 相邻对全图平均绝对差：唯一的"手没停稳"间接证据
    for s in sides:
        seq = [m for m in sorted(metas, key=lambda x: int(x["pair_seq"])) if m["side"] == s]
        diffs2 = []
        for a, b in zip(seq, seq[1:]):
            ga, gb = read_gray(session_dir / a["file"]), read_gray(session_dir / b["file"])
            if ga is None or gb is None or ga.shape != gb.shape:
                continue
            sa = cv2.resize(ga, (324, 243), interpolation=cv2.INTER_AREA).astype(np.int16)
            sb = cv2.resize(gb, (324, 243), interpolation=cv2.INTER_AREA).astype(np.int16)
            diffs2.append((int(b["pair_seq"]), float(np.abs(sb - sa).mean())))
        if diffs2:
            w = max(diffs2, key=lambda r: r[1])
            med = sorted(d for _, d in diffs2)[len(diffs2) // 2]
            out.append(Item("pairdiff_" + s, INFO, "%s 侧相邻对全图平均绝对差" % s,
                            "中位 %.2f / 最大 %.2f（P%04d）" % (med, w[1], w[0]),
                            "待定", "待定：需 %d 对样本后定" % PENDING_N,
                            note="只做全图降采样后的灰度差，不做任何结构分析"))
    return out


# ============================================================ 5 参数稳定性

def check_params(session: Dict[str, Any], metas: List[Dict[str, Any]],
                 sides: List[str]) -> List[Item]:
    out: List[Item] = []
    for key, label in (("exposure_raw", "曝光"), ("gain_raw", "增益"), ("wb_raw", "白平衡")):
        per_side_vals: Dict[str, set] = {s: set() for s in sides}
        got = 0
        for m in metas:
            v = m.get(key)
            if v is None:
                continue
            got += 1
            if m["side"] in per_side_vals:
                per_side_vals[m["side"]].add(round(float(v), 3))
        if got == 0:
            out.append(Item("param_" + key, WARN, "%s 回读" % label, "全部为 None",
                            "每个会话至少 1 个有效值", "定义式",
                            note="字段存在但取不到值：本机型在 DirectShow 下没有回读通道，"
                                 "这一项判不了稳定性，不能当成'稳定'"))
        else:
            changed = {s: sorted(v) for s, v in per_side_vals.items() if len(v) > 1}
            out.append(Item("param_" + key, MUST if changed else INFO,
                            "%s 会话内是否变化" % label,
                            "变化：%s" % (changed or "无"), "1 个取值",
                            "定义式",
                            note="会话内变过 = 这批图的噪声模型不一致" if changed else "",
                            offenders=sorted(changed)))
    return out


# ============================================================ 6 时间与节奏

def check_timing(metas: List[Dict[str, Any]], sides: List[str]) -> List[Item]:
    out: List[Item] = []
    by_pair: Dict[int, Dict[str, Dict[str, Any]]] = {}
    for m in metas:
        by_pair.setdefault(int(m["pair_seq"]), {})[m["side"]] = m
    seqs = sorted(by_pair)

    # 相邻对间隔：用触发时刻（单调钟）算，不用墙上钟
    gaps = []
    for a, b in zip(seqs, seqs[1:]):
        ta = by_pair[a].get(sides[0], {}).get("t_trigger_mono_ns")
        tb = by_pair[b].get(sides[0], {}).get("t_trigger_mono_ns")
        if ta is not None and tb is not None and tb > ta:
            gaps.append((b, (tb - ta) / 1e6))
    if gaps:
        g = sorted(v for _, v in gaps)
        out.append(Item("interval", INFO, "相邻对触发间隔（ms）",
                        "中位 %.0f / 最小 %.0f / 最大 %.0f"
                        % (g[len(g) // 2], g[0], g[-1]), "待定", "待定",
                        note="间隔过短（< %.0f ms）说明上一次还没落到盘上就拍了下一对"
                             % WRITE_SLOW_MS))

    # 分阶段耗时：grab->retrieve 是解码，retrieve->write 是编码+落盘
    dec, wr, cyc = [], [], []
    for p, d in by_pair.items():
        for s in sides:
            m = d.get(s)
            if not m:
                continue
            tg = m.get("t_grab_done_mono_ns")
            tr = m.get("t_retrieve_done_mono_ns")
            tw = m.get("t_write_done_mono_ns")
            if tg is not None and tr is not None:
                dec.append((p, s, (tr - tg) / 1e6))
            if tr is not None and tw is not None:
                wr.append((p, s, (tw - tr) / 1e6))
        tt = d.get(sides[0], {}).get("t_trigger_mono_ns")
        tp = d.get(sides[0], {}).get("t_pair_ready_mono_ns")
        if tt is not None and tp is not None:
            cyc.append((p, (tp - tt) / 1e6))

    if dec:
        w = max(dec, key=lambda r: r[2])
        out.append(Item("t_decode", INFO, "grab→retrieve（解码）ms",
                        "中位 %.0f / 最大 %.0f（P%04d/%s）"
                        % (sorted(r[2] for r in dec)[len(dec) // 2], w[2], w[0], w[1]),
                        "待定", "待定"))
    if wr:
        w = max(wr, key=lambda r: r[2])
        slow = ["P%04d/%s" % (p, s) for p, s, v in wr if v > WRITE_SLOW_MS]
        out.append(Item("t_write", WARN, "retrieve→写盘 ms",
                        "中位 %.0f / 最大 %.0f（P%04d/%s）；超一个帧周期 %d 个"
                        % (sorted(r[2] for r in wr)[len(wr) // 2], w[2], w[0], w[1], len(slow)),
                        "<= %.0f ms（一个帧周期）" % WRITE_SLOW_MS, "推算 1/fps",
                        note="这一项大而同步差正常，就是'落盘过慢'，跟 USB 和手都没关系",
                        offenders=slow))
    if cyc:
        g = sorted(v for _, v in cyc)
        out.append(Item("cycle", INFO, "单对触发→落盘完成 ms",
                        "中位 %.0f / 最大 %.0f" % (g[len(g) // 2], g[-1]),
                        "待定", "待定",
                        note="这个数决定自动连拍最高能多快；它不进入本对的同步差"))
    return out


# ============================================================ 判定

def classify_sync(offenders: List[int], metas: List[Dict[str, Any]]) -> Tuple[str, str]:
    """同步差超限到底是"偶发抖动"还是"持续饱和"——这决定补拍还是整批重采。

    判据只有三条且可算：最长连续片长、是否固定落在同一路、超限占比。
    不做模糊判断：三条都不命中就按离散处理（补拍），命中任一条就整批重采。
    """
    seq = sorted(int(x) for x in offenders)
    if not seq:
        return "无", ""
    runs, cur = [], [seq[0]]
    for a, b in zip(seq, seq[1:]):
        if b == a + 1:
            cur.append(b)
        else:
            runs.append(cur)
            cur = [b]
    runs.append(cur)
    longest = max(len(r) for r in runs)

    # 注意：sync_delta_ms 对同一对的两行是同一个值，它不带"哪一路慢"的方向。
    # 方向只能从每行自己的 t_grab_done_mono_ns 读——这是本脚本唯一依赖该字段的地方。
    grab: Dict[int, Dict[str, int]] = {}
    for m in metas:
        if m.get("t_grab_done_mono_ns") is not None:
            grab.setdefault(int(m["pair_seq"]), {})[m["side"]] = int(m["t_grab_done_mono_ns"])
    n_pairs = len(grab) or len({int(m["pair_seq"]) for m in metas})
    lag = set()
    for pseq in seq:
        d = grab.get(pseq, {})
        if len(d) >= 2:
            lag.add(max(d, key=d.get))
    frac = len(seq) / max(1, n_pairs)

    # 少样本时"补拍"没有意义：整场不到 20 对，去掉几对就凑不够标定用量
    if n_pairs < 20:
        return "样本太少", "整场只有 %d 对，去掉超限对后不足以支撑标定，直接重采" % n_pairs
    if longest >= 3:
        return "成片", "超限连成 %d 对一片 —— 那是带宽/控制器饱和，补拍会再犯" % longest
    if len(lag) == 1 and len(seq) >= 2:
        return "偏向一路", "超限全部落在 %s 侧 —— 这一路稳定偏慢，是设备问题不是偶发" % next(iter(lag))
    if frac > 0.10:
        return "大面积", "超限占 %.0f%%，补拍成本已高于重采" % (frac * 100)
    return "离散", "超限是离散点（最长连续 %d 对），可以只补拍这几对" % longest


def decide(items: List[Item], deep: bool, metas: List[Dict[str, Any]]) -> Verdict:
    must_fail = [i for i in items if i.level == MUST and _fails(i)]
    if must_fail:
        keys = {i.key for i in must_fail}
        if keys <= {"sync_all"}:
            sync_item = [i for i in must_fail if i.key == "sync_all"][0]
            patch = sorted(int(x) for x in sync_item.offenders)
            kind, why = classify_sync(patch, metas)
            if kind == "离散":
                return Verdict("补拍", "补拍",
                               ["同步差超判废线但属离散点：" + why,
                                "需要补拍的 pair_seq：%s" % ", ".join("P%04d" % x for x in patch)],
                               patch)
            return Verdict("重采", "重采",
                           ["同步差超限，判定为 %s：%s" % (kind, why),
                            "只补拍超限对会再次出现同样问题"], patch)
        return Verdict("重采", "重采", ["必须通过项不达标：" + "；".join(i.title for i in must_fail)], [])

    warns = [i for i in items if i.level == WARN and _fails(i)]
    if warns:
        return Verdict("补拍", "补拍",
                       ["必须通过项全达标，但警告项越界：" + "；".join(i.title for i in warns),
                        "这些对可以进标定，但要在标定日志里标注、优先剔除"], [])
    tail = [] if deep else ["（未跑 --deep，饱和/欠曝比例未参与判定，这一项现在没有数值）"]
    return Verdict("放行", "放行", tail, [])


def _fails(i: Item) -> bool:
    if isinstance(i.threshold, str) and i.threshold.startswith("待定"):
        return False
    if i.key in ("seq_gap", "pair_paired", "dup", "zero", "decode", "shape", "orphan",
                 "size", "sha", "sync_consistent"):
        return bool(i.offenders) or (isinstance(i.value, int) and i.value > 0)
    if i.key == "luma_floor":
        return bool(i.offenders)
    if i.key == "sync_all":
        return bool(i.offenders)
    if i.key == "sync_p95":
        try:
            return float(i.value) > float(i.threshold)
        except (TypeError, ValueError):
            return False
    if i.key == "luma_diff":
        return bool(i.offenders)
    if i.key == "t_write":
        return bool(i.offenders)
    if i.key.startswith("param_"):
        return bool(i.offenders)
    return False


# ============================================================ 报告

def render(session_dir: Path, session: Dict[str, Any], items: List[Item],
           verdict: Verdict, deep: bool) -> str:
    sid = session.get("session_id") or session_dir.name
    cap = session.get("capture", {})
    L: List[str] = []
    L.append("# 采集数据体检报告")
    L.append("")
    L.append("会话：%s" % sid)
    L.append("路径：%s" % session_dir)
    L.append("生成：%s（只读体检，未修改任何采集数据）" % time.strftime("%Y-%m-%d %H:%M:%S"))
    L.append("")
    L.append("## 1 结论")
    L.append("")
    L.append("**%s**" % verdict.level)
    L.append("")
    if verdict.reasons:
        for r in verdict.reasons:
            L.append("- %s" % r)
    else:
        L.append("- 必须通过项全部达标，警告项无越界。")
    if verdict.patch_pairs:
        L.append("- 需要补拍的 pair_seq：%s" % ", ".join("P%04d" % p for p in verdict.patch_pairs))
    L.append("")
    b = sync_budget_derive()
    L.append("判据基准：1 mm 精度预算，同步项只准占 %.0f%%（%.2f mm）；" % (SYNC_SHARE * 100, b["budget_mm"]))
    L.append("物距按设计区间 %.0f–%.0f mm 推算，GSD %.1f–%.1f µm/px，"
             % (WD_RANGE_MM[0], WD_RANGE_MM[1], b["gsd_near"], b["gsd_far"]))
    L.append("因此 %.1f ms 的同步差对应残余蠕动 %.0f mm/s。"
             % (SYNC_BUDGET_MS, b["creep_mm_s"]))
    L.append("")
    L.append("## 2 逐项判据")
    L.append("")
    L.append("| 级别 | 判据 | 实测 | 阈值 | 阈值来源 | 说明 |")
    L.append("|---|---|---|---|---|---|")
    for it in items:
        L.append("| %s | %s | %s | %s | %s | %s |"
                 % (it.level, it.title, _fmt(it.value), _fmt(it.threshold),
                    it.source, it.note.replace("|", "/")))
    L.append("")
    off = [it for it in items if it.offenders]
    L.append("## 3 异常清单")
    L.append("")
    if off:
        for it in off:
            L.append("- %s：%s" % (it.title, ", ".join(str(x) for x in it.offenders[:40])))
    else:
        L.append("- 无。")
    L.append("")
    L.append("## 4 判定口径")
    L.append("")
    L.append("- 必须通过项任一不达标：整批重采（除纯同步差超限，见下）。")
    L.append("- 只有同步差超限、且超限对是离散点、占比 <= 10%、且不是固定在同一路：")
    L.append("  只补拍这些 pair_seq，已达标的不动。")
    L.append("- 同步差超限成片出现（连续 >= 3 对）或固定在同一路：整批重采，")
    L.append("  因为那是带宽/控制器饱和，不是偶发抖动，补拍也会再犯。")
    L.append("- 警告项越界但必须通过项全达标：放行，但把越界项写进采集日志，")
    L.append("  标定时优先剔除对应的对。")
    L.append("- 标「待定」的项一律不参与判定，只记数值，等样本够了再定阈值。")
    L.append("")
    L.append("## 5 本次未判定项")
    L.append("")
    for it in items:
        if isinstance(it.threshold, str) and it.threshold.startswith("待定"):
            L.append("- %s：%s（需 %d 对样本后由分布定阈值）" % (it.title, _fmt(it.value), PENDING_N))
    if not deep:
        L.append("- 饱和/欠曝比例、相邻对差异：本次未跑 --deep，这三项没有数值。")
    L.append("")
    return "\n".join(L)


def _fmt(v: Any) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        return ("%.3f" % v).rstrip("0").rstrip(".")
    return str(v)


# ============================================================ main

def main() -> int:
    ap = argparse.ArgumentParser(description="采集数据体检与放行判定（只读）")
    ap.add_argument("--session", required=True, help="会话目录")
    ap.add_argument("--deep", action="store_true", help="额外读图算饱和/欠曝/相邻对差异")
    ap.add_argument("--out", default=None, help="报告目录，默认 ./qc_reports")
    ap.add_argument("--no-write", action="store_true", help="只打印，不落报告")
    args = ap.parse_args()

    session_dir = Path(args.session).resolve()
    if not session_dir.is_dir():
        print("不是目录：%s" % session_dir)
        return EXIT_UNREADABLE
    try:
        session = load_session(session_dir)
        metas = load_manifest(session_dir)
    except (FileNotFoundError, ValueError) as e:
        print("读不了这场会话：%s" % e)
        return EXIT_UNREADABLE
    if not metas:
        print("manifest.jsonl 里没有任何记录，无法判定。")
        return EXIT_UNREADABLE

    sides = list(session.get("capture", {}).get("sides") or sorted({m["side"] for m in metas}))

    items: List[Item] = []
    items += check_completeness(metas, session_dir, sides)
    items += check_sync(metas)
    items += check_images(metas, session_dir, sides, args.deep)
    items += check_params(session, metas, sides)
    items += check_timing(metas, sides)
    verdict = decide(items, args.deep, metas)

    report = render(session_dir, session, items, verdict, args.deep)
    print(report)

    if not args.no_write:
        out_dir = Path(args.out).resolve() if args.out else (Path.cwd() / "qc_reports").resolve()
        # 只读铁律的硬保险：报告绝不能落进会话目录
        try:
            out_dir.relative_to(session_dir)
            print("拒绝：报告目录在会话目录内（会话目录必须保持只读）。")
            return EXIT_UNREADABLE
        except ValueError:
            pass
        out_dir.mkdir(parents=True, exist_ok=True)
        p = out_dir / ("%s_qc.md" % (session.get("session_id") or session_dir.name))
        p.write_text(report, encoding="utf-8")
        print("报告已写入会话目录之外：%s" % p)

    return {"放行": EXIT_OK, "补拍": EXIT_PATCH, "重采": EXIT_REDO}.get(verdict.level, EXIT_REDO)


if __name__ == "__main__":
    sys.exit(main())
