# -*- coding: utf-8 -*-
"""轨迹追踪 · 手动输入真值自测（没绑定真值的会话，按帧手动填千分表读数并对照）。

跑法： .venv/Scripts/python.exe scripts/test_traj_manual.py
覆盖：读数解析/条数校验/保存与清除（存储 + 接口）；手动真值与 compare_gauge 同一套口径
      （参考帧不算进对比、向上为正、差值/相对误差；双目按照片对、单相机按帧序号）；
      接口 GET/POST/DELETE /api/traj/gauge/manual、POST /api/traj/gauge/run 手动真值分支与缓存；
      真浏览器流程（同目录 test_traj_manual_ui.py，主入口会调它）：未绑定会话出现「手动输入真值」卡 →
      填读数 → 保存 → 开始追踪 → 千分表真值对照卡出现、逐步表理论值用相邻读数变化 →
      刷新自动恢复 → 清除真值；--no-ui 只跑前面几段。
"""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "采集台"))
sys.path.insert(0, str(ROOT / "scripts"))

import numpy as np  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(detail)) if detail != "" else ""))
    if not cond:
        FAILS.append(name)
    return bool(cond)


def _res_stereo():
    ref = [[0, 0, 950], [3, 0, 950], [0, 3, 950], [3, 3, 950]]
    cur = [[0.04, -0.25, 950.02], [3.04, -0.25, 950.02], [0.04, 2.75, 950.02], [3.04, 2.75, 950.02]]
    frames = [
        {"index": 0, "pair": "P0001", "file": "raw/left/P0001_L.png", "file_r": "raw/right/P0001_R.png",
         "ok": True, "coords_mm": ref, "reproj_rms_px": 0.05},
        {"index": 1, "pair": "P0002", "file": "raw/left/P0002_L.png", "file_r": "raw/right/P0002_R.png",
         "ok": True, "coords_mm": cur, "reproj_rms_px": 0.07},
    ]
    return {"ok": True, "mode": "stereo", "session": "syn", "cols": 2, "rows": 2, "square_mm": 3.0,
            "n_corners": 4, "n_frames": 2, "n_ok": 2, "reference_index": 0, "frames": frames,
            "calib": {"mode": "stereo", "source_kind": "session", "source_name": "syn",
                      "stereo": {"rms_px": 0.0, "baseline_mm": 45.0}}}


def test_parse():
    import traj_manual as tm
    check("解析：换行分隔", tm.parse_values(text="10\n10.5\n11") == [10.0, 10.5, 11.0])
    check("解析：逗号/中文逗号/空格混合", tm.parse_values(text="1, 2，3 4;5") == [1.0, 2.0, 3.0, 4.0, 5.0])
    check("解析：数字数组", tm.parse_values(values=[1, "2.5", -3]) == [1.0, 2.5, -3.0])
    for bad, name in (("1\nabc", "不是数字"), ("5", "少于 2 帧"), ("nan\n1", "NaN"), ("", "空")):
        try:
            tm.parse_values(text=bad)
            check("解析应拒绝：" + name, False)
        except ValueError:
            check("解析应拒绝：" + name, True)


