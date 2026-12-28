# -*- coding: utf-8 -*-
"""双目轨迹追踪自测（合成双目相机，不依赖真实相机/浏览器）。

跑法：.venv/Scripts/python.exe scripts/test_traj_stereo.py（退出码 0 = 全过）。
覆盖：合成左右相机渲染棋盘格 → 三角化坐标/整板中心/位移/重投影误差；右目 4 种重排都能被立体重投影翻正；
      接口：双目模式（stereo_id=产物/会话/own）、越界与不存在拒绝、标定候选清单、棋盘格默认值取标定结果；
      页面：两段 JS 的 id 都能在 HTML 找到、轨迹页/绘图脚本路由可用。
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "采集台"))
sys.path.insert(0, str(ROOT / "标定"))

import traj_core                       # noqa: E402
import traj_stereo                     # noqa: E402
import traj_api                        # noqa: E402

BOARD_DIR = ROOT / "标定" / "board" / "tracking"
DEFAULT_STEM = "checkerboard_tracking_3200x2136_7x4_240px"
SYN_W, SYN_H = 1330, 1000
SYN_SQ_MM = 10.0
KL = np.array([[1500.0, 0.0, 665.0], [0.0, 1500.0, 500.0], [0.0, 0.0, 1.0]])
KR = np.array([[1510.0, 0.0, 640.0], [0.0, 1510.0, 495.0], [0.0, 0.0, 1.0]])
R_RL = cv2.Rodrigues(np.array([0.01, -0.06, 0.004]))[0]
T_RL = np.array([-45.0, 2.0, 6.0])

_checks = []


def check(name, cond, detail=""):
    ok = bool(cond)
    _checks.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))
    return ok


def read_png(path):
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)


def synth_pose(m):
    rv = np.array([0.18 + 0.006 * m, 0.10 - 0.007 * m, 0.03 + 0.004 * m])
    tv = np.array([2.0 + 0.8 * m, -1.0 + 0.5 * m, 300.0 + 6.0 * m])
    return rv, tv


def make_stereo_session(tmp, name="synth_stereo", n_frames=5):
    meta = json.loads((BOARD_DIR / (DEFAULT_STEM + ".json")).read_text(encoding="utf-8"))
    cols, rows, sq_px = meta["cols"], meta["rows"], meta["square_px"]
    mmp = SYN_SQ_MM / sq_px
    board = read_png(BOARD_DIR / (DEFAULT_STEM + ".png"))
    x0, y0 = meta["margins_px"]["left"], meta["margins_px"]["top"]
    gw, gh = (cols + 1) * sq_px, (rows + 1) * sq_px
    crop = board[y0 - sq_px:y0 + gh + sq_px, x0 - sq_px:x0 + gw + sq_px]
    k = 4
    src = cv2.resize(crop, None, fx=1.0 / k, fy=1.0 / k, interpolation=cv2.INTER_AREA)
    off = ((0.5 * k - 0.5) - 2.0 * sq_px) * mmp
    S = np.array([[mmp * k, 0.0, off], [0.0, mmp * k, off], [0.0, 0.0, 1.0]])
    obj = traj_core.board_object_points(cols, rows, SYN_SQ_MM).astype(np.float64)
    d = Path(tmp) / "runs" / name
    (d / "raw" / "left").mkdir(parents=True, exist_ok=True)
    (d / "raw" / "right").mkdir(parents=True, exist_ok=True)
    (d / "calib").mkdir(parents=True, exist_ok=True)
    truth = []
    for i in range(n_frames):
        rv_l, tv_l = synth_pose(i)
        R_l = cv2.Rodrigues(rv_l)[0]
        R_r = R_RL @ R_l
        tv_r = R_RL @ tv_l + T_RL
        rv_r = cv2.Rodrigues(R_r)[0]
        H_l = KL @ np.column_stack([R_l[:, 0], R_l[:, 1], tv_l]) @ S
        H_r = KR @ np.column_stack([R_r[:, 0], R_r[:, 1], tv_r]) @ S
        im_l = cv2.warpPerspective(src, H_l, (SYN_W, SYN_H), flags=cv2.INTER_LINEAR, borderValue=255)
        im_r = cv2.warpPerspective(src, H_r, (SYN_W, SYN_H), flags=cv2.INTER_LINEAR, borderValue=255)
        cv2.imencode(".png", im_l)[1].tofile(str(d / "raw" / "left" / ("P%04d_L.png" % (i + 1))))
        cv2.imencode(".png", im_r)[1].tofile(str(d / "raw" / "right" / ("P%04d_R.png" % (i + 1))))
        pL = cv2.projectPoints(obj.astype(np.float32), rv_l, tv_l, KL, np.zeros(5))[0].reshape(-1, 2).astype(np.float64)
        pR = cv2.projectPoints(obj.astype(np.float32), rv_r, tv_r, KR, np.zeros(5))[0].reshape(-1, 2).astype(np.float64)
        assert pL[:, 0].min() > 10 and pL[:, 0].max() < SYN_W - 10 and pL[:, 1].min() > 10 and pL[:, 1].max() < SYN_H - 10, "左目出画"
        assert pR[:, 0].min() > 10 and pR[:, 0].max() < SYN_W - 10 and pR[:, 1].min() > 10 and pR[:, 1].max() < SYN_H - 10, "右目出画"
        truth.append({"px_l": pL, "px_r": pR, "P": obj @ R_l.T + tv_l.reshape(1, 3)})
    cal = {"schema": "dic-calibration/test",
           "board": {"cols": cols, "rows": rows, "square_mm": SYN_SQ_MM},
           "image_size": [SYN_W, SYN_H],
           "mono": {"L": {"fx": 1500.0, "fy": 1500.0, "cx": 665.0, "cy": 500.0, "dist": [0.0] * 5, "rms_px": 0.0},
                    "R": {"fx": 1510.0, "fy": 1510.0, "cx": 640.0, "cy": 495.0, "dist": [0.0] * 5, "rms_px": 0.0}},
           "stereo": {"R": R_RL.tolist(), "T_mm": T_RL.tolist(), "baseline_mm": float(np.linalg.norm(T_RL)),
                      "rms_px": 0.0, "rel_rotation_deg": 3.45},
           "quality": {"intrinsics_from": {"L": "synL", "R": "synR"}, "pairs_from": "synPairs"}}
    (d / "calib" / "calibration.json").write_text(json.dumps(cal, ensure_ascii=False), encoding="utf-8")
    # session.json 故意写一组与标定不同的旧参数：页面默认值应以标定结果为准
    sj = {"session_id": name, "board": {"cols": 11, "rows": 8, "square_mm": 10.0},
          "capture": {"shot_mode": "both"}}
    (d / "session.json").write_text(json.dumps(sj, ensure_ascii=False), encoding="utf-8")
    return d, truth, cal, (cols, rows)


def test_sync(tmp):
    """同步差：工作台按 manifest 挂到帧上；离线轨迹工具 SYNC_BAD 读 sync_delta_ms（不是恒相等的 t_trigger）。"""
    d = Path(tmp) / "sync_unit"
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.jsonl").write_text("\n".join([
        json.dumps({"pair_seq": 1, "side": "L", "file": "raw/left/P0001_L.png", "sync_delta_ms": 1.25}),
        json.dumps({"pair_seq": 1, "side": "R", "file": "raw/right/P0001_R.png", "sync_delta_ms": 1.25}),
        json.dumps({"pair_seq": 2, "side": "L", "file": "raw/left/P0002_L.png"}),
    ]) + "\n", encoding="utf-8")
    sm = traj_core.sync_delta_by_file(d)
    frames = [{"file": "raw/left/P0001_L.png"}, {"file": "raw/left/P0002_L.png"}]
    traj_core.attach_sync_delta(frames, sm)
    check("s18 工作台轨迹：按 manifest 相对路径挂同步差，缺字段/无 manifest 为 None",
          frames[0]["sync_delta_ms"] == 1.25 and frames[1]["sync_delta_ms"] is None
          and traj_core.sync_delta_by_file(Path(tmp) / "no_such_dir") == {}, frames)
    p = str(ROOT / "轨迹估计" / "traj_tool")
    added = p not in sys.path
    if added:
        sys.path.insert(0, p)
    try:
        from trajlib.inputs import _sync_delta_ms
        both = {"L": {"t_trigger_mono_ns": 7, "sync_delta_ms": 1.25},
                "R": {"t_trigger_mono_ns": 7, "sync_delta_ms": 1.25}}
        legacy = {"L": {"t_trigger_mono_ns": 7, "t_grab_done_mono_ns": 2_000_000_000},
                  "R": {"t_trigger_mono_ns": 7, "t_grab_done_mono_ns": 2_000_400_000}}
        check("s19 离线轨迹工具同步差读 sync_delta_ms（旧算法读相同 t_trigger 恒 0）；缺字段退回 grab_done 极差",
              _sync_delta_ms(both) == 1.25 and _sync_delta_ms(legacy) == 0.4)
    finally:
        if added:
            sys.path.remove(p)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="traj_stereo_") as tmp:
        d, truth, cal, (cols, rows) = make_stereo_session(tmp)
        res = traj_stereo.run_stereo_tracking(d, cols, rows, SYN_SQ_MM)
        check("s1 双目追踪 5 对全成功、mode=stereo、参考帧=0",
              res.get("ok") and res.get("mode") == "stereo" and res["n_frames"] == 5 and res["n_ok"] == 5
              and res["n_corners"] == cols * rows and res["reference_index"] == 0, (res.get("n_ok"), res.get("n_frames")))
        wp = wc = wct = wr = 0.0
        fields_ok = all(f["ok"] and len(f["corners_r"]) == cols * rows and f["file_r"].startswith("raw/right/")
                        for f in res["frames"])
        check("s2 每帧字段完整（ok / corners_r / file_r）", fields_ok)
        for f, tr in zip(res["frames"], truth):
            if not fields_ok:
                break
            wp = max(wp, float(np.abs(np.array(f["disp_px"]) - (tr["px_l"] - truth[0]["px_l"])).max()))
            wc = max(wc, float(np.abs(np.array(f["coords_mm"]) - tr["P"]).max()))
            wct = max(wct, float(np.abs(np.array(f["center_mm"]) - tr["P"].mean(axis=0)).max()),
                      float(np.abs(np.array(f["center_disp_mm"]) - (tr["P"].mean(axis=0) - truth[0]["P"].mean(axis=0))).max()))
            wr = max(wr, float(f["reproj_rms_px"]))
        check("s2b 三角化角点误差 ≤ 0.25 mm（单点；边缘点受亚像素检测影响）", fields_ok and wc <= 0.25, "最大 %.4f mm" % wc)
        check("s2c 整板中心 / 中心位移误差 ≤ 0.10 mm", fields_ok and wct <= 0.10, "最大 %.4f mm" % wct)
        check("s3 左图像素位移误差 ≤ 0.25 px", wp <= 0.25, "最大 %.4f px" % wp)
        check("s4 每对立体重投影 RMS ≤ 0.5 px", wr <= 0.5, "最大 %.4f px" % wr)
        json.dumps(res)

        geo = traj_stereo.stereo_from_calib(cal)
        ref = res["frames"][0]
        L = np.array(ref["corners"])
        R = np.array(ref["corners_r"])
        g = R.reshape(rows, cols, 2)
        variants = [g, g[::-1, ::-1], g[::-1, :], g[:, ::-1]]
        bad = []
        for kk, v in enumerate(variants):
            best = traj_stereo.order_right_by_stereo(v.reshape(-1, 2), L, cols, rows, geo)
            if not best or best["flip"] != kk or float(np.abs(best["pts"] - R).max()) > 1e-6:
                bad.append(kk)
        check("s5 右目 4 种重排（原序/倒置/上下/左右）都被立体重投影翻回正确同名顺序", not bad, bad)

        # 一个非法的双目标定（内参同源但外参张冠李戴）要能被重投影误差拦住
        cal_bad = json.loads(json.dumps(cal))
        cal_bad["stereo"]["T_mm"] = [0.0, 0.0, 0.0]
        try:
            r_bad = traj_stereo.run_stereo_tracking(d, cols, rows, SYN_SQ_MM, calib=cal_bad)
            blocked = r_bad["n_ok"] == 0
        except ValueError as e:
            blocked = "对不上" in str(e) or "全部" in str(e)
        check("s6 外参错（T=0）时左右角点对不上，全部帧被拒并报中文原因", blocked)

        # 两台同型号相机重启后编号互换 → raw/left 与 raw/right 的照片与标定相反：要自动按物理相机对调
        d_sw, _t_sw, _c_sw, _cr = make_stereo_session(tmp, name="synth_swapped", n_frames=5)
        for i in range(1, 6):
            pl, pr = d_sw / "raw" / "left" / ("P%04d_L.png" % i), d_sw / "raw" / "right" / ("P%04d_R.png" % i)
            bl, br = pl.read_bytes(), pr.read_bytes()
            pl.write_bytes(br); pr.write_bytes(bl)
        r_sw = traj_stereo.run_stereo_tracking(d_sw, cols, rows, SYN_SQ_MM)
        same = all(np.allclose(a["center_disp_mm"], b["center_disp_mm"], atol=2e-3)
                   for a, b in zip(res["frames"], r_sw["frames"]))
        check("s6b 左右照片与标定相反时自动对调：5/5 对成功、swapped_lr=true、位移与正常场一致",
              r_sw.get("swapped_lr") is True and r_sw["n_ok"] == 5
              and max(f["reproj_rms_px"] for f in r_sw["frames"]) <= 0.5 and same
              and r_sw["frames"][0]["file"].startswith("raw/right/"),
              (r_sw.get("swapped_lr"), r_sw["n_ok"], max(f["reproj_rms_px"] for f in r_sw["frames"]), same))
        cli = traj_core._cli()
        g0 = cli.imread_gray(str(d / "raw" / "left" / "P0001_L.png"))
        a0 = cli.detect_corners(g0, (cols, rows), "auto")[0]
        b0 = traj_core.detect_corners_rescue(g0, (cols, rows))[0]
        check("s6c 能直接认出时，带 CLAHE 兜底的检出与标定同一套结果一致（不改变原有帧）",
              a0 is not None and b0 is not None and np.allclose(np.asarray(a0), np.asarray(b0)))

        # ---------- 接口 ----------
        from flask import Flask
        import process_api as pa
        app = Flask(__name__)
        app.register_blueprint(pa.bp)
        app.register_blueprint(traj_api.bp)
        c = app.test_client()
        old_data, old_out = pa.DATA_ROOT, pa.OUT_BASE
        pa.DATA_ROOT = (Path(tmp) / "runs").resolve()
        prod = Path(tmp) / "products" / "双目-合成测试"
        prod.mkdir(parents=True, exist_ok=True)
        (prod / "calibration.json").write_text(json.dumps(cal, ensure_ascii=False), encoding="utf-8")
        pa.OUT_BASE = (Path(tmp) / "products").resolve()
        try:
            cl = c.get("/api/traj/calibrations").get_json()
            ids = [x["id"] for x in cl.get("stereo") or []]
            check("s7 /api/traj/calibrations 列出会话与产物两类双目标定候选",
                  ("session:synth_stereo" in ids) and ("product:双目-合成测试" in ids)
                  and any(x.get("intrinsics_from") for x in cl["stereo"]), ids)
            o = c.get("/api/traj/options?session=synth_stereo").get_json()
            check("s8 options 棋盘格默认值取标定结果（7×4）而不是 session.json 的旧参数（11×8）",
                  o.get("ok") and o["board"]["cols"] == cols and o["board"]["rows"] == rows
                  and o["board"]["source"] == "标定结果" and (o.get("board_session") or {}).get("cols") == 11,
                  o.get("board"))
            r = c.post("/api/traj/run", json={"session": "synth_stereo", "mode": "stereo",
                                              "stereo_id": "product:双目-合成测试",
                                              "cols": cols, "rows": rows, "square_mm": SYN_SQ_MM})
            j = r.get_json()
            check("s9 POST /api/traj/run（双目 + 产物标定）返回三维轨迹与来源",
                  r.status_code == 200 and j.get("ok") and j.get("mode") == "stereo" and j.get("n_ok") == 5
                  and (j.get("calib") or {}).get("source_id") == "product:双目-合成测试"
                  and (j["calib"].get("intrinsics_from") or {}).get("L") == "synL"
                  and len(j["frames"][0]["center_mm"]) == 3, (j.get("error"), j.get("n_ok")))
            check("s9b /api/traj/run 带 sync_budget_ms=2.0 判废线；无 manifest 时每帧 sync_delta_ms 为 None",
                  j.get("sync_budget_ms") == 2.0 and all("sync_delta_ms" in f for f in j["frames"])
                  and all(f["sync_delta_ms"] is None for f in j["frames"]), j.get("sync_budget_ms"))
            j = c.post("/api/traj/run", json={"session": "synth_stereo", "mode": "stereo", "stereo_id": "own",
                                              "cols": cols, "rows": rows, "square_mm": SYN_SQ_MM}).get_json()
            check("s10 双目 stereo_id=own 用本会话标定也能跑", j.get("ok") and j.get("n_ok") == 5, j.get("error"))
            for sid, what in (("product:../x", "越界产物名"), ("product:nope_xyz", "不存在的产物"), ("session:nope_xyz", "不存在的会话")):
                j = c.post("/api/traj/run", json={"session": "synth_stereo", "mode": "stereo", "stereo_id": sid,
                                                  "cols": cols, "rows": rows, "square_mm": SYN_SQ_MM}).get_json()
                check("s11 双目来源%s被拒（中文错误）" % what, j.get("ok") is False and bool(j.get("error")), j.get("error"))
            j = c.post("/api/traj/run", json={"session": "synth_stereo", "mode": "stereo", "stereo_id": "own",
                                              "cols": cols}).get_json()
            check("s12 双目缺参数返回 ok=False + 缺少参数", j.get("ok") is False and "缺少参数" in (j.get("error") or ""), j.get("error"))
            j = c.post("/api/traj/run", json={"session": "synth_stereo", "side": "L", "cols": cols, "rows": rows,
                                              "square_mm": SYN_SQ_MM}).get_json()
            check("s13 不带 mode 的单目请求照旧可用（向后兼容）", j.get("ok") and j.get("mode") == "mono" and j.get("n_ok") == 5,
                  (j.get("error"), j.get("mode")))
        finally:
            pa.DATA_ROOT, pa.OUT_BASE = old_data, old_out

        # ---------- 页面 ----------
        html = c.get("/trajectory").get_data(as_text=True)
        js = c.get("/trajectory.js").get_data(as_text=True)
        plot = c.get("/trajectory-plot.js")
        pjs = plot.get_data(as_text=True)
        check("s14 /trajectory-plot.js 可取且是绘图脚本", plot.status_code == 200 and "drawTrajectory" in pjs and "drawPath" in pjs)
        ids = set(re.findall(r'id="([\w-]+)"', html))
        used = set(re.findall(r'\$\("([\w-]+)"\)', js + pjs)) | set(re.findall(r"\$\('([\w-]+)'\)", js + pjs))
        miss = sorted(used - ids)
        check("s15 两段 JS 里所有 $() 取的 id 都在 HTML 里", not miss and len(used) > 20, miss)
        check("s16 页面有追踪方式/双目标定来源/关注点/轨迹三视图卡与绘图调用",
              all(x in html for x in ('id="selMode"', 'id="selStereo"', 'id="selFocus"', 'id="cardTrack"',
                                      'id="cvXY"', 'id="cvXZ"', 'id="cvYZ"'))
              and all(x in js for x in ("drawTrajectory", "drawCharts", "stereo_id", "center_mm")))
        check("s17 页面含中心/角点/立体来源说明与 CSV 导出入口（plot 脚本）",
              "整板中心" in js and "center_disp_mm" in js + pjs and "exportCsv" in pjs and "selViewSide" in js)
        check("s17b 逐帧表有「同步差 ms」列、表下口径说明与 CSV 的同步差ms 列",
              "同步差 ms" in html and 'id="syncNote"' in html and "同步差ms" in pjs and "sync_delta_ms" in js)
        test_sync(tmp)
    n_fail = sum(1 for _, ok in _checks if not ok)
    print("\n共 %d 条：PASS %d / FAIL %d" % (len(_checks), len(_checks) - n_fail, n_fail))
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
