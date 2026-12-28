# -*- coding: utf-8 -*-
"""轨迹追踪自测（不依赖真实相机/浏览器）。跑法：.venv/Scripts/python.exe scripts/test_traj.py（退出码 0=全过）。"""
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

import make_tracking_board as mtb      # noqa: E402
import traj_core                       # noqa: E402
import traj_api                        # noqa: E402

BOARD_DIR = ROOT / "标定" / "board" / "tracking"
DEFAULT_STEM = "checkerboard_tracking_3200x2136_7x4_240px"
SYN_W, SYN_H = 1330, 1000
SYN_K = np.array([[1500.0, 0.0, 665.0], [0.0, 1500.0, 500.0], [0.0, 0.0, 1.0]])
SYN_D = np.zeros(5)
SYN_SQ_MM = 10.0                       # 合成世界里：一格 = 10 mm
SYN_POSE = [0.20, 0.10, 0.05]          # 参考帧的三轴小转角（弧度）

_checks = []


def check(name, cond, detail=""):
    ok = bool(cond)
    _checks.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))
    return ok


def read_png(path):
    img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    assert img is not None, "读不回来：%s" % path
    return img


def synth_pose(m):
    """第 m 个有效位姿：绕三轴微转 + 每帧平移 +0.5 mm X / +0.3 mm Y / +0.4 mm Z。"""
    rv = np.array([SYN_POSE[0] + 0.004 * m, SYN_POSE[1] - 0.005 * m, SYN_POSE[2] + 0.003 * m])
    tv = np.array([0.5 * m + 0.2, 0.3 * m - 0.15, 300.0 + 0.4 * m])
    return rv, tv


def make_session(tmp, name, n_frames=6, white_at=None):
    """把默认追踪板用合成相机投影成 n_frames 张图写进会话目录；返回 (目录, 真值列表, (cols, rows))。"""
    meta = json.loads((BOARD_DIR / (DEFAULT_STEM + ".json")).read_text(encoding="utf-8"))
    cols, rows, sq_px = meta["cols"], meta["rows"], meta["square_px"]
    mmp = SYN_SQ_MM / sq_px
    board = read_png(BOARD_DIR / (DEFAULT_STEM + ".png"))
    x0, y0 = meta["margins_px"]["left"], meta["margins_px"]["top"]
    gw, gh = (cols + 1) * sq_px, (rows + 1) * sq_px
    crop = board[y0 - sq_px:y0 + gh + sq_px, x0 - sq_px:x0 + gw + sq_px]   # 四边各多留一格白边
    k = 4                                                                  # 缩 4 倍做抗锯齿再投影
    src = cv2.resize(crop, None, fx=1.0 / k, fy=1.0 / k, interpolation=cv2.INTER_AREA)
    mmp_src = mmp * k
    # 裁剪图原点在 (x0-sq, y0-sq)；内角点 0 在裁剪图像素 (x0+sq, y0+sq)。
    off = ((0.5 * k - 0.5) - 2.0 * sq_px) * mmp
    S = np.array([[mmp_src, 0.0, off], [0.0, mmp_src, off], [0.0, 0.0, 1.0]])
    obj = traj_core.board_object_points(cols, rows, SYN_SQ_MM).astype(np.float64)
    d = Path(tmp) / "runs" / name
    raw = d / "raw" / "left"
    raw.mkdir(parents=True, exist_ok=True)
    full = np.array([[-SYN_SQ_MM, -SYN_SQ_MM, 0], [gw * mmp, -SYN_SQ_MM, 0],
                     [gw * mmp, gh * mmp, 0], [-SYN_SQ_MM, gh * mmp, 0]], dtype=np.float32)
    truth = []
    for i in range(n_frames):
        out = raw / ("P%04d.png" % (i + 1))
        if white_at is not None and i == white_at:
            cv2.imencode(".png", np.full((SYN_H, SYN_W), 255, np.uint8))[1].tofile(str(out))
            truth.append(None)
            continue
        m = i if (white_at is None or i < white_at) else i - 1
        rv, tv = synth_pose(m)
        R = cv2.Rodrigues(rv)[0]
        H = SYN_K @ np.column_stack([R[:, 0], R[:, 1], tv]) @ S
        img = cv2.warpPerspective(src, H, (SYN_W, SYN_H), flags=cv2.INTER_LINEAR, borderValue=255)
        cv2.imencode(".png", img)[1].tofile(str(out))
        fp = cv2.projectPoints(full, rv, tv, SYN_K, SYN_D)[0].reshape(-1, 2)
        assert fp[:, 0].min() > 20 and fp[:, 1].min() > 20 and fp[:, 0].max() < SYN_W - 20 and fp[:, 1].max() < SYN_H - 20, \
            "合成棋盘格出画了：%s" % fp.round(1).tolist()
        proj = cv2.projectPoints(obj.astype(np.float32), rv, tv, SYN_K, SYN_D)[0].reshape(-1, 2).astype(np.float64)
        truth.append({"proj": proj, "P": obj @ R.T + tv.reshape(1, 3)})
    cal = {"schema": "dic-calibration/test", "board": {"cols": cols, "rows": rows, "square_mm": SYN_SQ_MM},
           "image_size": [SYN_W, SYN_H],
           "mono": {"L": {"fx": 1500.0, "fy": 1500.0, "cx": 665.0, "cy": 500.0, "dist": [0.0] * 5, "rms_px": 0.0}}}
    (d / "calib").mkdir(parents=True, exist_ok=True)
    (d / "calib" / "calibration.json").write_text(json.dumps(cal), encoding="utf-8")
    return d, truth, (cols, rows)