def test_compare_math():
    import traj_manual as tm
    res = _res_stereo()
    rec = {"session": "syn", "values": [10.0, 10.2], "board": {"cols": 2, "rows": 2, "square_mm": 3.0}}
    g = tm.compare(res, rec)
    exp_up = 0.25
    r0, r1 = g["frames"]
    check("手动真值对照可用、标 manual", g.get("available") and g.get("manual") is True and g.get("truth_kind") == "gauge")
    check("参考帧差值 0、不算相对误差", r0["diff_mm"] == 0 and r0["rel_pct"] is None)
    check("千分表位移 = 本帧 - 参考帧 = 0.2 mm", abs(r1["dial_disp_mm"] - 0.2) < 1e-9, r1["dial_disp_mm"])
    check("相机实测向上为正 = -ΔY 的均值", abs(r1["cam_disp_up_mm"] - exp_up) < 1e-3, r1["cam_disp_up_mm"])
    check("差值 = 相机实测 - 真值", abs(r1["diff_mm"] - (exp_up - 0.2)) < 1e-3, r1["diff_mm"])
    check("汇总 n_compared=1（参考帧不算）", g["summary"]["n_compared"] == 1 and g["summary"]["n_frames"] == 2)
    check("标定说明与质量字段补齐", g["calib_meta"]["mode"] == "stereo" and "rms_median_px" in g["quality"])
    check("方向自动识别：竖向移动挑「上下 Y 向上为正」", (g.get("cam_axis") or {}).get("key") == "y" and (g.get("cam_axis") or {}).get("sign") == -1, g.get("cam_axis"))
    check("面板文案带手动来源与口径说明", "手动输入真值" in (g.get("source") or "") and any("手动输入" in n for n in g["notes"]))
    mres = dict(res, mode="mono", side="L", calib={"source_session": "syn", "side": "L", "rms_px": 0.01})
    mres["frames"] = [{"index": f["index"], "file": f["file"], "ok": True, "coords_mm": f["coords_mm"],
                       "reproj_rms_px": f["reproj_rms_px"]} for f in res["frames"]]
    gm = tm.compare(mres, rec)
    check("单相机手动真值按帧序号对：n_compared=1、相机实测一致",
          gm["summary"]["n_compared"] == 1 and abs(gm["frames"][1]["cam_disp_up_mm"] - exp_up) < 1e-3,
          gm["summary"])
    check("单相机标定说明", gm["calib_meta"]["mode"] == "mono" and gm["mode"] == "mono")
    xref = [[0, 0, 950], [3, 0, 950], [0, 3, 950], [3, 3, 950]]
    xcur = [[3.0, -0.05, 950.02], [6.0, -0.05, 950.02], [3.0, 2.95, 950.02], [6.0, 2.95, 950.02]]
    xres = {"ok": True, "mode": "stereo", "session": "synx", "cols": 2, "rows": 2, "square_mm": 3.0,
            "n_corners": 4, "n_frames": 2, "n_ok": 2, "reference_index": 0,
            "frames": [{"index": 0, "pair": "P0001", "file": "a", "file_r": "b", "ok": True, "coords_mm": xref, "reproj_rms_px": 0.05},
                       {"index": 1, "pair": "P0002", "file": "c", "file_r": "d", "ok": True, "coords_mm": xcur, "reproj_rms_px": 0.07}],
            "calib": {"mode": "stereo", "source_kind": "session", "source_name": "synx",
                      "stereo": {"rms_px": 0.0, "baseline_mm": 45.0}}}
    gx = tm.compare(xres, {"session": "synx", "values": [10.0, 13.0], "board": {"cols": 2, "rows": 2, "square_mm": 3.0}})
    check("方向自动识别：横向移动挑「左右 X 向右为正」，相机实测=+ΔX、差值为 0",
          (gx.get("cam_axis") or {}).get("key") == "x" and (gx.get("cam_axis") or {}).get("sign") == 1
          and abs(gx["frames"][1]["cam_disp_up_mm"] - 3.0) < 1e-6 and abs(gx["frames"][1]["diff_mm"]) < 1e-3
          and any("左右 X" in n for n in gx["notes"]),
          (gx.get("cam_axis"), gx["frames"][1]["cam_disp_up_mm"], gx["frames"][1]["diff_mm"]))
    try:
        tm.compare(res, {"session": "syn", "values": [1.0, 2.0, 3.0], "board": {"cols": 2, "rows": 2, "square_mm": 3.0}})
        check("读数条数与帧数对不上应报错", False)
    except ValueError as exc:
        check("读数条数与帧数对不上应报错", "对不上" in str(exc))


