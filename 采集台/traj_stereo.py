# -*- coding: utf-8 -*-
"""双目轨迹追踪：同一瞬间的左右照片一对一对追踪棋盘格角点。

做法：
  1. 左右照片按 pair_key 配对（与双目标定同一把尺子：calib_cli.build_pairs）。
  2. 每对各自检角点；左目沿用单目那套「和上一对同名角点最吻合」的 4 种重排消歧。
  3. 右目角点顺序不猜：4 种重排分别和左目同名角点三角化，取「重投影回左右两张误差最小」的那种。
  4. 每个角点三角化出左相机系三维坐标（mm）；整板中心 = 全部角点平均。
     轨迹 = 逐对（帧）的整板中心 / 各角点三维坐标（相对参考帧的位移），不是标定页的重投影误差。
  5. 每对的立体重投影 RMS 只当质量指标（把三角化点投回左右图，与检测角点比较）。

约定：相机系 X 向右、Y 向下、Z 朝景物（深度）；外参 X_right = R·X_left + T。内参、外参必须来自
同一次双目标定记录（会话自带 stereo，或 产物/双目-* 合成结果）——混用两次标定的内参和外参会让
三角化重投影误差变大（实测约 8 px），所以这里只吃一份完整的标定。
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import traj_core as tc       # noqa: E402
import traj_geom as tg       # noqa: E402

_RMS_FLOOR = 1.0             # 立体重投影上限的下限（px）；标定本身 RMS 大时按 4 倍放宽


def stereo_from_calib(cal):
    """从一份 calibration.json 取「左右内参 + 双目外参」（必须同一次标定）。返回 K/D/R/T 与摘要。"""
    if not isinstance(cal, dict):
        raise ValueError("双目标定结果格式不对（不是 JSON 对象）")
    L = tc.side_intrinsics(cal, "L")
    R = tc.side_intrinsics(cal, "R")
    st = cal.get("stereo")
    if not isinstance(st, dict):
        raise ValueError("这份标定结果里没有双目外参（stereo 字段）：请选一个「双目已标定」的会话，"
                         "或先在数据处理页用「合成双目」解出转角和基线")
    try:
        Rm = np.asarray(st["R"], dtype=np.float64)
        Traw = st["T_mm"] if st.get("T_mm") is not None else st.get("T")
        Tv = np.asarray(Traw, dtype=np.float64).reshape(3, 1)
    except (KeyError, TypeError, ValueError):
        raise ValueError("双目标定结果里的旋转矩阵 R 或平移 T_mm 读不出来，请重新做双目标定")
    if Rm.shape != (3, 3) or not np.all(np.isfinite(Rm)) or not np.all(np.isfinite(Tv)):
        raise ValueError("双目标定结果里的旋转矩阵 R 或平移 T_mm 数值不对，请重新做双目标定")
    try:
        baseline = float(st.get("baseline_mm")) if st.get("baseline_mm") is not None else float(np.linalg.norm(Tv))
        srms = float(st.get("rms_px")) if st.get("rms_px") is not None else None
        rel = float(st.get("rel_rotation_deg")) if st.get("rel_rotation_deg") is not None else \
            float(np.degrees(np.arccos(np.clip((np.trace(Rm) - 1.0) / 2.0, -1.0, 1.0))))
    except (TypeError, ValueError):
        raise ValueError("双目标定结果里的基线或误差读不出来，请重新做双目标定")
    return {"L": L, "R": R, "Rmat": Rm, "T": Tv, "baseline_mm": baseline,
            "stereo_rms_px": srms, "rel_rotation_deg": rel,
            "KL": tg.K_matrix(L), "DL": tg.D_vec(L), "KR": tg.K_matrix(R), "DR": tg.D_vec(R)}


def order_right_by_stereo(raw_r, l_ordered, cols, rows, geo):
    """右目 4 种重排里选「和左目同名角点三角化后重投影误差最小」的一种。

    raw_r: 右目检测角点 N×2（未规整顺序）；l_ordered: 左目已定序角点 N×2。
    返回 (best dict 或 None)。best: {pts, flip, X, rms, rms_l, rms_r, max_px}
    """
    best = None
    L = np.asarray(l_ordered, dtype=np.float64).reshape(-1, 2)
    for k, g in enumerate(tc.order_candidates(raw_r, cols, rows)):
        pts = g.reshape(-1, 2).astype(np.float64)
        X, why = tg.triangulate(L, pts, geo["KL"], geo["DL"], geo["KR"], geo["DR"], geo["Rmat"], geo["T"])
        if why:
            continue
        rl, rr, rms, mx = tg.reproj_rms(X, L, pts, geo["KL"], geo["DL"], geo["KR"], geo["DR"],
                                        geo["Rmat"], geo["T"])
        if best is None or rms < best["rms"]:
            best = {"pts": pts, "flip": k, "X": X, "rms": rms, "rms_l": rl, "rms_r": rr, "max_px": mx}
    return best


def run_stereo_tracking(session, cols, rows, square_mm, calib=None, max_frames=None, progress=None, over=None):
    """双目棋盘格角点轨迹追踪（左右同时拍的一对对照片 → 相机系三维轨迹，单位 mm）。

    返回 {ok, mode:"stereo", session, side:"both", cols, rows, square_mm, n_corners, n_frames, n_ok,
          reference_index, reference_file, calib:{L,R,stereo:{...}}, frames:[...]}
    每帧字段：index, pair, file(左图), file_r(右图), ok, why?,
              corners(L 角点 N×2), corners_r(R 角点 N×2),
              disp_px(左图像素位移), disp_px_r(右图像素位移),
              coords_mm(三角化 N×3 左相机系 mm), disp_mm(相对参考帧 N×3),
              center_px, center_disp_px, center_mm, center_disp_mm,
              reproj_rms_px(左右合并), rms_l_px, rms_r_px, flip(左), flip_r(右), method
    """
    d = tc.resolve_session(session)
    cols, rows, square_mm = tc.norm_board_args(cols, rows, square_mm, max_frames)
    cal = tc.load_calib(d) if calib is None else calib
    if isinstance(over, dict):
        li = str(over.get("mono_left_session") or "").strip()
        ri = str(over.get("mono_right_session") or "").strip()
        if li or ri:
            import traj_calib
            cal2, _ovnote = traj_calib.overlay_intrinsics_for_run(d.name, cal, li, ri, cols, rows, square_mm)
            if isinstance(cal, dict) and isinstance(cal2.get("quality"), dict):
                cal["quality"] = dict(cal2["quality"])
            cal = cal2
    geo = stereo_from_calib(cal)
    csz = cal.get("image_size") if isinstance(cal, dict) else None
    if isinstance(csz, (list, tuple)) and len(csz) == 2:
        try:
            cw, ch = int(csz[0]), int(csz[1])
        except (TypeError, ValueError):
            cw = ch = 0
    else:
        cw = ch = 0
    cli = tc._cli()
    left_dir, right_dir = d / "raw" / "left", d / "raw" / "right"
    lf, rf = cli.list_images(str(left_dir)), cli.list_images(str(right_dir))
    if not lf:
        raise ValueError("这个会话没有左相机照片（raw/left 是空的），请先拍照采集")
    if not rf:
        raise ValueError("这个会话没有右相机照片（raw/right 是空的）；双目追踪需要同一瞬间的左右两张照片")
    pairs, _mode = cli.build_pairs(lf, rf, [])
    if not pairs:
        raise ValueError("左右照片没有配成对（文件名对不上：左 %s … / 右 %s …）"
                         % (Path(lf[0]).name, Path(rf[0]).name))
    if max_frames is not None:
        pairs = pairs[:max_frames]
    obj = cli.board_object_points(cols, rows, square_mm)
    n = cols * rows
    total = len(pairs)
    thr = max(_RMS_FLOOR, 4.0 * float(geo["stereo_rms_px"] or 0.0))
    sync_map = tc.sync_delta_by_file(d)
    frames, poses = [], []
    prev_corners = prev2_corners = None
    prev_index = -99
    swapped = None          # None = 还没判；False = 左照左/右照右；True = 照片与标定相反，已按物理相机对调

    def _probe(raw_a, raw_b, shape):
        """按「左图 = raw_a、右图 = raw_b」试一对，返回 (重投影 RMS, 左目定序角点, best) 或 None。"""
        o, _j, _f = tc.order_corners(raw_a, cols, rows, None, None, False, tc.max_jump_px(shape))
        if o is None:
            return None
        b = order_right_by_stereo(raw_b, o.astype(np.float64), cols, rows, geo)
        if b is None:
            return None
        return (float(b["rms"]), o, b)

    for idx, (key, lp, rp) in enumerate(pairs):
        lpath, rpath = Path(lp), Path(rp)
        item = {"index": idx, "pair": key,
                "file": "raw/left/" + lpath.name, "file_r": "raw/right/" + rpath.name, "ok": False,
                "corners": [], "corners_r": [], "disp_px": [], "disp_px_r": [],
                "coords_mm": [], "disp_mm": [], "center_px": [], "center_disp_px": [],
                "center_mm": [], "center_disp_mm": [], "reproj_rms_px": None,
                "rms_l_px": None, "rms_r_px": None}
        frames.append(item)
        gl = cli.imread_gray(str(lpath)) if lpath.is_file() else None
        gr = cli.imread_gray(str(rpath)) if rpath.is_file() else None
        if gl is None:
            item["why"] = "左图读不出来（文件损坏或格式不支持）"
        elif gr is None:
            item["why"] = "右图读不出来（文件损坏或格式不支持）"
        else:
            if cw and ch and ((cw, ch) != (gl.shape[1], gl.shape[0]) or (cw, ch) != (gr.shape[1], gr.shape[0])):
                raise ValueError("标定结果的分辨率 %d×%d 与照片 %d×%d / %d×%d 不一致：请选同一台相机、同一分辨率下标定的结果"
                                 % (cw, ch, gl.shape[1], gl.shape[0], gr.shape[1], gr.shape[0]))
            raw_l, meth_l = tc.detect_corners_rescue(gl, (cols, rows))
            raw_r, meth_r = tc.detect_corners_rescue(gr, (cols, rows))
            if raw_l is None or len(raw_l) != n:
                item["why"] = tc.detect_why(cols, rows, "左图")
            elif raw_r is None or len(raw_r) != n:
                item["why"] = tc.detect_why(cols, rows, "右图")
            else:
                # 两台同型号相机重启后编号可能互换 → raw/left 里装的可能是标定里的「右相机」。
                # 第一对同时试「直连」和「对调」：直连能过质量闸就按直连，过不了而对调能过就整场对调。
                if swapped is None:
                    p1 = _probe(raw_l, raw_r, gl.shape)
                    p2 = _probe(raw_r, raw_l, gl.shape)
                    if p1 is not None and p1[0] <= thr:
                        swapped = False
                    elif p2 is not None and p2[0] <= thr:
                        swapped = True
                    elif p1 is not None or p2 is not None:
                        swapped = False
                if swapped:
                    gl, gr = gr, gl
                    raw_l, raw_r = raw_r, raw_l
                    meth_l, meth_r = meth_r, meth_l
                    lpath, rpath = rpath, lpath
                    item["file"], item["file_r"] = item["file_r"], item["file"]
                max_jump = tc.max_jump_px(gl.shape)
                dev_l, outs_l, _ = cli.corner_geometry_check(raw_l, cols, rows)
                dev_r, outs_r, _ = cli.corner_geometry_check(raw_r, cols, rows)
                ordered_l, jump, flip_l = tc.order_corners(raw_l, cols, rows, prev_corners, prev2_corners,
                                                            prev_index == idx - 1, max_jump)
                if outs_l:
                    item["why"] = "左图角点排布有 %d 处局部错位（最大偏 %.1f px），这一对不可靠" % (len(outs_l), dev_l)
                elif outs_r:
                    item["why"] = "右图角点排布有 %d 处局部错位（最大偏 %.1f px），这一对不可靠" % (len(outs_r), dev_r)
                elif ordered_l is None:
                    item["why"] = ("左图和上一对的同名角点对不上（最吻合的位移中位数也有 %.1f px，上限 %.0f px），"
                                   "可能是运动太大或识别错了") % (jump, max_jump)
                else:
                    order_l = ordered_l.astype(np.float64)
                    best = order_right_by_stereo(raw_r, order_l, cols, rows, geo)
                    if best is None:
                        item["why"] = "三角化失败（左右角点不在相机前方，可能是外参不对或左右不是同一瞬间）"
                    elif best["rms"] > thr:
                        item["why"] = ("左右角点对不上：三角化后平均重投影误差 %.2f px（上限 %.2f px），"
                                       "可能左右不是同一瞬间、角点顺序不对或外参不对") % (best["rms"], thr)
                    else:
                        X, pts_r = best["X"], best["pts"]
                        item.update({"ok": True, "method": meth_l, "method_r": meth_r,
                                     "flip": tc.FLIPS[flip_l], "flip_r": tc.FLIPS[best["flip"]],
                                     "corners": tc._round(order_l, 3), "corners_r": tc._round(pts_r, 3),
                                     "reproj_rms_px": round(float(best["rms"]), 3),
                                     "rms_l_px": round(float(best["rms_l"]), 3),
                                     "rms_r_px": round(float(best["rms_r"]), 3)})
                        poses.append({"frame": item, "X": X, "corners": order_l, "corners_r": pts_r})
                        prev2_corners = prev_corners if prev_index == idx - 1 else None
                        prev_corners, prev_index = order_l, idx
        if progress is not None:
            try:
                progress(idx + 1, total, lpath.name)
            except Exception:
                pass
    if not poses:
        first_why = next((f.get("why") for f in frames if f.get("why")), "原因不明")
        raise ValueError("全部 %d 对照片都没能用于双目追踪（第 1 对：%s）。请检查：左右照片是不是同一瞬间拍的、"
                         "照片有没有拍全棋盘格、列数/行数/方格边长是否与所用的板一致、双目标定来源是否选对"
                         % (total, first_why))
    ref = poses[0]
    refX, refCL, refCR = ref["X"], ref["corners"], ref["corners_r"]
    ref_center, ref_cpx = refX.mean(axis=0), refCL.mean(axis=0)
    for p in poses:
        X, CL, CR = p["X"], p["corners"], p["corners_r"]
        f = p["frame"]
        f["disp_px"] = tc._round(CL - refCL, 3)
        f["disp_px_r"] = tc._round(CR - refCR, 3)
        f["coords_mm"] = tc._round(X, 4)
        f["disp_mm"] = tc._round(X - refX, 4)
        f["center_px"] = tc._round(CL.mean(axis=0), 3)
        f["center_disp_px"] = tc._round(CL.mean(axis=0) - ref_cpx, 3)
        f["center_mm"] = tc._round(X.mean(axis=0), 4)
        f["center_disp_mm"] = tc._round(X.mean(axis=0) - ref_center, 4)
    tc.attach_sync_delta(frames, sync_map)
    return {
        "ok": True,
        "mode": "stereo",
        "session": d.name,
        "side": "both",
        "cols": cols,
        "rows": rows,
        "square_mm": square_mm,
        "n_corners": n,
        "n_frames": total,
        "n_ok": len(poses),
        "reference_index": ref["frame"]["index"],
        "reference_file": ref["frame"]["file"],
        "reference_file_r": ref["frame"]["file_r"],
        "swapped_lr": bool(swapped),
        "calib": {
            "mode": "stereo",
            "L": {"fx": geo["L"]["fx"], "fy": geo["L"]["fy"], "cx": geo["L"]["cx"], "cy": geo["L"]["cy"],
                  "rms_px": geo["L"]["rms_px"]},
            "R": {"fx": geo["R"]["fx"], "fy": geo["R"]["fy"], "cx": geo["R"]["cx"], "cy": geo["R"]["cy"],
                  "rms_px": geo["R"]["rms_px"]},
            "stereo": {"baseline_mm": geo["baseline_mm"], "rms_px": geo["stereo_rms_px"],
                       "rel_rotation_deg": geo["rel_rotation_deg"]},
        },
        "frames": frames,
    }
