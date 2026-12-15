# -*- coding: utf-8 -*-
"""轨迹追踪 · 已知真值直线移动验证 + 任意内角点数 + 借标定 + 可打印棋盘格的回归脚本。

用 标定/make_tracking_motion.py 在 数据/runs 下临时造验证会话（跑完删掉），走 traj_api 的真实路由：
  · 左→右 / 上→下 真值对照：角点位置、像素位移、毫米坐标、毫米位移四类误差在阈值内；位移单调；
  · 换内角点数（5×3、9×6）同样能逐帧追踪（程序按输入的内角点数量走）；
  · 没有自己标定的实拍会话可以从「标定来源」借已标定会话（同分辨率），分辨率不一致要拒绝；
  · 真值验证会话在轨迹页带「已知真值」标记、不在标定数据处理页出现；
  · 页面拆成 html/css/js 三件套都能取到；可打印棋盘格（PDF）能从页面接口拿到。

跑法：.venv/Scripts/python.exe scripts/test_traj_truth.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "标定"))
sys.path.insert(0, os.path.join(ROOT, "采集台"))


def main() -> int:
    import make_tracking_motion as mtm
    import process_api as P
    import traj_api as T
    from flask import Flask
    app = Flask(__name__)
    app.register_blueprint(P.bp)
    app.register_blueprint(T.bp)
    c = app.test_client()
    data_root = os.path.join(ROOT, "数据", "runs")
    failed = []

    def chk(name, cond, extra=""):
        print(("PASS " if cond else "FAIL ") + name + ((" | " + str(extra)) if extra != "" else ""))
        if not cond:
            failed.append(name)

    made = []
    try:
        for d in ("x", "y"):
            name = "_selftest_truth_" + d
            out = os.path.join(data_root, name)
            imgs, truth, _meta, calib = mtm.make_truth(direction=d, states=9)
            mtm.write_session(out, imgs, truth, calib)
            made.append(out)
            step = float(truth["step_px"])
            o = c.get("/api/traj/options?session=" + name).get_json()
            chk("[%s] options 带真值摘要与棋盘格参数" % d,
                o.get("ok") and (o.get("truth") or {}).get("states") == 9
                and o["board"]["cols"] == 7 and o["board"]["rows"] == 4, o.get("truth"))
            b = o["board"]
            j = c.post("/api/traj/run", json={"session": name, "side": "L", "cols": b["cols"],
                                              "rows": b["rows"], "square_mm": b["square_mm"]}).get_json()
            chk("[%s] 9 帧全部追踪成功" % d,
                j.get("ok") and j.get("n_ok") == 9 and j.get("n_frames") == 9, j.get("error"))
            tr = j.get("truth") or {}
            err = tr.get("errors") or {}
            chk("[%s] 真值对照已算出（9 帧 × 28 点）" % d,
                tr.get("available") and tr.get("n_compared") == 9 and (err.get("err_px") or {}).get("n") == 252,
                tr.get("n_compared"))
            chk("[%s] 角点像素位置误差 ≤0.2 px" % d,
                (err.get("err_px") or {}).get("max", 9) < 0.2,
                "rms=%.4f max=%.4f" % (err["err_px"]["rms"], err["err_px"]["max"]))
            chk("[%s] 像素位移误差 ≤0.2 px" % d,
                (err.get("disp_px") or {}).get("max", 9) < 0.2,
                "rms=%.4f max=%.4f" % (err["disp_px"]["rms"], err["disp_px"]["max"]))
            chk("[%s] 毫米坐标/位移误差 ≤0.1 mm" % d,
                (err.get("coords_mm") or {}).get("max", 9) < 0.1 and (err.get("disp_mm") or {}).get("max", 9) < 0.1,
                "coords max=%.4f mm, disp max=%.4f mm" % (err["coords_mm"]["max"], err["disp_mm"]["max"]))
            ok_frames = [f for f in j.get("frames") or [] if f.get("ok")]
            axis = 0 if d == "x" else 1
            other = 1 - axis
            moves = [f["disp_px"][0][axis] for f in ok_frames]
            drift = max(abs(f["disp_px"][0][other]) for f in ok_frames)
            total_ok = abs(moves[-1] - truth["travel_px"]) < 0.2 and drift < 0.2
            steps = [moves[i + 1] - moves[i] for i in range(len(moves) - 1)]
            step_ok = all(abs(s - step) < 0.2 for s in steps)
            chk("[%s] 位移沿 %s 单调、每步≈%.0f px、总位移≈%.0f px（另一轴几乎不动）"
                % (d, truth["axis_cn"], step, truth["travel_px"]),
                total_ok and step_ok, "moves=%s drift=%.3f" % ([round(m, 2) for m in moves], drift))

        # ---- 任意内角点数量（按输入的数量追踪） ----
        for (cc, rr, spx, st) in ((5, 3, 240, 5), (9, 6, 160, 5)):
            name = "_selftest_truth_n%d%d" % (cc, rr)
            out = os.path.join(data_root, name)
            imgs, truth, _m, calib = mtm.make_truth(direction="x", states=st, cols=cc, rows=rr, square_px=spx)
            mtm.write_session(out, imgs, truth, calib)
            made.append(out)
            j = c.post("/api/traj/run", json={"session": name, "side": "L", "cols": cc, "rows": rr,
                                              "square_mm": truth["square_mm"]}).get_json()
            tr = j.get("truth") or {}
            err = tr.get("errors") or {}
            chk("按输入内角点数 %d×%d 追踪（%d 帧 × %d 点）" % (cc, rr, st, cc * rr),
                j.get("ok") and j.get("n_ok") == st and j.get("n_corners") == cc * rr
                and (err.get("disp_px") or {}).get("max", 9) < 0.2
                and (err.get("coords_mm") or {}).get("max", 9) < 0.2,
                "n_ok=%s n_corners=%s disp_max=%s" % (j.get("n_ok"), j.get("n_corners"),
                                                       (err.get("disp_px") or {}).get("max")))

        # ---- 借标定来源（实拍的追踪会话通常没标定，要借一个同相机同分辨率已标定会话） ----
        src_name = "_selftest_calib_src"
        src_dir = os.path.join(data_root, src_name)
        imgs, truth, _m, calib = mtm.make_truth(direction="x", states=9)
        mtm.write_session(src_dir, imgs, truth, calib)
        made.append(src_dir)
        # 把 src 变成普通「已标定会话」：去掉 truth_motion 标记与 truth.json
        sj = json.load(open(os.path.join(src_dir, "session.json"), encoding="utf-8"))
        sj.pop("truth_motion", None)
        sj["board"] = {"cols": 7, "rows": 4, "square_mm": truth["square_mm"]}
        with open(os.path.join(src_dir, "session.json"), "w", encoding="utf-8") as f:
            json.dump(sj, f, ensure_ascii=False, indent=1)
        if os.path.isfile(os.path.join(src_dir, "truth.json")):
            os.remove(os.path.join(src_dir, "truth.json"))
        nocalib = "_selftest_nocalib"
        nc_dir = os.path.join(data_root, nocalib)
        os.makedirs(os.path.join(nc_dir, "raw"), exist_ok=True)
        shutil.copytree(os.path.join(src_dir, "raw", "left"), os.path.join(nc_dir, "raw", "left"), dirs_exist_ok=True)
        with open(os.path.join(nc_dir, "session.json"), "w", encoding="utf-8") as f:
            json.dump({"board": {"cols": 7, "rows": 4, "square_mm": truth["square_mm"]},
                       "capture": {"shot_mode": "L"}}, f, ensure_ascii=False, indent=1)
        made.append(nc_dir)
        cl = c.get("/api/traj/calibrations").get_json()
        calnames = {x["name"]: x for x in cl.get("calibrations") or []}
        chk("/api/traj/calibrations 列出可借的已标定会话（不含真值会话）",
            src_name in calnames and (calnames[src_name].get("L") or {}).get("fx")
            and "_selftest_truth_x" not in calnames,
            "共 %d 个；srcL=%s" % (len(calnames), (calnames.get(src_name) or {}).get("L")))
        o = c.get("/api/traj/options?session=" + nocalib).get_json()
        chk("没标定的实拍会话 options 标成未标定", o.get("ok") and not o["calib"].get("available"))
        j0 = c.post("/api/traj/run", json={"session": nocalib, "side": "L", "cols": 7, "rows": 4,
                                           "square_mm": truth["square_mm"]}).get_json()
        chk("没标定且没指定标定来源 → 明确报错", j0.get("ok") is False and "标定" in (j0.get("error") or ""),
            (j0.get("error") or "")[:80])
        j1 = c.post("/api/traj/run", json={"session": nocalib, "side": "L", "cols": 7, "rows": 4,
                                           "square_mm": truth["square_mm"], "calib_session": src_name}).get_json()
        chk("借已标定会话的内参：追踪成功并标出借用来源",
            j1.get("ok") and j1.get("n_ok") == 9 and (j1.get("calib") or {}).get("borrowed") is True
            and (j1.get("calib") or {}).get("source_session") == src_name,
            (j1.get("error") or (j1.get("calib") or {}).get("source_session")))
        j2 = c.post("/api/traj/run", json={"session": nocalib, "side": "L", "cols": 7, "rows": 4,
                                           "square_mm": truth["square_mm"], "calib_session": "_nope_xyz"}).get_json()
        chk("借不存在的标定来源 → 明确报错", j2.get("ok") is False, (j2.get("error") or "")[:60])
        # 分辨率不一致的标定要拒绝（借错相机/错分辨率是实拍最容易踩的坑）
        badsrc = "_selftest_calib_badsize"
        bdir = os.path.join(data_root, badsrc)
        shutil.copytree(src_dir, bdir, dirs_exist_ok=True)
        made.append(bdir)
        cp = os.path.join(bdir, "calib", "calibration.json")
        cj = json.load(open(cp, encoding="utf-8"))
        cj["image_size"] = [100, 80]
        with open(cp, "w", encoding="utf-8") as f:
            json.dump(cj, f, ensure_ascii=False, indent=1)
        j3 = c.post("/api/traj/run", json={"session": nocalib, "side": "L", "cols": 7, "rows": 4,
                                           "square_mm": truth["square_mm"], "calib_session": badsrc}).get_json()
        chk("借分辨率不一致的标定 → 明确拒绝",
            j3.get("ok") is False and "分辨率" in (j3.get("error") or ""), (j3.get("error") or "")[:80])

        # ---- 页面三件套 + 可打印棋盘格接口 ----
        for path, needle in (("/trajectory", "selCalib"), ("/trajectory.css", ":root"),
                             ("/trajectory.js", "fillCalibSel")):
            rr = c.get(path)
            chk("GET %s 200 且内容对得上" % path, rr.status_code == 200 and needle in rr.data.decode("utf-8"), rr.status_code)
        bj = c.get("/api/traj/boards").get_json()
        prints = [b for b in bj.get("boards") or [] if b.get("kind") == "print"]
        chk("棋盘格清单里有可打印棋盘格（A4 PDF）", len(prints) >= 1 and prints[0].get("pdf_url"),
            [b.get("name") for b in prints][:2])
        if prints:
            pr = c.get(prints[0]["pdf_url"])
            chk("可打印棋盘格 PDF 能下载（application/pdf）",
                pr.status_code == 200 and "pdf" in (pr.mimetype or "") and pr.data[:5] == b"%PDF-",
                (pr.status_code, pr.mimetype, len(pr.data)))
        bad = 0
        for nm in ("../x.pdf", "a/b.pdf", "x.txt", "nope.pdf"):
            r = c.get("/api/traj/board-file?name=" + nm)
            if r.status_code in (400, 404):
                bad += 1
        chk("可打印棋盘格接口拒绝越界/非 PDF/不存在", bad == 4, "%d/4" % bad)

        ts = c.get("/api/traj/sessions").get_json()["sessions"]
        flags = {s["name"]: bool(s.get("truth")) for s in ts if s["name"].startswith("_selftest_truth_")}
        chk("轨迹页会话列表标出「已知真值」", len([k for k in flags if k in ("_selftest_truth_x", "_selftest_truth_y")]) == 2 and all(flags.values()), flags)
        ps = c.get("/api/process/sessions").get_json()["sessions"]
        chk("真值验证会话不出现在数据处理页的会话列表",
            not any(s["name"].startswith("_selftest_truth_") for s in ps))
    finally:
        for p in made:
            shutil.rmtree(p, ignore_errors=True)
    print("共 %d 条失败" % len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