def pose_check(res, truth, label, sig_px=0.2, sig_mm=0.1):
    check(label + "：ok=True、n_corners=28、参考帧=0",
          res.get("ok") is True and res["n_corners"] == 28 and res["reference_index"] == 0,
          "n_ok=%s/%s ref=%s" % (res.get("n_ok"), res.get("n_frames"), res.get("reference_index")))
    wp = wm = wr = 0.0
    for f, tr in zip(res["frames"], truth):
        if tr is None:
            continue
        assert f["ok"], f.get("why")
        assert len(f["corners"]) == 28 and len(f["disp_px"]) == 28 and len(f["disp_mm"]) == 28
        wp = max(wp, float(np.abs(np.array(f["disp_px"]) - (tr["proj"] - truth[0]["proj"])).max()))
        wm = max(wm, float(np.abs(np.array(f["disp_mm"]) - (tr["P"] - truth[0]["P"])).max()),
                 float(np.abs(np.array(f["coords_mm"]) - tr["P"]).max()))
        wr = max(wr, float(f["reproj_rms_px"]))
    check(label + "：像素位移误差 ≤ %.1f px" % sig_px, wp <= sig_px, "实测最大 %.4f px" % wp)
    check(label + "：毫米位移/坐标误差 ≤ %.1f mm" % sig_mm, wm <= sig_mm, "实测最大 %.5f mm" % wm)
    check(label + "：每帧重投影 RMS ≤ 1 px", wr <= 1.0, "实测最大 %.4f px" % wr)


def test_a():
    png, js = BOARD_DIR / (DEFAULT_STEM + ".png"), BOARD_DIR / (DEFAULT_STEM + ".json")
    check("a1 默认追踪板 PNG/JSON 已生成", png.is_file() and js.is_file(), png.name)
    meta = json.loads(js.read_text(encoding="utf-8"))
    try:
        msg, okv = mtb.verify(str(png), meta), True
    except AssertionError as e:
        msg, okv = str(e), False
    check("a2 verify：尺寸/纯黑白/SB+经典检出/间距=square_px/白边≥1格 全过", okv, msg)
    check("a3 默认参数 7×4、240 px、8×5 格、名义约 17.75 mm、note 说明追踪用途",
          (meta["cols"], meta["rows"], meta["square_px"], meta["squares"]) == (7, 4, 240, [8, 5])
          and abs(meta["square_mm"] - 17.75) < 0.02 and "追踪" in meta["note"] and meta["png"] == png.name,
          "square_mm=%.2f" % meta["square_mm"])
    base = {"screen_w": 3200, "screen_h": 2136, "cols": 7, "rows": 4, "square_px": 240, "diagonal_in": 11.2}
    bad = 0
    for kw in ({"square_px": 241}, {"cols": 7, "rows": 5}, {"cols": 1}, {"square_px": 400}):
        b = dict(base, **kw)
        try:
            mtb.build(**b)
        except ValueError:
            bad += 1
    check("a4 build 拒绝奇数格宽 / 方格同奇偶 / 内角点过少 / 放不下（白边不足）", bad == 4, "%d/4 被拒" % bad)


