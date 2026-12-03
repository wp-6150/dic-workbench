"""F7 报告：summary.json（机器读）+ report.md（人读）。

report.md 的第一屏必须能回答「几帧有效、量程多大、抖动多少、敢不敢用」。
"""

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import __version__
from .config import config_sha256, flat_scalars


def _stats(values):
    if not values:
        return {"n": 0}
    a = np.asarray(values, dtype=np.float64)
    return {
        "n": int(a.size),
        "min": float(a.min()), "max": float(a.max()),
        "median": float(np.median(a)),
        "mean": float(a.mean()),
        "std": float(a.std(ddof=0)),
        "p95": float(np.percentile(np.abs(a), 95)),
    }


def _rms_jitter(rows, axis):
    """段内逐帧差分 RMS/√2：白噪声下等于单点抖动的标准差。同时给出未除 √2 的位移 RMS。"""
    seg = {}
    for r in rows:
        if getattr(r, axis) is None:
            continue
        seg.setdefault(r.segment_id, []).append(getattr(r, axis))
    diffs = []
    for sid, vals in seg.items():
        if len(vals) >= 2:
            diffs.extend(np.diff(np.asarray(vals, dtype=np.float64)).tolist())
    if not diffs:
        return {"n": 0, "rms_step": None, "rms_jitter": None}
    step = float(np.sqrt(np.mean(np.square(diffs))))
    return {"n": len(diffs), "rms_step": step, "rms_jitter": step / math.sqrt(2.0)}


