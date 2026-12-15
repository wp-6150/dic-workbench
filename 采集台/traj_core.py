# -*- coding: utf-8 -*-
"""单相机棋盘格角点轨迹追踪（纯算法，不依赖 Flask 路由）。

做法（用户确认过的口径）：
  1. 逐帧用 calib_cli.detect_corners 检出全部内角点（已统一成经典顺序、行优先）。
  2. 以第 0 个成功帧为参考帧，角点编号 i = r*cols + c 对应物点 (c*square_mm, r*square_mm, 0)。
  3. 后续帧在矩形对称的 4 种重排（原序 / 整体倒序 / 上下翻转 / 左右翻转）里选与上一帧同名角点最吻合的一种，
     防检测器把整块板子的角点顺序倒过来（180° 翻转）。
  4. 每帧用该侧内参 K/D 做 solvePnP（物点单位 mm），得到相机系角点坐标 P = R·obj + t；
     像素位移 (Δu,Δv) 由同名角点坐标相减，毫米位移 (ΔX,ΔY,ΔZ) 由 P 相对参考帧相减。

假设与边界（报告里也写明）：
  · 棋盘格是平面刚体：方格边长等于 square_mm（名义值，实物以尺子量为准）。
  · 相邻两帧同名角点的位移中位数不超过 max_jump_px（默认图短边的 35%）就认为是同一块板；超过判该帧不可靠，
    不做特征点/光流配准，所以极快的运动（相邻帧位移超过画面三分之一）请缩短帧间间隔。
  · 平面标定板单帧有两解：用上一帧位姿作初值（连续性）来选解；参考帧取重投影误差最小的 IPPE 解，
    误差打平时取倾角更小的那个（手持拍摄的常态）——这是经验规则，不是物理判据。
  · 检测器把角点顺序整体翻转时，靠第 3 步的 4 种重排消歧；若整块板子真的在相邻帧之间被转了 90° 以外的大角度，
    本算法没有能力区分，会按「与上一帧对不上」把该帧标为失败。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

SIDES = ("L", "R")
SIDE_DIR = {"L": "left", "R": "right"}
SIDE_LABEL = {"L": "左相机", "R": "右相机"}
FLIPS = ("原序", "整体倒序(180°)", "上下翻转", "左右翻转")
MAX_JUMP_FRAC = 0.35          # 同名角点位移中位数的上限 = 图短边 × 这个比例
CALIB_REL = "calib/calibration.json"

_CLI = None


def _cli():
    """复用 process_api 里既有的 calib_cli 加载器（同一条规矩只留一个出处）。"""
    global _CLI
    if _CLI is None:
        import process_api as pa
        _CLI = pa._cli_module()
    return _CLI


def _norm_side(side):
    s = str(side or "").strip()
    if s in ("L", "l", "left", "左"):
        return "L"
    if s in ("R", "r", "right", "右"):
        return "R"
    raise ValueError("相机侧只能是 L（左相机）或 R（右相机），收到：%r" % (side,))


def resolve_session(session):
    """会话名（DATA_RUNS 下的直接子目录）或会话目录（Path / 路径字符串）。"""
    from rt_paths import DATA_RUNS
    if isinstance(session, str):
        s = session.strip()
        if not s:
            raise ValueError("会话名不能为空")
        if ".." in s:
            raise ValueError("会话路径不合法（不允许 ..）：%s" % s)
        if not any(ch in s for ch in "/\\"):
            root = DATA_RUNS.resolve()
            d = (root / s).resolve()
            if d.parent == root and d.is_dir():
                return d
            raise ValueError("会话不存在：%s" % s)
        p = Path(s)
        if p.is_dir():
            return p.resolve()
    elif isinstance(session, os.PathLike):
        p = Path(session)
        if p.is_dir():
            return p.resolve()
    raise ValueError("会话不存在：%s" % (session,))


def load_calib(session_dir):
    """读 <会话>/calib/calibration.json。缺文件/读坏了都抛中文 ValueError。"""
    p = Path(session_dir) / CALIB_REL
    if not p.is_file():
        raise ValueError("这个会话还没标定过（缺 %s），请先到「数据处理」页给这台相机做一次单目标定" % CALIB_REL)
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        raise ValueError("标定结果文件读不出来（%s）：%s" % (p.name, e))
    if not isinstance(j, dict):
        raise ValueError("标定结果文件格式不对（%s 不是 JSON 对象）" % p.name)
    return j


def side_intrinsics(cal, side):
    """取某一侧的内参 {fx,fy,cx,cy,dist,rms_px}；缺这一侧就抛中文 ValueError。"""
    side = _norm_side(side)
    mono = cal.get("mono") if isinstance(cal, dict) else None
    if not isinstance(mono, dict):
        raise ValueError("标定结果里没有单相机内参（mono 字段），请重新做一次相机标定")
    m = mono.get(side)
    if not isinstance(m, dict):
        for k in ((side, "left") if side == "L" else (side, "right")):
            if isinstance(mono.get(k), dict):
                m = mono[k]
                break
    if not isinstance(m, dict):
        raise ValueError("标定结果里没有%s的内参（mono.%s），请先做单目标定" % (SIDE_LABEL[side], side))
    out = {}
    for k in ("fx", "fy", "cx", "cy"):
        try:
            out[k] = float(m[k])
        except (KeyError, TypeError, ValueError):
            raise ValueError("标定结果里%s的内参缺 %s，请重新标定" % (SIDE_LABEL[side], k))
    try:
        dist = [float(x) for x in (m.get("dist") or [])]
    except (TypeError, ValueError):
        raise ValueError("标定结果里%s的畸变系数 dist 读不出来，请重新标定" % SIDE_LABEL[side])
    if len(dist) < 4:
        dist = dist + [0.0] * (5 - len(dist))      # 旧结果只有 k1,k2,p1,p2 时补零，solvePnP 要 4/5 个
    rms = m.get("rms_px")
    out["dist"] = dist
    out["rms_px"] = float(rms) if isinstance(rms, (int, float)) else None
    return out


def board_object_points(cols, rows, square_mm):
    """物点：索引 i = r*cols + c → (c*square_mm, r*square_mm, 0)。与 calib_cli 同一出处。"""
    return _cli().board_object_points(cols, rows, square_mm)


def order_candidates(corners, cols, rows):
    """矩形对称的 4 种重排（rows×cols×2）：原序、整体倒序、上下翻转、左右翻转。"""
    g = np.asarray(corners, dtype=np.float64).reshape(rows, cols, 2)
    return [g, g[::-1, ::-1], g[::-1, :], g[:, ::-1]]


def match_corners(corners, cols, rows, pred, max_jump_px):
    """从 4 种重排里选与 pred（上一帧同名角点位置，N×2）最吻合的一种。

    评分 = 每个同名角点到 pred 的位移取中位数（抗个别角点滑动）。
    返回 (ordered N×2 float32 或 None, 最优位移中位数, 命中的重排下标)。
    最优也超过 max_jump_px 时 ordered 为 None。
    """
    pred = np.asarray(pred, dtype=np.float64).reshape(-1, 2)
    best = None
    for k, g in enumerate(order_candidates(corners, cols, rows)):
        pts = g.reshape(-1, 2)
        score = float(np.median(np.linalg.norm(pts - pred, axis=1)))
        if best is None or score < best[1]:
            best = (pts, score, k)
    if best[1] > float(max_jump_px):
        return None, best[1], best[2]
    return best[0].astype(np.float32), best[1], best[2]


def _pose_candidates(obj, img, K, D, prev):
    """收集候选位姿：IPPE 的全部解 + 无初值迭代解 + 以上一帧为初值的迭代解（后两者只为连续性/兜底）。"""
    cands = []
    try:
        _, rvs, tvs, _ = cv2.solvePnPGeneric(obj, img, K, D, flags=cv2.SOLVEPNP_IPPE)
        rvs = list(rvs) if rvs is not None else []
        tvs = list(tvs) if tvs is not None else []
        for rv, tv in zip(rvs[:4], tvs[:4]):
            cands.append((np.asarray(rv, float).reshape(3, 1), np.asarray(tv, float).reshape(3, 1)))
    except cv2.error:
        pass
    try:
        ok, rv, tv = cv2.solvePnP(obj, img, K, D, flags=cv2.SOLVEPNP_ITERATIVE)
        if ok:
            cands.append((np.asarray(rv, float).reshape(3, 1), np.asarray(tv, float).reshape(3, 1)))
    except cv2.error:
        pass
    if prev is not None:
        try:
            ok, rv, tv = cv2.solvePnP(obj, img, K, D, rvec=prev[0].astype(np.float64).copy(),
                                      tvec=prev[1].astype(np.float64).copy(), useExtrinsicGuess=True,
                                      flags=cv2.SOLVEPNP_ITERATIVE)
            if ok:
                cands.append((np.asarray(rv, float).reshape(3, 1), np.asarray(tv, float).reshape(3, 1)))
        except cv2.error:
            pass
    return cands


def solve_pose(obj, corners, K, D, prev=None):
    """解棋盘格在相机系的位姿 (rvec, tvec) 与重投影 RMS（px）。返回 (rvec, tvec, rms, why)。

    规则：角点必须全在相机前方（Z>0，滤掉镜像假解）；先比重投影 RMS（差 0.05 px 以内算打平）；
    打平时优先离上一帧位姿最近的解（连续性），没有上一帧就取旋转量更小（更接近正对镜头）的解。
    """
    obj32 = np.ascontiguousarray(obj, dtype=np.float32)
    img = np.ascontiguousarray(corners, dtype=np.float32).reshape(-1, 1, 2)
    obj64 = obj32.astype(np.float64)
    pts = corners.reshape(-1, 2).astype(np.float64)
    best = None
    for rv, tv in _pose_candidates(obj32, img, K, D, prev):
        R = cv2.Rodrigues(rv)[0]
        P = obj64 @ R.T + tv.reshape(1, 3)
        if not np.all(np.isfinite(P)) or float(P[:, 2].min()) <= 0.0:
            continue
        proj = cv2.projectPoints(obj32, rv, tv, K, D)[0].reshape(-1, 2).astype(np.float64)
        e = proj - pts
        rms = float(np.sqrt(np.mean(np.sum(e * e, axis=1))))
        tilt = float(np.linalg.norm(rv))
        near = None
        if prev is not None:
            near = float(np.linalg.norm(rv - prev[0])) * 50.0 + float(np.linalg.norm(tv - prev[1]))
        if best is None or rms < best["rms"] - 0.05:
            best = {"rms": rms, "rv": rv, "tv": tv, "tilt": tilt, "near": near}
        elif abs(rms - best["rms"]) <= 0.05:
            if near is not None and best["near"] is not None:
                better = near < best["near"] - 1e-6
            else:
                better = tilt < best["tilt"] - 1e-6
            if better:
                best = {"rms": rms, "rv": rv, "tv": tv, "tilt": tilt, "near": near}
    if best is None:
        return None, None, None, "位姿解不出来（角点不在相机前方，可能整块板反了或识别错误）"
    return best["rv"], best["tv"], best["rms"], None


def _round(a, nd):
    return np.round(np.asarray(a, dtype=np.float64), nd).tolist()


def run_tracking(session, side, cols, rows, square_mm, calib=None, max_frames=None, progress=None,
                 calib_from_other=False):
    """单相机棋盘格角点轨迹追踪。

    参数：
      session   会话名（DATA_RUNS 下的直接子目录名）或会话目录（Path/路径字符串）。
      side      "L"（raw/left）或 "R"（raw/right）。
      cols/rows 内角点列数/行数（不是方格数）。
      square_mm 棋盘格方格边长（毫米）。
      calib     已读好的 calibration.json 字典；None 时从 <会话>/calib/calibration.json 读。
      max_frames 只处理前 N 帧（None = 全部）。
      progress  可选回调 progress(done, total, filename)。

    返回 dict（纯 Python 类型，可直接 jsonify）：
      {ok, session, side, cols, rows, square_mm, n_corners, n_frames, n_ok, reference_index,
       calib:{side,fx,fy,cx,cy,dist,rms_px,source},
       frames:[{index(从 0 起), file(相对会话目录，如 raw/left/P0001.png), ok, why?,
                method?(SB/classic), flip?(命中的重排名), corners[[u,v]...], disp_px[[du,dv]...],
                coords_mm[[X,Y,Z]...], disp_mm[[dX,dY,dZ]...], reproj_rms_px}]}
      失败帧保留条目（ok=false、why 说明原因，其余数组为空）；全部帧失败才抛 ValueError。
    """
    d = resolve_session(session)
    side = _norm_side(side)
    try:
        cols, rows = int(cols), int(rows)
    except (TypeError, ValueError):
        raise ValueError("棋盘格列数/行数必须是整数（填内角点个数，不是方格数）")
    if cols < 2 or rows < 2:
        raise ValueError("棋盘格内角点列数和行数都至少是 2（收到 %d 列 × %d 行）；这里填的是内角点，不是方格数" % (cols, rows))
    if cols * rows < 4:
        raise ValueError("内角点太少（%d 个），至少 2×2 才解得定位姿" % (cols * rows))
    try:
        square_mm = float(square_mm)
        if not np.isfinite(square_mm):
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("方格边长必须是数字（单位毫米）")
    if square_mm <= 0:
        raise ValueError("方格边长必须大于 0 毫米（收到 %s）" % square_mm)
    if max_frames is not None:
        if isinstance(max_frames, bool) or not isinstance(max_frames, int) or max_frames < 1:
            raise ValueError("最多帧数必须是 1 以上的整数（收到 %r）" % (max_frames,))
    cal = load_calib(d) if calib is None else calib
    intr = side_intrinsics(cal, side)
    K = np.array([[intr["fx"], 0.0, intr["cx"]], [0.0, intr["fy"], intr["cy"]], [0.0, 0.0, 1.0]], dtype=np.float64)
    D = np.array(intr["dist"], dtype=np.float64).reshape(-1, 1)
    cli = _cli()
    rel_dir = "raw/" + SIDE_DIR[side]
    folder = d / "raw" / SIDE_DIR[side]
    paths = cli.list_images(str(folder))
    if not paths:
        raise ValueError("这个会话没有%s照片（%s 里是空的），请先拍照采集" % (SIDE_LABEL[side], rel_dir))
    if max_frames is not None:
        paths = paths[:max_frames]
    obj = cli.board_object_points(cols, rows, square_mm)
    n = cols * rows
    total = len(paths)
    frames, poses = [], []
    prev_pose = None        # (rvec, tvec) 上一个成功帧的位姿
    prev_corners = None     # 上一个成功帧的角点（float64 N×2）
    prev2_corners = None    # 上上一个成功帧的角点（只在连续帧时用于速度预测）
    prev_index = -99
    for idx, path in enumerate(paths):
        fpath = Path(path)
        item = {"index": idx, "file": "%s/%s" % (rel_dir, fpath.name), "ok": False,
                "corners": [], "disp_px": [], "coords_mm": [], "disp_mm": [], "reproj_rms_px": None}
        frames.append(item)
        gray = cli.imread_gray(str(fpath)) if fpath.is_file() else None
        if gray is None:
            item["why"] = "图片读不出来（文件损坏或格式不支持）"
        else:
            csz = cal.get("image_size") if (calib_from_other and isinstance(cal, dict)) else None
            if isinstance(csz, (list, tuple)) and len(csz) == 2:
                try:
                    cw, ch = int(csz[0]), int(csz[1])
                except (TypeError, ValueError):
                    cw = ch = 0
                if cw and ch and (cw, ch) != (gray.shape[1], gray.shape[0]):
                    raise ValueError("标定结果的分辨率 %d×%d 与照片 %d×%d 不一致：请选同一台相机、同一分辨率下标定的会话"
                                     % (cw, ch, gray.shape[1], gray.shape[0]))
            raw, method = cli.detect_corners(gray, (cols, rows), "auto")
            if raw is None or len(raw) != n:
                item["why"] = "没检出完整的 %d×%d 个内角点（可能没拍全棋盘格、太糊或被反光挡住）" % (cols, rows)
            else:
                max_dev, outs, _ = cli.corner_geometry_check(raw, cols, rows)
                ordered = raw.astype(np.float32)
                max_jump = max(8.0, MAX_JUMP_FRAC * float(min(gray.shape[:2])))
                jump, flip, ok_order = 0.0, 0, True
                if outs:
                    ok_order = False
                    item["why"] = "角点排布有 %d 处局部错位（最大偏 %.1f px），这一帧不可靠" % (len(outs), max_dev)
                elif prev_corners is not None:
                    pred = prev_corners
                    if prev_index == idx - 1 and prev2_corners is not None:
                        pred = prev_corners + (prev_corners - prev2_corners)      # 匀速外推
                    res, jump, flip = match_corners(raw, cols, rows, pred, max_jump)
                    if res is None:
                        ok_order = False
                        item["why"] = ("这一帧和上一帧的同名角点对不上（最吻合的位移中位数也有 %.1f px，上限 %.0f px），"
                                       "可能是运动太大或识别错了") % (jump, max_jump)
                    else:
                        ordered = res
                if ok_order:
                    rv, tv, rms, why = solve_pose(obj, ordered, K, D, prev_pose)
                    if why:
                        item["why"] = why
                    else:
                        item.update({"ok": True, "method": method, "flip": FLIPS[flip],
                                     "corners": _round(ordered, 3), "reproj_rms_px": round(float(rms), 3)})
                        poses.append({"frame": item, "rvec": rv, "tvec": tv,
                                      "corners": ordered.astype(np.float64), "rms": float(rms)})
                        prev2_corners = prev_corners if prev_index == idx - 1 else None
                        prev_corners, prev_index, prev_pose = ordered.astype(np.float64), idx, (rv, tv)
        if progress is not None:
            try:
                progress(idx + 1, total, fpath.name)
            except Exception:
                pass
    if not poses:
        first_why = next((f.get("why") for f in frames if f.get("why")), "原因不明")
        raise ValueError("全部 %d 帧都没能用于追踪（第 1 帧：%s）。请检查：照片有没有拍全棋盘格、列数/行数是否与所用棋盘格一致"
                         % (total, first_why))
    ref = poses[0]
    refR = cv2.Rodrigues(ref["rvec"])[0]
    obj64 = obj.astype(np.float64)
    refP = obj64 @ refR.T + ref["tvec"].reshape(1, 3)
    refC = ref["corners"]
    for p in poses:
        R = cv2.Rodrigues(p["rvec"])[0]
        P = obj64 @ R.T + p["tvec"].reshape(1, 3)
        f = p["frame"]
        f["disp_px"] = _round(p["corners"] - refC, 3)
        f["coords_mm"] = _round(P, 4)
        f["disp_mm"] = _round(P - refP, 4)
    n_ok = len(poses)
    return {
        "ok": True,
        "session": d.name,
        "side": side,
        "cols": cols,
        "rows": rows,
        "square_mm": square_mm,
        "n_corners": n,
        "n_frames": total,
        "n_ok": n_ok,
        "reference_index": ref["frame"]["index"],
        "reference_file": ref["frame"]["file"],
        "calib": {"side": side, "fx": intr["fx"], "fy": intr["fy"], "cx": intr["cx"], "cy": intr["cy"],
                  "dist": intr["dist"], "rms_px": intr["rms_px"], "source": CALIB_REL},
        "frames": frames,
    }