def test_c(res, cols, rows):
    okf = [f for f in res["frames"] if f["ok"]]
    raw = np.array(okf[2]["corners"], dtype=np.float32)
    pred = np.array(okf[1]["corners"], dtype=np.float64)
    g = raw.reshape(rows, cols, 2).astype(np.float64)
    variants = [g, g[::-1, ::-1], g[::-1, :], g[:, ::-1]]
    flips = []
    for k, v in enumerate(variants):
        ordered, _, flip = traj_core.match_corners(v.reshape(-1, 2).astype(np.float32), cols, rows, pred, 100.0)
        flips.append((flip, ordered is not None and float(np.abs(ordered - raw).max()) < 1e-4))
    check("c1 4 种矩形重排（原序/整体倒序/上下/左右）都识别并翻回原顺序", flips == [(0, True), (1, True), (2, True), (3, True)], flips)
    ordered, _, _ = traj_core.match_corners(g[::-1, ::-1].reshape(-1, 2).astype(np.float32), cols, rows, pred, 100.0)
    d1 = ordered.astype(np.float64) - pred
    d0 = raw.astype(np.float64) - pred
    check("c2 人为整体倒序的帧翻正后，像素位移与正常帧一致", float(np.abs(d1 - d0).max()) < 1e-4, "最大差 %.2e px" % float(np.abs(d1 - d0).max()))
    far = raw + np.array([400.0, 0.0], dtype=np.float32)
    ordered, jump, _ = traj_core.match_corners(far, cols, rows, pred, 200.0)
    check("c3 位移超过上限时不给错误匹配（返回 None）", ordered is None, "中位位移 %.1f px" % jump)


def test_d(tmp):
    d, truth, (cols, rows) = make_session(tmp, "synth_white", n_frames=7, white_at=2)
    res = traj_core.run_tracking(d, "L", cols, rows, SYN_SQ_MM)
    f2 = res["frames"][2]
    check("d1 纯白帧 ok=False 且有中文 why", f2["ok"] is False and "内角点" in (f2.get("why") or ""), f2.get("why"))
    check("d2 其余 6 帧仍成功、不抛异常", res["n_ok"] == 6 and res["n_frames"] == 7
          and all(f["ok"] for i, f in enumerate(res["frames"]) if i != 2), "n_ok=%d/%d" % (res["n_ok"], res["n_frames"]))
    check("d3 失败帧字段完整（空数组 + rms=None）", f2["corners"] == [] and f2["disp_px"] == [] and f2["disp_mm"] == []
          and f2["coords_mm"] == [] and f2["reproj_rms_px"] is None)
    pose_check(res, truth, "d4 跳过失败帧后的位移")
    d0, _, _ = make_session(tmp, "synth_white0", n_frames=4, white_at=0)
    r0 = traj_core.run_tracking(d0, "L", cols, rows, SYN_SQ_MM)
    check("d5 首帧失败时参考帧顺延到第 2 帧、其余帧成功且参考帧位移为 0", r0["reference_index"] == 1 and r0["n_ok"] == 3
          and all(v == 0 for row in r0["frames"][1]["disp_px"] for v in row), "ref=%d n_ok=%d" % (r0["reference_index"], r0["n_ok"]))