def test_store(tmp):
    import traj_manual as tm
    old = tm.store_path
    tm.store_path = lambda: Path(tmp) / "manual_store.json"
    try:
        d = Path(tmp) / "sess"
        for sub, names in (("raw/left", ["P0001_L.png", "P0002_L.png", "P0003_L.png"]),
                           ("raw/right", ["P0001_R.png", "P0002_R.png", "P0003_R.png", "P0004_R.png"])):
            (d / sub).mkdir(parents=True, exist_ok=True)
            for nm in names:
                (d / sub / nm).write_bytes(b"x")
        check("帧数：双目 3 对、左 3 张、右 4 张", tm.frame_counts(d) == {"stereo": 3, "L": 3, "R": 4}, tm.frame_counts(d))
        rec = tm.save_record(d, text="10\n10.2\n10.5", board={"cols": 7, "rows": 4, "square_mm": 18}, mode="stereo")
        check("保存双目手动真值（3 条）", rec["values"] == [10.0, 10.2, 10.5] and rec["board"]["cols"] == 7)
        check("读回记录", (tm.get_record("sess") or {}).get("values") == [10.0, 10.2, 10.5])
        try:
            tm.save_record(d, text="1\n2", board={"cols": 7, "rows": 4, "square_mm": 18}, mode="stereo")
            check("条数不够应拒绝保存", False)
        except ValueError as exc:
            check("条数不够应拒绝保存", "对不上" in str(exc), str(exc)[:60])
        tm.save_record(d, text="1\n2\n3\n4", board={"cols": 7, "rows": 4, "square_mm": 18}, mode="mono", side="R")
        check("单相机右目需要 4 条，存得下且把左目的 3 条替换掉", len((tm.get_record("sess") or {}).get("values") or []) == 4)
        check("删除记录", tm.delete_record("sess") is True and tm.get_record("sess") is None)
    finally:
        tm.store_path = old


