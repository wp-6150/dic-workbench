# -*- coding: utf-8 -*-
"""轨迹追踪 · 千分表真值对照自测（不启服务；--real 才跑真照片，约 1~2 分钟）。

跑法： .venv/Scripts/python.exe scripts/test_traj_gauge.py [--real]
覆盖：绑定文件 6 组/规格/9 帧↔照片文件/重复表头改绑 172558；
      compare_gauge 的位移均值、向上为正、差值、相对误差、角点间差；
      接口元数据与页面脚本路由；--real 时对 6 个真实会话跑完整双目对照并卡阈值。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "采集台"))

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))
    if not cond:
        FAILS.append(name)


def test_binding():
    import traj_gauge as tg
    import traj_core as tc
    b = tg.load_binding()
    sess = b.get("sessions") or {}
    check("绑定文件含 6 个会话", len(sess) == 6, sorted(sess))
    want = [("20261224T171456_R0L2", 11, 8, 3.0), ("20261224T171651_R0L2", 11, 8, 3.0),
            ("20261224T171917_R0L2", 11, 8, 3.0), ("20261224T172152_R0L2", 4, 4, 5.0),
            ("20261224T172349_R0L2", 4, 4, 5.0), ("20261224T172558_R0L2", 4, 4, 5.0)]
    for sid, cols, rows, sq in want:
        e = sess.get(sid) or {}
        ok = (e.get("cols"), e.get("rows"), e.get("square_mm")) == (cols, rows, sq)
        check("%s 规格 %d×%d 内角点 %g mm" % (sid, cols, rows, sq), ok,
              (e.get("cols"), e.get("rows"), e.get("square_mm")))
        binds = e.get("bindings") or []
        check("%s 绑定 9 帧且 count_ok" % sid, len(binds) == 9 and e.get("count_ok") is True,
              (len(binds), e.get("count_ok")))
        d = ROOT / "数据" / "runs" / sid
        files_ok = all((d / x["file"]).is_file() and (d / x["file_r"]).is_file() for x in binds)
        check("%s 9 帧左右照片文件都在" % sid, files_ok)
        cli = tc._cli()
        pairs, _ = cli.build_pairs(cli.list_images(str(d / "raw" / "left")),
                                   cli.list_images(str(d / "raw" / "right")), [])
        check("%s 绑定 pair 与现存照片对一致" % sid,
              [str(k) for k, _l, _r in pairs] == [x["pair"] for x in binds])
        check("%s 读数与 values 一致" % sid,
              [x["dial"] for x in binds] == e.get("values"))
    corr = b.get("corrections") or []
    c = next((x for x in corr if x.get("column") == "H"), None)
    check("H 列表头重复 172349 已改绑 172558", bool(c) and c.get("bound_to") == "20261224T172558_R0L2",
          c)
    e = sess.get("20261224T172558_R0L2") or {}
    check("H 列读数归到 172558（首值 3.436，末值 -5.375）",
          e.get("values", [None])[0] == 3.436 and e.get("values", [None])[-1] == -5.375 and e.get("column") == "H")
    check("172349 仍绑定 G 列（首值 -2.026）",
          sess.get("20261224T172349_R0L2", {}).get("column") == "G"
          and sess.get("20261224T172349_R0L2", {}).get("values", [None])[0] == -2.026)
    rec = b.get("calib_recipe") or {}
    check("标定来源配方绑定：左 20261216Tzuo / 右 20261216Tyou / 配对 20261224T1710shuang",
          rec.get("left_session") == "20261216Tzuo" and rec.get("right_session") == "20261216Tyou"
          and rec.get("pair_session") == "20261224T1710shuang", rec)
    cal = b.get("calib") or {}
    check("绑定到最新合成双目结果（产物/双目-*）",
          bool(cal.get("product")) and str(cal.get("product")).startswith("双目-")
          and cal.get("product_id") == "product:" + str(cal.get("product")), cal.get("product"))
    cb = b.get("calib_bindings") or {}
    check("6 个拍摄会话 + 配对照片会话都绑定同一组标定来源",
          all(isinstance(cb.get(s), dict) and cb[s].get("left_session") == "20261216Tzuo"
              and cb[s].get("right_session") == "20261216Tyou"
              and cb[s].get("pair_session") == "20261224T1710shuang" for s in list(sess) + ["20261224T1710shuang"]),
          sorted(cb))


def test_compare_math():
    import numpy as np
    import traj_gauge as tg
    cols, rows = 2, 2
    # 参考帧 4 个内角点在 (0..3, 0..3, 950) mm；第 2 帧 ΔY = [-0.10,-0.20,-0.30,-0.40]
    ref = [[0, 0, 950], [3, 0, 950], [0, 3, 950], [3, 3, 950]]
    dy = [-0.10, -0.20, -0.30, -0.40]
    cur = [[ref[i][0] + 0.04, ref[i][1] + dy[i], ref[i][2] + 0.02] for i in range(4)]
    res = {"n_corners": 4, "reference_index": 0, "cols": cols, "rows": rows, "square_mm": 3.0,
           "frames": [{"pair": "P0001", "ok": True, "coords_mm": ref, "reproj_rms_px": 0.05},
                      {"pair": "P0002", "ok": True, "coords_mm": cur, "reproj_rms_px": 0.07}]}
    entry = {"cols": cols, "rows": rows, "square_mm": 3.0, "label": "合成",
             "bindings": [{"no": 1, "pair": "P0001", "file": "a", "file_r": "b", "dial": 10.000},
                           {"no": 2, "pair": "P0002", "file": "a", "file_r": "b", "dial": 10.200}]}
    g = tg.compare_gauge(res, entry, {"source": "t.xlsx"})
    r0, r1 = g["frames"]
    check("参考帧差值 0、不算相对误差", r0["diff_mm"] == 0 and r0["rel_pct"] is None)
    check("位移均值：ΔX=0.04，ΔZ=0.02（全部内角点平均）",
          abs(r1["mean_dx_mm"] - 0.04) < 1e-9 and abs(r1["mean_dz_mm"] - 0.02) < 1e-9,
          (r1["mean_dx_mm"], r1["mean_dz_mm"]))
    check("竖向位移均值向上为正 = 0.25 mm（−ΔY 的均值）", abs(r1["cam_disp_up_mm"] - 0.25) < 1e-9,
          r1["cam_disp_up_mm"])
    check("千分表位移 = 0.200 mm", abs(r1["dial_disp_mm"] - 0.200) < 1e-9, r1["dial_disp_mm"])
    check("差值 = 相机 − 表 = 0.05 mm，相对误差 25%", abs(r1["diff_mm"] - 0.05) < 1e-9
          and abs(r1["rel_pct"] - 25.0) < 1e-6, (r1["diff_mm"], r1["rel_pct"]))
    check("角点间差 = 0.30 mm（−ΔY 最大减最小）", abs(r1["corner_spread_mm"] - 0.30) < 1e-9,
          r1["corner_spread_mm"])
    s = g["summary"]
    check("汇总：n_compared=1，max/mean/rms 差值 0.05，平均相对误差 25%",
          s["n_compared"] == 1 and abs(s["max_abs_diff_mm"] - 0.05) < 1e-9
          and abs(s["mean_abs_diff_mm"] - 0.05) < 1e-9 and abs(s["rms_diff_mm"] - 0.05) < 1e-9
          and abs(s["mean_rel_pct"] - 25.0) < 1e-6, s)
    check("真值类型标记为 gauge（与平板 truth 分开）", g.get("truth_kind") == "gauge")


def test_api():
    from flask import Flask
    import traj_gauge_api as ga
    app = Flask(__name__)
    app.register_blueprint(ga.bp)
    c = app.test_client()
    r = c.get("/api/traj/gauge/sessions")
    j = r.get_json() or {}
    check("GET /api/traj/gauge/sessions 列出 6 个", r.status_code == 200 and j.get("ok") and len(j.get("sessions") or {}) == 6)
    r = c.get("/api/traj/gauge?session=20261224T172558_R0L2")
    j = r.get_json() or {}
    check("GET info：172558 绑定到 H 列 5*5 5mm", j.get("available") is True
          and j.get("binding", {}).get("column") == "H" and j.get("binding", {}).get("square_mm") == 5.0,
          j.get("binding", {}).get("note"))
    r = c.get("/api/traj/gauge?session=20261224T1710shuang")
    j = r.get_json() or {}
    check("GET info：未绑定千分表的会话 available=false", j.get("available") is False)
    check("配对照片会话 1710shuang 也带出绑定的合成双目结果",
          (j.get("calib") or {}).get("available") is True
          and (j.get("calib") or {}).get("recipe", {}).get("left_session") == "20261216Tzuo",
          (j.get("calib") or {}).get("product"))
    r = c.get("/api/traj/gauge/calib?session=20261224T1710shuang")
    j = r.get_json() or {}
    check("GET /api/traj/gauge/calib 返回 左/右/配对 与产品 id",
          j.get("available") is True and j.get("recipe", {}).get("right_session") == "20261216Tyou"
          and str(j.get("product_id", "")).startswith("product:双目-"), j.get("product_id"))
    r = c.get("/trajectory-gauge.js")
    check("GET /trajectory-gauge.js 可访问", r.status_code == 200 and b"renderGauge" in r.data)
    r = c.post("/api/traj/gauge/run", json={"session": "nope"})
    check("POST run：不存在的会话 400", r.status_code == 400 and (r.get_json() or {}).get("ok") is False)
    r = c.post("/api/traj/gauge/run", json={})
    check("POST run：缺 session 400", r.status_code == 400 and (r.get_json() or {}).get("ok") is False)


def test_real():
    import traj_gauge as tg
    b = tg.load_binding()
    for sid, e in (b.get("sessions") or {}).items():
        res = tg.run_gauge_compare(ROOT / "数据" / "runs" / sid, b)
        g = res["gauge"]
        s, q, m = g["summary"], g["quality"], g["calib_meta"]
        check("%s 真实对照 9/9 帧三角化成功" % sid, res["n_ok"] == 9 and s["n_ok"] == 9, res["n_ok"])
        check("%s 重投影中位数 ≤ 质量闸（max(1.2, 4×双目RMS)）" % sid,
              q["rms_median_px"] <= q.get("limit_px", 1.2), (q["rms_median_px"], q.get("limit_px")))
        check("%s 使用绑定的合成双目结果（左 20261216Tzuo / 右 20261216Tyou / 配对 1710shuang）" % sid,
              m["kind"] == "product" and str(m.get("resolved_from") or "").startswith("双目-")
              and m.get("left_session") == "20261216Tzuo" and m.get("right_session") == "20261216Tyou"
              and m.get("pair_session") == "20261224T1710shuang",
              (m["kind"], m.get("resolved_from")))
        if e["cols"] == 4:
            check("%s 5mm 靶：最大|差值| < 0.07 mm，平均相对误差 < 2%%" % sid,
                  s["max_abs_diff_mm"] < 0.07 and s["mean_rel_pct"] < 2.0,
                  (s["max_abs_diff_mm"], s["mean_rel_pct"]))
        else:
            check("%s 3mm 板：最大|差值| < 0.25 mm" % sid, s["max_abs_diff_mm"] < 0.25, s["max_abs_diff_mm"])
        print("   summary", json.dumps(s, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--real", action="store_true", help="跑 6 个真实会话（约 1~2 分钟）")
    a = ap.parse_args()
    test_binding()
    test_compare_math()
    test_api()
    if a.real:
        test_real()
    print("\n%d failed" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())