def test_e(tmp):
    d, _, (cols, rows) = make_session(tmp, "synth_nocalib", n_frames=2)
    cal = d / "calib" / "calibration.json"
    text_full = cal.read_text(encoding="utf-8")
    payload = json.loads(text_full)
    cal.unlink()
    try:
        traj_core.run_tracking(d, "L", cols, rows, SYN_SQ_MM)
        msg = ""
    except ValueError as e:
        msg = str(e)
    check("e1 缺 calibration.json 抛中文 ValueError（说明要标定）", "标定" in msg and "calibration.json" in msg, msg[:60])
    payload["mono"] = {"R": payload["mono"]["L"]}
    cal.write_text(json.dumps(payload), encoding="utf-8")
    try:
        traj_core.run_tracking(d, "L", cols, rows, SYN_SQ_MM)
        msg = ""
    except ValueError as e:
        msg = str(e)
    check("e2 缺左目内参抛中文 ValueError（点名左相机）", "左相机" in msg, msg[:60])
    cal.write_text(text_full, encoding="utf-8")
    cases = [("列数 1", "L", 1, 4, SYN_SQ_MM), ("方格边长 -1", "L", 7, 4, -1),
             ("相机侧 X", "X", 7, 4, SYN_SQ_MM), ("边长 abc", "L", 7, 4, "abc"), ("列数 None", "L", None, 4, SYN_SQ_MM)]
    msgs = []
    for name, side, c, r, sq in cases:
        try:
            traj_core.run_tracking(d, side, c, r, sq)
        except ValueError as e:
            msgs.append((name, str(e)))
        except Exception as e:                                 # TypeError 等漏网之鱼也算失败
            msgs.append((name, "非 ValueError: %s" % type(e).__name__))
    check("e3 非法参数都抛中文 ValueError", len(msgs) == 5 and all("ValueError" not in m for _, m in msgs), "；".join(m[:14] for _, m in msgs))
    empty = Path(tmp) / "runs" / "synth_empty"
    (empty / "raw" / "left").mkdir(parents=True, exist_ok=True)
    (empty / "calib").mkdir(parents=True, exist_ok=True)
    (empty / "calib" / "calibration.json").write_text(text_full, encoding="utf-8")
    try:
        traj_core.run_tracking(empty, "L", cols, rows, SYN_SQ_MM)
        msg = ""
    except ValueError as e:
        msg = str(e)
    check("e4 目录里没照片抛中文 ValueError", "没有" in msg and "照片" in msg, msg[:60])
    d_allwhite = Path(tmp) / "runs" / "synth_allwhite"
    (d_allwhite / "raw" / "left").mkdir(parents=True, exist_ok=True)
    (d_allwhite / "calib").mkdir(parents=True, exist_ok=True)
    (d_allwhite / "calib" / "calibration.json").write_text(text_full, encoding="utf-8")
    cv2.imencode(".png", np.full((120, 160), 255, np.uint8))[1].tofile(str(d_allwhite / "raw" / "left" / "P0001.png"))
    try:
        traj_core.run_tracking(d_allwhite, "L", cols, rows, SYN_SQ_MM)
        msg = ""
    except ValueError as e:
        msg = str(e)
    check("e5 全部帧失败才抛中文 ValueError", "全部" in msg, msg[:60])
    bad = 0
    for s in ("", "..", "../x", "a/b", "nope_xyz"):
        try:
            traj_core.resolve_session(s)
        except ValueError:
            bad += 1
    check("e6 会话名空 / 含 .. / 含斜杠 / 不存在 都被拒", bad == 5, "%d/5" % bad)