def build_summary(rows, inv, calib, model, cfg, run_dir, pair_order, cam_of, elapsed, vel):
    valid = [r for r in rows if r.X_m is not None]
    status_counts = {}
    for r in rows:
        status_counts[r.status_str] = status_counts.get(r.status_str, 0) + 1

    epi = [r.epi_err_px for r in valid if r.epi_err_px is not None]
    rep_l = [r.reproj.get("L") for r in valid if r.reproj.get("L") is not None]
    rep_r = [r.reproj.get("R") for r in valid if r.reproj.get("R") is not None]
    disp = [r.disp_px for r in valid if r.disp_px is not None]
    conf = [c for r in valid for c in (r.conf or {}).values()]

    ranges = {}
    for axis in ("X_m", "Y_m", "Z_m"):
        vals = [getattr(r, axis) for r in valid]
        ranges[axis] = _stats(vals)
    jitter = {a: _rms_jitter(rows, a) for a in ("X_m", "Y_m", "Z_m")}

    # 几何自洽性阈值取自配置，报告里逐条注明
    max_epi = float(cfg["stereo"]["max_epi_err_px"])
    med_epi = float(np.median(epi)) if epi else None

    reasons = []
    if calib.kind == "synthetic":
        reasons.append("SYNTHETIC_CALIB")
    if not valid:
        reasons.append("NO_VALID_POINT")
    if med_epi is not None and med_epi > max_epi:
        reasons.append("EPI_MEDIAN_OVER_LIMIT")
    n_out = status_counts.get("OUT_OF_RANGE", 0)
    if n_out and n_out >= max(1, len(rows) // 2):
        reasons.append("MOSTLY_OUT_OF_RANGE")
    if valid and len(valid) < math.ceil(len(rows) / 2):
        reasons.append("VALID_RATIO_LOW")

    if calib.kind == "synthetic":
        verdict = "no"
        sentence = "不可用于论文：标定参数是合成占位值，只验证了链路连通性。"
    elif not valid:
        verdict = "no"
        sentence = "不可用：没有任何一帧产出三维点，先按状态码逐条排查。"
    elif med_epi is not None and med_epi > max_epi:
        verdict = "no"
        sentence = (f"不可用：极线残差中位数 {med_epi:.3f} px 超过 {max_epi:.1f} px，"
                    "左右配对或标定参数不自洽。")
    elif reasons:
        verdict = "conditional"
        sentence = "有条件可用：存在质量类问题，下游需按状态码过滤，且三维精度尚未用真值验证。"
    else:
        verdict = "conditional"
        sentence = ("链路自洽，可用作后续验收的基线；但三维绝对精度仍只认已知位移法（V4），"
                    "重投影残差不能替代。")

    return {
        "tool": {"name": "traj_estimate", "version": __version__, "schema": "traj-estimate/1"},
        "generated_at": datetime.now(tz=timezone.utc).astimezone().isoformat(timespec="seconds"),
        "elapsed_s": round(float(elapsed), 3),
        "input": {
            "run_dir": str(run_dir),
            "session_id": inv.session_id,
            "pairs_expected": inv.expected_pairs,
            "pairs_actual": inv.actual_pairs,
            "missing_seqs": inv.missing_seqs,
            "missing_sides": inv.missing_sides,
            "hash_mismatches": inv.hash_mismatches,
            "trigger_mismatches": inv.trigger_mismatches,
            "extra_files": len(inv.extra_files),
            "manifest_sha256": inv.manifest_sha256,
            "manifest_records": inv.manifest_count,
            "image_size": [inv.width, inv.height],
            "time_span_s": round(inv.time_span_s, 6),
            "first_frame_iso": rows[0].t_wall_iso if rows else "",
            "clock_drift_ns": (inv.session.get("clock") or {}).get("drift_ns"),
            "session_probe_problems": (inv.session.get("probe_problems") or []),
        },
        "calibration": calib.as_report(),
        "stereo_model": {
            "baseline_rect_m": model.baseline_rect,
            "P1": model.P1.tolist(),
            "P2": model.P2.tolist(),
            "roi1": list(model.roi1) if model.roi1 is not None else None,
            "coordinate_frame": "rectified camera1 (X right, Y down, Z forward)",
            "camera_of_folder": cam_of,
            "pair_order": pair_order,
        },
        "params": flat_scalars(cfg),
        "params_sha256": config_sha256(cfg),
        "result": {
            "frames": len(rows),
            "valid_frames": len(valid),
            "segment_count": len({r.segment_id for r in rows}),
            "status_counts": status_counts,
            "x_range_m": [ranges["X_m"].get("min"), ranges["X_m"].get("max")],
            "y_range_m": [ranges["Y_m"].get("min"), ranges["Y_m"].get("max")],
            "z_range_m": [ranges["Z_m"].get("min"), ranges["Z_m"].get("max")],
            "axis_stats": ranges,
            "jitter": jitter,
            "disp_px": _stats(disp),
            "epi_err_px": _stats(epi),
            "reproj_L_px": _stats(rep_l),
            "reproj_R_px": _stats(rep_r),
            "conf": _stats(conf),
            "velocity_rows": len(vel),
            "velocity_meaningful": sum(1 for v in vel if v["vel_status"] == "OK"),
        },
        "verdict": {"usable": verdict, "sentence": sentence, "reasons": reasons},
        "notes": inv.notes,
    }


def _f(v, nd=4):
    if v is None:
        return "—"
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return "—"
    return f"{v:.{nd}f}"


def write_report(path, s, rows, cfg, calib, inv):
    r = s["result"]
    lines = []
    A = lines.append

    A(f"# 轨迹估计报告 · {s['input']['session_id']}")
    A("")
    A(f"> 工具 traj_estimate {s['tool']['version']}  ·  生成于 {s['generated_at']}  ·  "
      f"耗时 {s['elapsed_s']} s")
    A("")

    # ---------------- 第一屏 ----------------
    badge = {"yes": "可用", "conditional": "有条件可用", "no": "不可用"}[s["verdict"]["usable"]]
    A(f"## 0. 判读结论：**{badge}**")
    A("")
    A(s["verdict"]["sentence"])
    A("")
    if s["verdict"]["reasons"]:
        A("原因码：" + "、".join(f"`{c}`" for c in s["verdict"]["reasons"]))
        A("")
    A("| 指标 | 值 |")
    A("| --- | --- |")
    A(f"| 有效帧 / 总帧 | {r['valid_frames']} / {r['frames']} |")
    A(f"| 时间跨度 | {s['input']['time_span_s']:.3f} s（{r['segment_count']} 段） |")
    xr, yr, zr = r["x_range_m"], r["y_range_m"], r["z_range_m"]
    A(f"| X 量程 | {_f(xr[0], 4)} … {_f(xr[1], 4)} m（跨度 {_f((xr[1]-xr[0]) if None not in xr else None, 4)} m） |")
    A(f"| Y 量程 | {_f(yr[0], 4)} … {_f(yr[1], 4)} m（跨度 {_f((yr[1]-yr[0]) if None not in yr else None, 4)} m） |")
    A(f"| Z 量程 | {_f(zr[0], 4)} … {_f(zr[1], 4)} m（跨度 {_f((zr[1]-zr[0]) if None not in zr else None, 4)} m） |")
    j = r["jitter"]
    A(f"| 逐轴抖动（段内差分 RMS/√2） | X {_f(j['X_m']['rms_jitter'], 6)} / "
      f"Y {_f(j['Y_m']['rms_jitter'], 6)} / Z {_f(j['Z_m']['rms_jitter'], 6)} m |")
    A(f"| 极线残差 中位/95分位 | {_f(r['epi_err_px'].get('median'), 3)} / "
      f"{_f(r['epi_err_px'].get('p95'), 3)} px |")
    A(f"| 重投影残差 中位（左/右） | {_f(r['reproj_L_px'].get('median'), 3)} / "
      f"{_f(r['reproj_R_px'].get('median'), 3)} px |")
    A(f"| 视差 中位（最小…最大） | {_f(r['disp_px'].get('median'), 2)} px"
      f"（{_f(r['disp_px'].get('min'), 2)} … {_f(r['disp_px'].get('max'), 2)}） |")
    A("")
    A("> 抖动列是「段内相邻帧差分的 RMS 除以 √2」，对静态数据即单点重复性；"
      "本批数据目标在移动，这一列包含真实运动，不可直接当静态重复性读。")
    A("")

    # ---------------- 输入指纹 ----------------
    i = s["input"]
    A("## 1. 输入指纹")
    A("")
    A(f"- run 目录：`{i['run_dir']}`")
    A(f"- 期望 / 实际图像对：{i['pairs_expected']} / {i['pairs_actual']}")
    A(f"- 缺号清单：{i['missing_seqs'] or '无'}")
    A(f"- manifest sha256：`{i['manifest_sha256'][:16]}…`（{i['manifest_records']} 条记录）")
    A(f"- 图像分辨率：{i['image_size'][0]}×{i['image_size'][1]}")
    A(f"- 首帧墙钟时间（仅供人读）：{i['first_frame_iso']}")
    A(f"- 会话时钟漂移：{i['clock_drift_ns']} ns")
    if i["trigger_mismatches"]:
        A(f"- 左右触发时刻不等的帧：{len(i['trigger_mismatches'])} 个")
    if i["missing_sides"]:
        A(f"- 缺侧记录：{json.dumps(i['missing_sides'], ensure_ascii=False)}")
    if i["extra_files"]:
        A(f"- 未被 manifest 登记的图像：{i['extra_files']} 个（已忽略）")
    for n in s["notes"]:
        A(f"- 备注：{n}")
    A("")

    # ---------------- 标定 ----------------
    c = s["calibration"]
    A("## 2. 标定与坐标系")
    A("")
    A(f"- 标定文件：`{c['path']}`")
    A(f"- sha256：`{c['sha256'][:16]}…`")
    A(f"- 格式：{c['format']}；标记类型：**{c['kind']}**")
    ud = c["unit_decision"]
    A(f"- 单位判定：原始 |T| = {ud['raw_norm']:.6f}，阈值 {ud['threshold']}，"
      f"判为 **{ud['decided_unit']}**，缩放 ×{ud['scale_applied']}，基线 {c['baseline_m']*1000:.3f} mm")
    A(f"- T 方向约定：**{c['T_direction']}**（来源：{c['T_direction_source']}）")
    A(f"- 标定 RMS：{_f(c['rms'], 4)} px；标定日期：{c['calib_date'] or '未提供'}")
    A(f"- 输出主坐标系：校正后相机1系（X 右、Y 下、Z 前，右手系）")
    A(f"- 相机1 对应：raw/{'left' if s['stereo_model']['camera_of_folder']['L'] == 1 else 'right'}"
      f"（pair_order={s['stereo_model']['pair_order']}）")
    A("")
    if c["warnings"]:
        A("标定告警：")
        A("")
        for w in c["warnings"]:
            A(f"- {w}")
        A("")

    # ---------------- 参数 ----------------
    A("## 3. 生效参数")
    A("")
    A(f"全部阈值来自 `config_used.json`（sha256 `{s['params_sha256'][:16]}…`），"
      "下表的键名与该文件一一对应。")
    A("")
    A("| 键 | 值 |")
    A("| --- | --- |")
    for k, v in s["params"].items():
        if k.startswith("viz."):
            continue
        A(f"| `{k}` | {json.dumps(v, ensure_ascii=False)} |")
    A("")

    # ---------------- 结果 ----------------
    A("## 4. 状态码统计")
    A("")
    A("| status | 帧数 |")
    A("| --- | --- |")
    for k in sorted(r["status_counts"]):
        A(f"| `{k}` | {r['status_counts'][k]} |")
    A("")
    A("状态码含义：`OK` 无异常；`ONE_SIDE` 只有一路检出，该帧不三角化；`LOST` 两路均未检出；"
      "`EDGE` 目标贴近边界（点位保留但降权）；`EPI_BAD` 极线残差超限（点位保留、置信度打折）；"
      "`INVALID` 视差非正或三角化失败（无 XYZ）；`OUT_OF_RANGE` 深度越界（XYZ 保留）；"
      "`JUMP` 帧间位移超上限；`SYNC_BAD` 左右同步超预算；`ILLUM_MISMATCH` 左右亮度/对比度差异大；"
      "`SYNTHETIC_CALIB` 使用了合成标定。")
    A("")
    A("## 5. 逐帧表")
    A("")
    A("| # | seg | t_rel_s | u_L | v_L | u_R | v_R | disp | X | Y | Z | epi | conf L/R | status |")
    A("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for rec in rows:
        ul = rec.uv_rect.get("L")
        ur = rec.uv_rect.get("R")
        A("| {seq} | {seg} | {t} | {ul} | {vl} | {ur} | {vr} | {d} | {x} | {y} | {z} | {e} | {c} | {s} |".format(
            seq=rec.pair_seq, seg=rec.segment_id, t=_f(rec.t_rel_s, 3),
            ul=_f(ul[0] if ul else None, 2), vl=_f(ul[1] if ul else None, 2),
            ur=_f(ur[0] if ur else None, 2), vr=_f(ur[1] if ur else None, 2),
            d=_f(rec.disp_px, 2), x=_f(rec.X_m, 4), y=_f(rec.Y_m, 4), z=_f(rec.Z_m, 4),
            e=_f(rec.epi_err_px, 2),
            c=f"{_f(rec.conf.get('L'), 2)}/{_f(rec.conf.get('R'), 2)}",
            s=rec.status_str))
    A("")

    # ---------------- 复现 ----------------
    A("## 6. 复现与复核")
    A("")
    A("```")
    A(f"py -3.11 traj_estimate.py --run \"{i['run_dir']}\" --calib \"{c['path']}\" "
      f"--out \"{Path(path).parent}\"")
    A("```")
    A("")
    A("- `trajectory.csv`：逐帧轨迹主交付，空字符串表示该帧无有效值（不是 0）。")
    A("- `velocity.csv`：差分速度，`vel_status=NOT_MEANINGFUL` 的行不给数值。")
    A("- `config_used.json`：本次实际生效的全部参数快照。")
    A("- `summary.json`：与本报文同源的机器可读摘要。")
    A("")
    A("图上坐标单位均为米，文字为 ASCII（OpenCV 字体不含中文）。")

    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return path
