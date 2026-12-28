# -*- coding: utf-8 -*-
"""合成双目 → 记为会话标定（已标定 / 能跳轨迹）自测。

跑法： .venv/Scripts/python.exe scripts/test_synth_promote.py [--no-ui]
覆盖：POST /api/process/promote-synth：把 产物/双目-* 记为配对会话自己的 calib/calibration.json；
      会话卡片 calibrated=False→True、轨迹页 options 认这份标定与棋盘格；已有自己的标定不覆盖；
      越界 / 不属于这个会话的产物 / 缺 out 都拒绝。
      真浏览器（自起 8426 服务 + 无头 Edge）：处理页打开已记为标定的会话 → 显示「已标定」、
      出现「轨迹」入口；点「轨迹」→ 跳到轨迹页并选中该会话（自带双目标定）；控制台零报错。
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "采集台"))
sys.path.insert(0, str(ROOT / "scripts"))

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(detail)) if detail != "" else ""))
    if not cond:
        FAILS.append(name)
    return bool(cond)


def _make_uncalibrated(tmp):
    """合成一个双目会话（有左右照片 + 标定内容），把标定内容挪到 产物/双目-测试，会话自身不留 calib。"""
    import test_traj_stereo as TS
    runs = Path(tmp) / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    d, truth, cal, (cols, rows) = TS.make_stereo_session(Path(tmp), name="synth_promote", n_frames=3)
    prod = Path(tmp) / "products" / "双目-合成测试"
    prod.mkdir(parents=True, exist_ok=True)
    cal2 = json.loads(json.dumps(cal))
    cal2["quality"]["pairs_from"] = "synth_promote"
    cal2["source"] = {"session": str(d), "side_mode": "stereo"}
    (prod / "calibration.json").write_text(json.dumps(cal2, ensure_ascii=False), encoding="utf-8")
    shutil.rmtree(d / "calib", ignore_errors=True)
    return d, prod, cal, (cols, rows)


def test_api(tmp):
    import process_api as pa
    import traj_api
    import traj_gauge_api
    from flask import Flask
    d, prod, cal, (cols, rows) = _make_uncalibrated(tmp)
    app = Flask(__name__)
    app.register_blueprint(pa.bp)
    app.register_blueprint(traj_api.bp)
    app.register_blueprint(traj_gauge_api.bp)
    c = app.test_client()
    old_data, old_out = pa.DATA_ROOT, pa.OUT_BASE
    pa.DATA_ROOT = (Path(tmp) / "runs").resolve()
    pa.OUT_BASE = (Path(tmp) / "products").resolve()
    try:
        cards = c.get("/api/process/sessions").get_json().get("sessions") or []
        card = next((x for x in cards if x.get("name") == "synth_promote"), {})
        check("记标定前：会话卡片 calibrated=False、轨迹页 options 未标定",
              card.get("calibrated") is False
              and not (c.get("/api/traj/options?session=synth_promote").get_json().get("calib") or {}).get("available"),
              card.get("calibrated"))
        r = c.post("/api/process/promote-synth", json={"session": "synth_promote", "out": str(prod)})
        j = r.get_json() or {}
        cal_file = d / "calib" / "calibration.json"
        check("POST promote-synth：写进会话自己的 calib/calibration.json",
              r.status_code == 200 and j.get("ok") and j.get("wrote") is True and cal_file.is_file(), j)
        cards = c.get("/api/process/sessions").get_json().get("sessions") or []
        card = next((x for x in cards if x.get("name") == "synth_promote"), {})
        check("记标定后：会话卡片 calibrated=True、棋盘格/基线来自这份结果",
              card.get("calibrated") is True and bool(card.get("board"))
              and (card.get("baseline_mm") or 0) > 0, (card.get("calibrated"), card.get("board"), card.get("baseline_mm")))
        o = c.get("/api/traj/options?session=synth_promote").get_json() or {}
        check("记标定后：轨迹页 options 认这份标定（available）与棋盘格默认值",
              (o.get("calib") or {}).get("available") is True and (o.get("board") or {}).get("cols") == cols,
              str(((o.get("calib") or {}).get("available"), o.get("board"))))
        res = c.post("/api/traj/run", json={"session": "synth_promote", "mode": "stereo", "stereo_id": "own",
                                            "cols": cols, "rows": rows, "square_mm": cal["board"]["square_mm"]}).get_json() or {}
        check("记标定后：轨迹页 stereo_id=own 能直接追踪成功", res.get("ok") and res.get("n_ok") == 3, res.get("error"))
        r2 = c.post("/api/process/promote-synth", json={"session": "synth_promote", "out": str(prod)})
        j2 = r2.get_json() or {}
        check("再记一次：会话已有自己的标定 → wrote=False 且不覆盖（ok=True 带原因）",
              r2.status_code == 200 and j2.get("ok") and j2.get("wrote") is False and "已经有自己的标定" in (j2.get("reason") or ""), j2)
        before = cal_file.read_bytes()
        j3 = c.post("/api/process/promote-synth", json={"session": "synth_promote", "out": str(prod)}).get_json() or {}
        check("不覆盖时原标定文件一字未动", cal_file.read_bytes() == before and j3.get("wrote") is False)
        # ---- 拒绝的情形 ----
        for body, name in (({"session": "synth_promote", "out": ""}, "缺 out"),
                           ({"session": "synth_promote", "out": str(Path(tmp) / "runs")}, "out 不是 产物/双目-*"),
                           ({"session": "nope_xyz", "out": str(prod)}, "会话不存在")):
            rr = c.post("/api/process/promote-synth", json=body)
            check("拒绝：" + name, rr.status_code == 400 and (rr.get_json() or {}).get("ok") is False,
                  (rr.status_code, (rr.get_json() or {}).get("error")))
        bad = Path(tmp) / "products" / "双目-别的会话"
        bad.mkdir(parents=True, exist_ok=True)
        cal3 = json.loads(json.dumps(cal))
        cal3["quality"]["pairs_from"] = "别的会话"
        cal3["source"] = {"session": str(Path(tmp) / "runs" / "别的会话")}
        (bad / "calibration.json").write_text(json.dumps(cal3, ensure_ascii=False), encoding="utf-8")
        d2 = Path(tmp) / "runs" / "synth_promote2"
        shutil.copytree(d, d2, dirs_exist_ok=True)
        shutil.rmtree(d2 / "calib", ignore_errors=True)
        rr = c.post("/api/process/promote-synth", json={"session": "synth_promote2", "out": str(bad)})
        check("拒绝：产物的配对会话不是它（不串会话）",
              rr.status_code == 400 and "不是用这个会话的照片" in ((rr.get_json() or {}).get("error") or ""),
              (rr.status_code, (rr.get_json() or {}).get("error")))
    finally:
        pa.DATA_ROOT, pa.OUT_BASE = old_data, old_out


def test_ui(tmp):
    import _browser as B
    import test_traj_stereo as TS
    class _C(B.Checks):
        def add(self, name, passed, detail=""):
            super().add(name, passed, detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False))
    c = _C()
    PORT = 8426
    SESS = "_promotetest_ui"
    runs = ROOT / "数据" / "runs"
    prod_root = ROOT / "产物"
    prod = prod_root / "双目-_promotetest_ui-临时"
    evid = ROOT / "out" / "迭代58-合成双目记为已标定" / "evidence"
    evid.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(runs / SESS, ignore_errors=True)
    shutil.rmtree(prod, ignore_errors=True)
    td = Path(tmp) / "ui_mk"
    shutil.rmtree(td, ignore_errors=True)
    d, truth, cal, (cols, rows) = TS.make_stereo_session(td, name=SESS, n_frames=3)
    dst = runs / SESS
    shutil.move(str(d), str(dst))
    prod.mkdir(parents=True, exist_ok=True)
    cal2 = json.loads(json.dumps(cal))
    cal2["quality"]["pairs_from"] = SESS
    cal2["source"] = {"session": str(dst), "side_mode": "stereo"}
    (prod / "calibration.json").write_text(json.dumps(cal2, ensure_ascii=False), encoding="utf-8")
    shutil.rmtree(dst / "calib", ignore_errors=True)
    started = []
    br = None
    try:
        started = [p for p in (B.ensure_service(PORT, ["采集台/web_capture.py", "--no-browser", "--host", "127.0.0.1", "--port", str(PORT)], "/process"),) if p]
        br = B.ensure_browser()
        base = "http://127.0.0.1:%d" % PORT
        req = urllib.request.Request(base + "/api/process/promote-synth",
                                     data=json.dumps({"session": SESS, "out": str(prod)}).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=30) as r:
            pj = json.loads(r.read().decode("utf-8"))
        c.add("经接口把合成双目记为会话标定（wrote=true）", pj.get("ok") is True and pj.get("wrote") is True
              and (dst / "calib" / "calibration.json").is_file(), pj.get("reason"))
        res = B.run_ops([
            {"op": "viewport", "width": 1400, "height": 1000},
            {"op": "goto", "url": base + "/process?session=" + SESS, "settle": 3500},
            {"op": "wait", "ms": 1200},
            {"op": "eval", "label": "proc", "js":
                "JSON.stringify({info:document.getElementById('sessInfo').textContent.slice(0,80),"
                "gateHidden:document.getElementById('gateBox').hidden,"
                "btnTraj:!!document.getElementById('btnTraj')&&!document.getElementById('btnTraj').closest('[hidden]'),"
                "cal:!!(typeof state!=='undefined'&&state.cal),"
                "recent:(document.getElementById('recentBadge')||{}).textContent||''})"},
            {"op": "shot", "path": str(evid / "01-处理页-会话已标定.png")},
            {"op": "click", "sel": "#btnTraj", "settle": 3500},
            {"op": "wait", "ms": 1800},
            {"op": "eval", "label": "traj", "js":
                "JSON.stringify({href:location.pathname+location.search,"
                "sess:typeof S!=='undefined'&&S.opt?S.opt.session:null,"
                "calAvail:typeof S!=='undefined'&&S.opt&&S.opt.calib?!!S.opt.calib.available:false,"
                "cols:typeof S!=='undefined'&&S.opt&&S.opt.board?S.opt.board.cols:null,"
                "calList:(typeof S!=='undefined'&&S.sessions||[]).filter(x=>x.name===" + json.dumps(SESS) + ").map(x=>({calibrated:x.calibrated}))[0]||null})"},
            {"op": "shot", "path": str(evid / "02-点轨迹跳到轨迹页-已标定.png")},
            {"op": "console"},
        ])
        proc = json.loads(B.ev(res, "proc") or "{}")
        c.add("处理页：会话显示「已标定」、结果区出现、「轨迹」入口可用",
              "已标定" in (proc.get("info") or "") and "未标定" not in (proc.get("info") or "")
              and proc.get("gateHidden") is False and proc.get("btnTraj") is True and proc.get("cal") is True, proc)
        tr = json.loads(B.ev(res, "traj") or "{}")
        c.add("点「轨迹」：跳到轨迹页并选中这个会话（session 对）",
              (tr.get("href") or "").startswith("/trajectory") and SESS in (tr.get("href") or ""),
              tr.get("href"))
        c.add("轨迹页：该会话识别为已标定、本会话双目标定可用、棋盘格自动带出",
              tr.get("sess") == SESS and tr.get("calAvail") is True and tr.get("cols") == cols
              and (tr.get("calList") or {}).get("calibrated") is True, tr)
        errs = []
        for x in (res.get("results") or []):
            if x.get("op") == "console":
                errs += x.get("errors") or []
        errs += res.get("pageErrors") or []
        c.add("处理页 → 轨迹页全程控制台零报错", not errs, errs[:3])
        rc = c.summary()
    finally:
        for p in started:
            try:
                p.terminate()
            except Exception:
                pass
        if br is not None:
            try:
                br.terminate()
            except Exception:
                pass
        shutil.rmtree(runs / SESS, ignore_errors=True)
        shutil.rmtree(prod, ignore_errors=True)
        shutil.rmtree(td, ignore_errors=True)
        try:
            (ROOT / "数据" / "traj" / "_last" / (SESS + ".json")).unlink()
        except OSError:
            pass
    return rc


def main() -> int:
    tdir = ROOT / "out" / "_test_tmp"
    tdir.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="synth_promote_", dir=str(tdir))
    try:
        test_api(tmp)
        if "--no-ui" not in sys.argv:
            if test_ui(tmp) != 0:
                FAILS.append("browser_ui")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n%d failed" % len(FAILS))
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
