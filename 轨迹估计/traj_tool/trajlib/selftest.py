"""自检：不依赖外部标定文件的数学闭环 + 真实图像上的检测器精度复核。

这不是「跑通了」的证明，每条都落成数字：
  S1 三角化闭环误差（合成双目，已知三维点 → 投影 → 三角化 → 回比）
  S2 亚像素定位精度（真实标记，已知亚像素平移回收，RMS / 最大误差）
  S3 单帧检测耗时（2592×1944）
  S4 门禁：缺标定 / 分辨率不符 / 空目录 / 只有一对
  S5 可复现：两次运行 trajectory.csv 逐字节一致
  S6 视差符号守卫：故意用错误的左右顺序，必须报错而不是输出负深度

合成标定只在本模块的临时目录里生成，标记为 synthetic，绝不写进交付目录。
"""

import json
import math
import os
import shutil
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

from .config import load_config
from .detect import build_detector
from .errors import TrajError
from .imageio import read_bgr, to_gray

EXIT_SELFTEST = 7


def _synthetic_calib(path, width, height, baseline_mm=90.0, focal_px=11364.0):
    """构造一个明确的合成双目：相机2 在相机1右侧 baseline_mm。"""
    cx, cy = width / 2.0, height / 2.0
    K = np.array([[focal_px, 0, cx], [0, focal_px, cy], [0, 0, 1]], dtype=np.float64)
    D = np.zeros((1, 5), dtype=np.float64)
    R = np.eye(3, dtype=np.float64)
    T = np.array([-baseline_mm / 1000.0, 0.0, 0.0], dtype=np.float64)
    fs = cv2.FileStorage(str(path), cv2.FILE_STORAGE_WRITE)
    fs.write("image_width", int(width))
    fs.write("image_height", int(height))
    fs.write("K1", K)
    fs.write("D1", D)
    fs.write("K2", K)
    fs.write("D2", D)
    fs.write("R", R)
    fs.write("T", T.reshape(3, 1))
    fs.write("baseline_mm", float(baseline_mm))
    fs.write("rms", 0.0)
    fs.write("calib_kind", "synthetic")
    fs.write("T_direction", "cam1_to_cam2")
    fs.write("calib_date", "synthetic-selftest")
    fs.release()
    return path


def test_triangulation(cfg, tmp):
    """S1：已知三维点 → 双目投影 → 三角化，闭环误差应到 1e-9 m 量级。"""
    from .calib import load_calib
    from .geometry import StereoModel

    w, h = 2592, 1944
    p = _synthetic_calib(tmp / "s1.yml", w, h, baseline_mm=90.0, focal_px=11364.0)
    calib = load_calib(p, w, h, allow_synthetic=True)
    model = StereoModel(calib, 1.0)  # alpha=1 保留全部像素

    pts = np.array([[0.0, 0.0, 1.2], [0.05, -0.03, 1.8], [-0.08, 0.04, 2.4],
                    [0.12, 0.10, 0.9], [-0.15, -0.12, 2.9]], dtype=np.float64)
    uv1 = model.reproject(pts, which=1)
    uv2 = model.reproject(pts, which=2)
    X = model.triangulate(uv1, uv2)
    err = np.linalg.norm(X - pts, axis=1)
    return {
        "name": "S1 三角化闭环",
        "metric": f"最大误差 {err.max()*1e6:.3f} μm（{len(pts)} 个点）",
        "value": float(err.max()),
        "limit": 1e-6,
        "ok": bool(err.max() < 1e-6),
    }