def test_f(tmp, sess_name):
    from flask import Flask
    import process_api as pa
    app = Flask(__name__)
    app.register_blueprint(traj_api.bp)
    c = app.test_client()
    r = c.get("/trajectory")
    html = r.get_data(as_text=True)
    check("f1 GET /trajectory 返回 HTML 页面", r.status_code == 200 and "轨迹追踪" in html and "text/html" in r.content_type, r.content_type)
    old = pa.DATA_ROOT
    pa.DATA_ROOT = (Path(tmp) / "runs").resolve()
    try:
        j = c.get("/api/traj/sessions").get_json()
        names = [s["name"] for s in j.get("sessions", [])]
        keys_ok = bool(j.get("sessions")) and all(all(k in s for k in ("name", "left", "right", "mode", "calibrated", "board")) for s in j["sessions"])
        check("f2 /api/traj/sessions 列出会话与张数/标定状态", j.get("ok") and sess_name in names and keys_ok, names)
        j = c.get("/api/traj/options?session=" + sess_name).get_json()
        s0 = (j.get("sides") or [{}])[0]
        check("f3 /api/traj/options 返回两侧张数、标定内参与棋盘格默认值",
              j.get("ok") and j.get("session") == sess_name and s0.get("side") == "L" and s0.get("count") == 6
              and s0.get("calibrated_side") is True and j["calib"]["available"] is True and j["calib"]["L"]["fx"] == 1500.0
              and j["board"]["cols"] == 7 and j["board"]["rows"] == 4 and j["board"]["source"] == "标定结果",
              "sides=%s board=%s" % ([(s["side"], s["count"], s["calibrated_side"]) for s in j.get("sides", [])], j.get("board")))
        r = c.post("/api/traj/run", json={"session": sess_name, "side": "L", "cols": 7, "rows": 4, "square_mm": SYN_SQ_MM})
        j = r.get_json()
        check("f4 POST /api/traj/run 返回完整轨迹", r.status_code == 200 and j.get("ok") is True and j.get("n_ok") == 6
              and j.get("n_corners") == 28 and len(j.get("frames") or []) == 6 and "disp_mm" in j["frames"][0]
              and len(j["frames"][0]["coords_mm"][0]) == 3 and j["calib"]["side"] == "L", "n_ok=%s" % j.get("n_ok"))
        j = c.post("/api/traj/run", json={"session": sess_name, "side": "L"}).get_json()
        check("f5 /api/traj/run 缺参数返回 ok=False + 中文 error", j.get("ok") is False and "缺少参数" in j.get("error", ""), j.get("error"))
        j = c.post("/api/traj/run", json={"session": "..\\..", "side": "L", "cols": 7, "rows": 4, "square_mm": 10}).get_json()
        check("f6 /api/traj/run 拒绝越界会话名", j.get("ok") is False and bool(j.get("error")), j.get("error"))
        j = c.get("/api/traj/options?session=nope_xyz").get_json()
        check("f7 /api/traj/options 不存在的会话返回 ok=False", j.get("ok") is False and bool(j.get("error")), j.get("error"))
    finally:
        pa.DATA_ROOT = old
    j = c.get("/api/traj/boards").get_json()
    bl = j.get("boards") or []
    check("f8 /api/traj/boards 列出追踪板", j.get("ok") and len(bl) >= 1
          and all(k in bl[0] for k in ("name", "cols", "rows", "square_mm", "square_px", "png", "png_url")),
          bl[0]["png"] if bl else "无")
    r = c.get(bl[0]["png_url"]) if bl else None
    check("f9 /api/traj/board-image 返回 PNG", r is not None and r.status_code == 200 and r.content_type == "image/png"
          and len(r.get_data()) > 1000, "%s %d bytes" % (r.content_type, len(r.get_data())) if r else "无")
    bad = []
    for name in ("../x.png", "a/b.png", "x.txt", "", "nope.png"):
        rr = c.get("/api/traj/board-image?name=" + name)
        if rr.status_code not in (400, 404):
            bad.append((name, rr.status_code))
    check("f10 /api/traj/board-image 拒绝越界/非 PNG/不存在（400 或 404）", not bad, bad)