def test_api(tmp):
    import traj_manual as tm
    import traj_gauge_api as ga
    import test_traj_stereo as TS
    from flask import Flask
    old = tm.store_path
    store_file = Path(tmp) / "api_manual_store.json"
    tm.store_path = lambda: store_file
    app = Flask(__name__)
    app.register_blueprint(ga.bp)
    c = app.test_client()
    runs = ROOT / "数据" / "runs"
    made = []
    try:
        a = runs / "_mantest_api"
        shutil.rmtree(a, ignore_errors=True)
        for sub, n in (("raw/left", 3), ("raw/right", 3)):
            (a / sub).mkdir(parents=True, exist_ok=True)
            for i in range(1, n + 1):
                (a / sub / ("P%04d_%s.png" % (i, "L" if sub.endswith("left") else "R"))).write_bytes(b"x")
        made.append(a)
        j = c.get("/api/traj/gauge/manual?session=_mantest_api").get_json()
        check("GET manual：未存过 → available=false 且带帧数",
              j.get("ok") and j.get("available") is False and (j.get("frames") or {}).get("stereo") == 3, j)
        r = c.post("/api/traj/gauge/run", json={"session": "_mantest_api", "mode": "stereo",
                                                "cols": 11, "rows": 8, "square_mm": 10})
        check("run：未绑定且无手动真值 → 400 说清楚", r.status_code == 400 and "手动输入真值" in ((r.get_json() or {}).get("error") or ""))
        r = c.post("/api/traj/gauge/manual", json={"session": "_mantest_api", "text": "10\n10.2\n10.5",
                                                    "board": {"cols": 11, "rows": 8, "square_mm": 10}, "mode": "stereo"})
        j = r.get_json() or {}
        check("POST manual：保存 3 条读数", r.status_code == 200 and j.get("ok") and j.get("values") == [10.0, 10.2, 10.5], j.get("error"))
        j = c.get("/api/traj/gauge/manual?session=_mantest_api").get_json()
        check("GET manual：读回 3 条与棋盘格", j.get("available") is True and j.get("values") == [10.0, 10.2, 10.5]
              and (j.get("board") or {}).get("cols") == 11)
        r = c.post("/api/traj/gauge/manual", json={"session": "_mantest_api", "text": "1\n2",
                                                    "board": {"cols": 11, "rows": 8, "square_mm": 10}})
        check("POST manual：条数对不上 → 400 且不存", r.status_code == 400 and "对不上" in ((r.get_json() or {}).get("error") or ""))
        r = c.post("/api/traj/gauge/manual", json={"session": "_mantest_api", "text": "1\nabc",
                                                    "board": {"cols": 11, "rows": 8, "square_mm": 10}})
        check("POST manual：非数字 → 400", r.status_code == 400)
        j = c.get("/api/traj/gauge/sessions").get_json() or {}
        check("sessions 接口带 manual 清单（含 _mantest_api）", isinstance(j.get("manual"), dict) and "_mantest_api" in j["manual"])
        r = c.get("/trajectory-manual.js")
        check("GET /trajectory-manual.js 可访问", r.status_code == 200 and b"manualApply" in r.data)
        r = c.delete("/api/traj/gauge/manual?session=_mantest_api")
        check("DELETE manual：清除", r.status_code == 200 and c.get("/api/traj/gauge/manual?session=_mantest_api").get_json().get("available") is False)

        sess = "_mantest_stereo"
        dst = runs / sess
        shutil.rmtree(dst, ignore_errors=True)
        td = Path(tmp) / "mk"
        shutil.rmtree(td, ignore_errors=True)
        d, truth, cal, (cols, rows) = TS.make_stereo_session(td, name=sess, n_frames=4)
        shutil.move(str(d), str(dst))
        made.append(dst)
        vals = [round(-float(np.mean(tr["P"][:, 1])), 3) for tr in truth]
        body = {"session": sess, "mode": "stereo", "stereo_id": "own", "cols": cols, "rows": rows,
                "square_mm": TS.SYN_SQ_MM, "truth_values": vals, "_key": "manual-test-key-1"}
        r = c.post("/api/traj/gauge/run", json=body)
        j = r.get_json() or {}
        g = j.get("gauge") or {}
        check("run：手动真值双目追踪 4/4 对成功", r.status_code == 200 and j.get("ok") and j.get("n_ok") == 4, j.get("error"))
        check("run：挂上手动真值对照（available/manual/truth_kind）",
              g.get("available") is True and g.get("manual") is True and g.get("truth_kind") == "gauge", list(g)[:6])
        check("run：真值读数按帧对上、参考帧不算进对比",
              [f.get("dial_mm") for f in g.get("frames") or []] == vals and (g.get("summary") or {}).get("n_compared") == 3,
              (g.get("summary") or {}).get("n_compared"))
        check("run：由合成真值算的读数与相机实测对得上（最大|差值| < 0.15 mm）",
              (g.get("summary") or {}).get("max_abs_diff_mm", 9) < 0.15, (g.get("summary") or {}).get("max_abs_diff_mm"))
        check("run：手动真值对照带标定说明", (g.get("calib_meta") or {}).get("mode") == "stereo" and "rms_median_px" in (g.get("quality") or {}))
        j2 = c.post("/api/traj/gauge/run", json=body).get_json() or {}
        check("run：同参数再请求命中缓存（cached=true）", j2.get("cached") is True, j2.get("cached"))
        r = c.post("/api/traj/gauge/manual", json={"session": sess, "text": "\n".join(str(x) for x in vals),
                                                    "board": {"cols": cols, "rows": rows, "square_mm": TS.SYN_SQ_MM}, "mode": "stereo"})
        check("POST manual：保存合成会话的 4 条读数", r.status_code == 200 and (r.get_json() or {}).get("ok"), (r.get_json() or {}).get("error"))
        body3 = dict(body)
        body3.pop("truth_values")
        body3["_key"] = "manual-test-key-2"
        j3 = c.post("/api/traj/gauge/run", json=body3).get_json() or {}
        check("run：不带 truth_values 时用存过的手动真值", j3.get("ok") and (j3.get("gauge") or {}).get("manual") is True,
              j3.get("error"))
        body4 = dict(body, truth_values=vals[:3], _key="manual-test-key-3")
        r = c.post("/api/traj/gauge/run", json=body4)
        check("run：truth_values 条数不对 → 400", r.status_code == 400 and "对不上" in ((r.get_json() or {}).get("error") or ""),
              (r.get_json() or {}).get("error"))
        bound = "20261224T172558_R0L2"
        if (runs / bound / "raw").is_dir():
            r = c.post("/api/traj/gauge/manual", json={"session": bound, "text": "1\n2", "board": {"cols": 4, "rows": 4, "square_mm": 5}})
            check("POST manual：已绑定千分表真值的会话拒绝手动覆盖", r.status_code == 400 and "已经绑定" in ((r.get_json() or {}).get("error") or ""))
    finally:
        tm.store_path = old
        for p in made:
            shutil.rmtree(p, ignore_errors=True)
        for nm in ("_mantest_stereo.json", "_mantest_api.json"):
            try:
                (ROOT / "数据" / "traj" / "_last" / nm).unlink()
            except OSError:
                pass
def main() -> int:
    test_parse()
    test_compare_math()
    tdir = ROOT / "out" / "_test_tmp"
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="traj_manual_", dir=str(tdir))
    try:
        test_store(tmp)
        test_api(tmp)
        if "--no-ui" not in sys.argv:
            import test_traj_manual_ui
            if test_traj_manual_ui.test_ui(tmp) != 0:
                FAILS.append("browser_ui")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n%d failed" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