def test_subpixel(cfg, run_dir, tmp):
    """S2：真实标记做已知亚像素平移，看中心回收误差。"""
    if not run_dir:
        return {"name": "S2 亚像素定位", "metric": "跳过（未给 --run）", "ok": True, "skipped": True}
    inv = _first_pair(run_dir, cfg)
    if inv is None:
        return {"name": "S2 亚像素定位", "metric": "跳过（run 内无可用左图）", "ok": True, "skipped": True}
    gray = to_gray(read_bgr(inv))
    det = build_detector(cfg)
    full = det.detect_full(gray)
    if not full:
        return {"name": "S2 亚像素定位", "metric": "失败：全图搜索未检出目标", "ok": False}
    cx, cy = int(round(full[0].u)), int(round(full[0].v))
    half = 250
    H, W = gray.shape[:2]
    x0, y0 = max(0, cx - half), max(0, cy - half)
    crop = gray[y0:y0 + 2 * half, x0:x0 + 2 * half].copy()
    base_guess = (cx - x0, cy - y0)

    def center(img, guess):
        d = det.detect_local(img, guess, 70.0)
        if not d:
            return None
        return d[0].uv

    base = center(crop, base_guess)
    if base is None:
        return {"name": "S2 亚像素定位", "metric": "失败：局部搜索未检出目标", "ok": False}

    errs = []
    for dx in (-0.4, -0.2, 0.0, 0.2, 0.4):
        for dy in (-0.4, -0.2, 0.0, 0.2, 0.4):
            M = np.float32([[1, 0, dx], [0, 1, dy]])
            sh = cv2.warpAffine(crop, M, (crop.shape[1], crop.shape[0]),
                                flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
            uv = center(sh, base_guess)
            if uv is None:
                errs.append([np.nan, np.nan])
            else:
                errs.append(uv - (base + np.array([dx, dy])))
    E = np.asarray(errs, dtype=np.float64)
    good = ~np.isnan(E[:, 0])
    if not np.any(good):
        return {"name": "S2 亚像素定位", "metric": "失败：全部平移样本未检出", "ok": False}
    rms = float(np.sqrt(np.mean(E[good] ** 2)))
    mx = float(np.nanmax(np.abs(E)))
    limit = 0.10
    return {
        "name": "S2 亚像素定位",
        "metric": f"RMS {rms:.4f} px，最大 {mx:.4f} px（{int(good.sum())} 个平移样本）",
        "value": rms, "limit": limit, "ok": bool(rms <= limit),
    }


def test_speed(cfg, run_dir):
    if not run_dir:
        return {"name": "S3 单帧耗时", "metric": "跳过（未给 --run）", "ok": True, "skipped": True}
    path = _first_pair(run_dir, cfg)
    if path is None:
        return {"name": "S3 单帧耗时", "metric": "跳过（run 内无可用左图）", "ok": True, "skipped": True}
    gray = to_gray(read_bgr(path))
    det = build_detector(cfg)
    times = []
    for _ in range(3):
        t0 = time.perf_counter()
        det.detect_full(gray)
        times.append((time.perf_counter() - t0) * 1000.0)
    med = float(np.median(times))
    limit = 80.0
    return {
        "name": "S3 单帧耗时",
        "metric": f"{med:.1f} ms（{gray.shape[1]}×{gray.shape[0]}，3 次中位）",
        "value": med, "limit": limit, "ok": bool(med <= limit),
    }


def test_gates(cfg, run_dir, tmp):
    """S4/S6：门禁与符号守卫必须给出明确错误码，而不是崩溃或静默输出。"""
    from . import pipeline
    from .errors import CalibError, InputError

    results = []
    w, h = 2592, 1944
    good = _synthetic_calib(tmp / "good.yml", w, h)

    # 缺标定
    try:
        pipeline.run(run_dir, tmp / "not_exist.yml", tmp / "o1", cfg, "LR", None, True, log=lambda *_: None)
        results.append(("S4a 缺标定", False, "未报错"))
    except TrajError as exc:
        results.append(("S4a 缺标定", exc.code == 2, f"退出码 {exc.code}"))

    # 分辨率不符
    bad = tmp / "bad_size.yml"
    c = load_config()
    p = _synthetic_calib(bad, 1280, 960)
    try:
        pipeline.run(run_dir, p, tmp / "o2", cfg, "LR", None, True, log=lambda *_: None)
        results.append(("S4b 分辨率不符", False, "未报错"))
    except TrajError as exc:
        results.append(("S4b 分辨率不符", exc.code == 2, f"退出码 {exc.code}"))

    # 空目录
    empty = tmp / "empty_run"
    empty.mkdir(exist_ok=True)
    try:
        pipeline.run(empty, good, tmp / "o3", cfg, "LR", None, True, log=lambda *_: None)
        results.append(("S4c 空目录", False, "未报错"))
    except TrajError as exc:
        results.append(("S4c 空目录", exc.code == 3, f"退出码 {exc.code}"))

    # 只有一对：应当正常跑完，产出 1 行数据
    try:
        single = _make_single_pair(run_dir, tmp / "single_run", cfg)
        out = pipeline.run(single, good, tmp / "o5", cfg, "RL", None, True, log=lambda *_: None)
        n = len(out["rows"])
        results.append(("S4d 只有一对", n == 1, f"产出 {n} 行"))
    except Exception as exc:  # noqa: BLE001
        results.append(("S4d 只有一对", False, f"{type(exc).__name__}: {exc}"))

    # 视差符号守卫：LR 顺序下视差为负，必须停
    try:
        pipeline.run(run_dir, good, tmp / "o4", cfg, "LR", None, True, log=lambda *_: None)
        results.append(("S6 视差符号守卫", False, "未报错（应当拒绝）"))
    except CalibError as exc:
        results.append(("S6 视差符号守卫", True, "按预期报错：视差 ≤ 0"))
    except TrajError as exc:
        results.append(("S6 视差符号守卫", exc.code == 2, f"退出码 {exc.code}"))

    ok = all(r[1] for r in results)
    detail = "；".join(f"{n}={('通过' if v else '失败')}({m})" for n, v, m in results)
    return {"name": "S4/S6 门禁与守卫", "metric": detail, "ok": ok, "items": results}


def test_reproducible(cfg, run_dir, tmp):
    if not run_dir:
        return {"name": "S5 可复现", "metric": "跳过（未给 --run）", "ok": True, "skipped": True}
    from . import pipeline

    w, h = 2592, 1944
    calib = _synthetic_calib(tmp / "rep.yml", w, h)
    oa = pipeline.run(run_dir, calib, tmp / "rep_a", cfg, "RL", None, True, log=lambda *_: None)
    ob = pipeline.run(run_dir, calib, tmp / "rep_b", cfg, "RL", None, True, log=lambda *_: None)
    a, b = oa["out_dir"], ob["out_dir"]
    ca = (a / "trajectory.csv").read_bytes()
    cb = (b / "trajectory.csv").read_bytes()
    sa = json.loads((a / "summary.json").read_text(encoding="utf-8"))
    sb = json.loads((b / "summary.json").read_text(encoding="utf-8"))
    for s in (sa, sb):
        s.pop("generated_at", None)
        s.pop("elapsed_s", None)
    same_csv = ca == cb
    same_json = json.dumps(sa, sort_keys=True) == json.dumps(sb, sort_keys=True)
    return {
        "name": "S5 可复现",
        "metric": f"trajectory.csv {'逐字节一致' if same_csv else '不一致'}；"
                  f"summary.json {'除时间戳外一致' if same_json else '不一致'}",
        "ok": bool(same_csv and same_json),
    }


def _make_single_pair(run_dir, dst, cfg):
    import shutil
    from pathlib import Path
    src = Path(run_dir)
    dst = Path(dst)
    (dst / "raw" / "left").mkdir(parents=True, exist_ok=True)
    (dst / "raw" / "right").mkdir(parents=True, exist_ok=True)
    lines = []
    with open(src / "manifest.jsonl", "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec.get("pair_seq") != 1:
                continue
            lines.append(line)
            shutil.copy2(src / rec["file"], dst / rec["file"])
    with open(dst / "manifest.jsonl", "w", encoding="utf-8", newline="\n") as f:
        f.writelines(lines)
    sp = src / "session.json"
    if sp.is_file():
        shutil.copy2(sp, dst / "session.json")
    return dst


def _first_pair(run_dir, cfg):
    from .inputs import load_inventory
    try:
        inv = load_inventory(run_dir, cfg)
    except TrajError:
        return None
    for p in inv.pairs:
        s = p.side("L")
        if s is not None and s.exists:
            return s.abs_path
    return None


def run_selftest(run_dir=None, config_path=None):
    cfg = load_config(config_path)
    tmp = Path(tempfile.mkdtemp(prefix="traj_selftest_"))
    try:
        checks = [
            test_triangulation(cfg, tmp),
            test_subpixel(cfg, run_dir, tmp),
            test_speed(cfg, run_dir),
            test_gates(cfg, run_dir, tmp),
            test_reproducible(cfg, run_dir, tmp),
        ]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ok = all(c.get("ok") for c in checks)
    return ok, checks


def render(checks):
    lines = ["自检结果（每项都要看到数字，不看『跑通了』）：", ""]
    for c in checks:
        flag = "通过" if c.get("ok") else "未通过"
        lines.append(f"  [{flag}] {c['name']}: {c['metric']}")
        if "items" in c:
            for name, v, msg in c["items"]:
                lines.append(f"          - {name}: {'通过' if v else '失败'}（{msg}）")
    lines.append("")
    lines.append("总结：" + ("全部通过" if all(c.get('ok') for c in checks) else "存在未通过项，见上"))
    return "\n".join(lines)