def test_g():
    html = traj_api.PAGE.read_text(encoding="utf-8")
    css = traj_api.PAGE_CSS.read_text(encoding="utf-8")
    js = traj_api.PAGE_JS.read_text(encoding="utf-8")
    plot = traj_api.PAGE_PLOT.read_text(encoding="utf-8")
    others = {nm: (ROOT / "采集台" / nm).read_text(encoding="utf-8")
              for nm in ("traj_steps.js", "traj_gauge.js", "traj_manual.js", "traj_extra.js")}
    alljs = js + "\n" + "\n".join(others.values())
    full = html + "\n" + alljs + "\n" + plot + "\n" + css
    sizes = {"html": traj_api.PAGE.stat().st_size, "css": traj_api.PAGE_CSS.stat().st_size,
             "js": traj_api.PAGE_JS.stat().st_size, "plot": traj_api.PAGE_PLOT.stat().st_size}
    sizes.update({nm: (ROOT / "采集台" / nm).stat().st_size for nm in others})
    check("g1 页面脚本各自 < 20 KB（提交闸门）", all(v < 20 * 1024 for v in sizes.values()), sizes)
    ids = set(re.findall(r'id="([\w-]+)"', html))
    used = set(re.findall(r'\$\("([\w-]+)"\)', alljs + plot)) | set(re.findall(r"\$\('([\w-]+)'\)", alljs + plot))
    missing = sorted(used - ids)
    check("g2 页面 JS 里所有 $() 取的 id 都有对应元素", not missing and len(used) > 15, "用了 %d 个 id，缺 %s" % (len(used), missing))
    ext = re.findall(r'(?:src|href)\s*=\s*"(?:https?:)?//[^"]+"|@import|url\(\s*["\']?https?:', full)
    check("g3 页面零外部资源（无外链字体/脚本/图片）", not ext, str(ext[:3]))
    check("g4 返回数据处理入口 /process 与接口路径都在页面里",
          'href="/process"' in html and all(u in full for u in ("/api/traj/sessions", "/api/traj/options",
                                                              "/api/traj/run", "/api/traj/boards", "/api/traj/calibrations")))
    check("g5 页面用到原图路由 /api/process/image", "/api/process/image" in js)
    check("g6 逐帧表含 X/Y/Z 相机系坐标列且 JS 用 coords_mm/ptInfo 显示实际坐标",
          all(s in full for s in ("<th>X mm</th>", "<th>Y mm</th>", "<th>Z mm</th>", "f.coords_mm[k]", 'id="ptInfo"', '$("ptInfo")')))
    check("g7 页面拆成 html/css/js/plot 且样式脚本只引本站 /trajectory.css、/trajectory.js、/trajectory-plot.js",
          'href="/trajectory.css"' in html and 'src="/trajectory.js"' in html and 'src="/trajectory-plot.js"' in html
          and "<style>" not in html and "<script>" not in html)

def main():
    with tempfile.TemporaryDirectory(prefix="traj_test_") as tmp:
        try:
            test_a()
            clean, truth, (cols, rows) = make_session(tmp, "synth_clean", n_frames=6)
            res = traj_core.run_tracking(clean, "L", cols, rows, SYN_SQ_MM)
            check("b0 合成会话 6 帧全成功", res.get("ok") is True and res["n_frames"] == 6 and res["n_ok"] == 6, "n_ok=%d/%d" % (res["n_ok"], res["n_frames"]))
            pose_check(res, truth, "b 合成相机 6 帧（每帧 +0.5 mm X / +0.3 mm Y / +0.4 mm Z 与微转）")
            ref = res["frames"][res["reference_index"]]
            check("b4 参考帧的位移全为 0", all(v == 0 for row in ref["disp_px"] for v in row) and all(v == 0 for row in ref["disp_mm"] for v in row))
            json.dumps(res)                                              # 必须是纯 Python 类型
            check("b5 返回值可直接 JSON 序列化（无 numpy 类型）", True)
            test_c(res, cols, rows)
            test_d(tmp)
            test_e(tmp)
            test_f(tmp, "synth_clean")
            test_g()
        except Exception as e:
            import traceback
            traceback.print_exc()
            check("未捕获异常", False, "%s: %s" % (type(e).__name__, e))
    n_fail = sum(1 for _, ok in _checks if not ok)
    print("\n共 %d 条：PASS %d / FAIL %d" % (len(_checks), len(_checks) - n_fail, n_fail))
    return 0 if n_fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
