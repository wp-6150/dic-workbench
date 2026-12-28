# -*- coding: utf-8 -*-
"""删除双目标定（已有基线）功能自测：接口 + 真浏览器（2026-12-26 迭代60）。

A 接口（进程内 Flask test_client + 临时数据根，不碰真实数据）：
  · 预览产物 / 会话：返回基线、RMS、被谁引用、要清的缓存
  · 只有单目内参的标定不能被这里删（400）
  · 乱写 id / 路径穿越 → 400；不存在 → 404
  · 删产物：整个文件夹挪进 数据/标定回收站/<时间>-<名>/，写 删除记录.json，清掉引用它的上次结果缓存
  · 删会话：只挪走 calib/calibration.json（照片目录不动），会话回到未标定
B 真浏览器（8321 采集台，已在跑就复用）+ 真实 数据/runs 与 产物 里建临时项，删完清干净：
  · 轨迹页「双目标定来源」旁出现「删除这份标定…」按钮（单目模式隐藏）
  · 点它弹确认框：写明名字、基线 mm、RMS，取消不删
  · 确认后：产物里的临时合成结果没了、下拉里也没了、页面给出「已删除…回收站」提示
  · 会话自己的标定：确认后 calib/calibration.json 没了、会话目录与照片还在
截图存 out/迭代60-删除双目标定/evidence/。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "采集台"))
sys.path.insert(0, str(ROOT / "scripts"))
EV = ROOT / "out" / "迭代60-删除双目标定" / "evidence"


def _calib_stereo(baseline=199.27, rms=0.3, intr=("20261216Tzuo", "20261216Tyou"), pairs="20261226T1649shuang"):
    return {
        "schema": "dic-calibration/2", "created_at": "2026-12-26 22:00:00",
        "image_size": [2592, 1944],
        "board": {"cols": 11, "rows": 8, "square_mm": 10.0},
        "source": {"left_session": intr[0], "right_session": intr[1], "pairing": "test"},
        "stereo": {"baseline_mm": baseline, "rms_px": rms, "rel_rotation_deg": 8.0},
        "quality": {"intrinsics_from": {"L": intr[0], "R": intr[1]}, "pairs_from": pairs},
    }


def part_a(c):
    import process_api as pa
    import traj_calib_del as cd
    import traj_cache as tc
    import web_capture as wc
    tmp = Path(tempfile.mkdtemp(prefix="dic_deltest_"))
    runs = tmp / "数据" / "runs"; runs.mkdir(parents=True)
    prods = tmp / "产物"; prods.mkdir()
    cache = tmp / "数据" / "traj" / "_last"; cache.mkdir(parents=True)
    (tmp / "data").mkdir()
    old = (pa.DATA_ROOT, pa.OUT_BASE, tc.CACHE_DIR)
    try:
        SA, SB, SC = "20260101T000001_L0R2", "20260101T000002_L0R2", "20260101T000003_L0R2"
        for n in (SA, SB, SC):
            (runs / n / "raw" / "left").mkdir(parents=True)
            (runs / n / "raw" / "right").mkdir(parents=True)
            (runs / n / "session.json").write_text(json.dumps({"session_id": n, "capture": {"sides": ["L", "R"]}}), encoding="utf-8")
        (runs / SA / "calib").mkdir()
        (runs / SA / "calib" / "calibration.json").write_text(json.dumps(_calib_stereo(baseline=199.27, rms=0.31)), encoding="utf-8")
        (runs / SB / "calib").mkdir()
        (runs / SB / "calib" / "calibration.json").write_text(json.dumps({"mono": {"L": {"fx": 100.0}}, "created_at": "x"}), encoding="utf-8")
        P1 = "双目-20260101-120000"
        P2 = "双目-20260102-120000"
        for p, b in ((P1, 123.456), (P2, 168.0)):
            (prods / p).mkdir()
            (prods / p / "calibration.json").write_text(json.dumps(_calib_stereo(baseline=b, rms=0.4, intr=(SA, SB), pairs="_test")), encoding="utf-8")
        (tmp / "data" / "traj_gauge_binding.json").write_text(json.dumps({
            "calib": {"product": P1, "left_session": SA, "right_session": SB, "pair_session": SB},
            "calib_recipe": {"left_session": SA, "right_session": SB, "pair_session": SB},
            "calib_bindings": {"S1": {"product": P1, "left_session": SA}},
            "calib_session": SA,
        }, ensure_ascii=False), encoding="utf-8")
        (cache / "c1.json").write_text(json.dumps({"result": {"calib": {"source_id": "product:" + P1}}}), encoding="utf-8")
        (cache / "c2.json").write_text(json.dumps({"result": {"calib": {"source_id": "session:" + SA}}}), encoding="utf-8")
        (cache / "c3.json").write_text(json.dumps({"result": {"calib": {"source_id": "product:other"}}}), encoding="utf-8")

        pa.DATA_ROOT = runs.resolve(); pa.OUT_BASE = prods.resolve(); tc.CACHE_DIR = cache.resolve()
        cl = wc.create_app(None).test_client()

        r = cl.get("/api/traj/calib/delete/preview?id=" + "product:" + P1).get_json()
        refs = " ".join(x.get("what", "") for x in (r.get("refs") or []))
        c.add("预览产物：基线/误差/引用/缓存都对",
              r.get("ok") and abs(r["info"]["baseline_mm"] - 123.456) < 1e-6 and "千分表真值对照绑定" in refs
              and "轨迹上次结果缓存" in refs and r.get("caches") == ["c1.json"], r.get("info"))

        r = cl.get("/api/traj/calib/delete/preview?id=session:" + SB)
        j = r.get_json()
        c.add("只有单目内参的标定：不能按这个功能删（400 + 人话原因）",
              r.status_code == 400 and "没有双目基线" in (j.get("error") or ""), j)

        r = cl.get("/api/traj/calib/delete/preview?id=product:%E4%B8%8D%E5%AD%98%E5%9C%A8")
        c.add("不存在的产物 → 404", r.status_code == 404, r.get_json())
        bad = [cl.get("/api/traj/calib/delete/preview?id=" + x).status_code for x in ("product:..%2F..%2Fx", "foo:bar", "no-colon", "")]
        c.add("乱写 id / 带路径的名字 → 400", bad == [400, 400, 400, 400], bad)

        r = cl.post("/api/traj/calib/delete", json={"id": "product:" + P1}).get_json()
        rec = Path(r.get("recycled_to") or "")
        c.add("删产物：ok、原文件夹没了、回收站里有 calibration.json 与 删除记录.json",
              r.get("ok") and not (prods / P1).exists() and (rec / "calibration.json").is_file()
              and (rec / "删除记录.json").is_file() and "标定回收站" in str(rec), str(rec.name))
        meta = json.loads((rec / "删除记录.json").read_text(encoding="utf-8")) if (rec / "删除记录.json").is_file() else {}
        c.add("删除记录里写了时间、原位置、基线、被谁引用",
              bool(meta.get("deleted_at")) and meta.get("info", {}).get("baseline_mm") == 123.456
              and bool(meta.get("refs")) and str(meta.get("original_path", "")).endswith(P1), list(meta.keys())[:6])
        c.add("引用它的上次结果缓存被清掉；无关的缓存还在",
              r.get("caches_removed") == 1 and not (cache / "c1.json").exists()
              and (cache / "c2.json").exists() and (cache / "c3.json").exists(), r.get("caches_removed"))
        c.add("删过的产物再预览 → 404", cl.get("/api/traj/calib/delete/preview?id=" + "product:" + P1).status_code == 404)

        r = cl.get("/api/traj/calib/delete/preview?id=session:" + SA).get_json()
        refs = " ".join(x.get("what", "") for x in (r.get("refs") or []))
        c.add("预览会话标定：列出借用它内参的其他合成结果、千分表绑定、缓存",
              r.get("ok") and "其他合成双目结果的内参来源" in refs and "千分表真值对照绑定" in refs
              and "轨迹上次结果缓存" in refs and r.get("caches") == ["c2.json"], refs)
        r = cl.post("/api/traj/calib/delete", json={"id": "session:" + SA}).get_json()
        c.add("删会话标定：只挪走 calib/calibration.json（会话目录与照片还在），会话回到未标定",
              r.get("ok") and not (runs / SA / "calib" / "calibration.json").exists()
              and (runs / SA / "session.json").is_file() and (runs / SA / "raw" / "left").is_dir()
              and r.get("caches_removed") == 1 and not (cache / "c2.json").exists(), r.get("recycled_to"))
        r2 = cl.post("/api/traj/calib/delete", json={"id": "session:" + SA})
        c.add("同一份标定删第二次 → 404（不会重复删）", r2.status_code == 404, r2.get_json())
        cal = cl.get("/api/traj/calibrations").get_json()
        ids = [x["id"] for x in (cal.get("stereo") or [])]
        c.add("删完后 /api/traj/calibrations 的双目列表里不再有它",
              not any(SA in i or P1 in i for i in ids), ids)
    finally:
        pa.DATA_ROOT, pa.OUT_BASE, tc.CACHE_DIR = old
        shutil.rmtree(tmp, ignore_errors=True)


def part_b(c):
    import _browser as B
    import urllib.request
    started = [p for p in (B.ensure_service(8321, ["采集台/web_capture.py", "--no-browser", "--host", "127.0.0.1", "--port", "8321"],
                                             "/api/traj/calib/delete/preview?id=x"),) if p]
    EV.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%H%M%S")
    PID = "双目-_del_ui_" + stamp
    SID = "_del_ui_sess_" + stamp
    prod = ROOT / "产物" / PID
    sess = ROOT / "数据" / "runs" / SID
    rec_root = ROOT / "数据" / "标定回收站"
    created_recs = []
    try:
        prod.mkdir(parents=True)
        import math
        base_cal = json.loads((ROOT / "产物" / "双目-20261216Tzuo-20261216Tyou-20261227-160840" / "calibration.json").read_text(encoding="utf-8"))
        Tv = base_cal["stereo"]["T_mm"]
        nT = math.sqrt(sum(float(v) * float(v) for v in Tv)) or 1.0
        base_cal["stereo"]["T_mm"] = [float(v) * 123.456 / nT for v in Tv]
        base_cal["stereo"]["baseline_mm"] = 123.456
        base_cal["stereo"]["rms_px"] = 0.4
        base_cal["created_at"] = "2026-12-26 22:00:00"
        base_cal["quality"] = {"intrinsics_from": {"L": "20261216Tzuo", "R": "20261216Tyou"}, "pairs_from": "_del_ui_" + stamp}
        (prod / "calibration.json").write_text(json.dumps(base_cal), encoding="utf-8")
        (sess / "raw" / "left").mkdir(parents=True)
        (sess / "raw" / "right").mkdir(parents=True)
        (sess / "session.json").write_text(json.dumps({"session_id": SID, "created_at": "2026-12-26T22:00:00+08:00",
                                                         "capture": {"sides": ["L", "R"], "shot_mode": "both"}}), encoding="utf-8")
        (sess / "calib").mkdir()
        real_cal = json.loads((ROOT / "数据" / "runs" / "20261226T1649shuang" / "calib" / "calibration.json").read_text(encoding="utf-8"))
        real_cal["created_at"] = "2026-12-26 22:00:00"
        real_cal["stereo"]["baseline_mm"] = 177.777
        (sess / "calib" / "calibration.json").write_text(json.dumps(real_cal), encoding="utf-8")

        B.ensure_browser()
        res = B.run_ops([
            {"op": "viewport", "width": 1400, "height": 950},
            {"op": "goto", "url": "http://127.0.0.1:8321/trajectory?session=20261226T1649shuang", "settle": 5000},
            {"op": "wait", "ms": 1000},
            {"op": "eval", "label": "pickProd", "js":
                "(()=>{const pv=" + json.dumps("product:" + PID) + ";const s=document.getElementById('selStereo');"
                "const o=[].slice.call(s.options).filter(x=>x.value===pv)[0];"
                "if(!o){s.value='';s.dispatchEvent(new Event('change'));return JSON.stringify({found:false,tail:document.getElementById('pickHint').textContent.slice(0,90),n:s.options.length});}"
                "s.value=pv;s.dispatchEvent(new Event('change'));const b=document.getElementById('btnDelStereo');"
                "return JSON.stringify({found:true,hidden:b.hidden,disabled:b.disabled,label:o.textContent.slice(0,60)});})()"},
            {"op": "shot", "path": str(EV / "01-轨迹页-删除按钮.png")},
            {"op": "click", "sel": "#btnDelStereo"},
            {"op": "wait", "ms": 800},
            {"op": "eval", "label": "dialog", "js":
                "JSON.stringify({mask:!document.getElementById('delMask').hidden,title:document.getElementById('delTitle').textContent,"
                "body:document.getElementById('delBody').textContent.slice(0,220)})"},
            {"op": "shot", "path": str(EV / "02-删除确认框.png")},
            {"op": "click", "sel": "#delCancel"},
            {"op": "wait", "ms": 300},
            {"op": "eval", "label": "canceled", "await": True, "js":
                "(async()=>{const r=await fetch('/api/traj/calib/delete/preview?id='+encodeURIComponent(" + json.dumps("product:" + PID) + "));"
                "const j=await r.json();return JSON.stringify({mask:document.getElementById('delMask').hidden,stillThere:!!(j&&j.ok)});})()"},
            {"op": "click", "sel": "#btnDelStereo"},
            {"op": "wait", "ms": 800},
            {"op": "click", "sel": "#delOk"},
            {"op": "wait", "ms": 2200},
            {"op": "eval", "label": "afterProd", "js":
                "JSON.stringify({mask:document.getElementById('delMask').hidden,"
                "still:[].slice.call(document.querySelectorAll('#selStereo option')).some(x=>x.value.indexOf('product:')===0&&x.value.indexOf('_del_ui_')>=0),"
                "hint:document.getElementById('pickHint').textContent.slice(0,80),"
                "sel:(document.getElementById('selStereo').selectedOptions[0]||{}).textContent||''})"},
            {"op": "shot", "path": str(EV / "03-删除产物标定后.png")},
            {"op": "goto", "url": "http://127.0.0.1:8321/trajectory?session=" + SID, "settle": 5000},
            {"op": "wait", "ms": 1000},
            {"op": "eval", "label": "toStereo", "js":
                "(()=>{const m=document.getElementById('selMode');m.value='stereo';m.dispatchEvent(new Event('change'));const s=document.getElementById('selStereo');const want='session:'+" + json.dumps(SID) + ";if([].slice.call(s.options).some(o=>o.value===want)){s.value=want;s.dispatchEvent(new Event('change'));}else{s.value='';}return s.value;})()"},
            {"op": "wait", "ms": 400},
            {"op": "eval", "label": "sessOwn", "js":
                "JSON.stringify({st:(document.getElementById('selStereo').selectedOptions[0]||{}).textContent||'',"
                "mode:document.getElementById('selMode').value,btnHidden:document.getElementById('btnDelStereo').hidden})"},
            {"op": "click", "sel": "#btnDelStereo"},
            {"op": "wait", "ms": 800},
            {"op": "eval", "label": "sessDialog", "js":
                "JSON.stringify({mask:!document.getElementById('delMask').hidden,body:document.getElementById('delBody').textContent.slice(0,200)})"},
            {"op": "shot", "path": str(EV / "04-删除会话自己的标定-确认.png")},
            {"op": "click", "sel": "#delOk"},
            {"op": "wait", "ms": 2500},
            {"op": "eval", "label": "afterSess", "js":
                "JSON.stringify({mask:document.getElementById('delMask').hidden,"
                "hint:document.getElementById('pickHint').textContent.slice(0,80),"
                "sel:(document.getElementById('selStereo').selectedOptions[0]||{}).textContent||'',"
                "opt:[].slice.call(document.querySelectorAll('#selSession option')).filter(o=>o.value===" + json.dumps(SID) + ").map(o=>o.textContent)[0]||''})"},
            {"op": "shot", "path": str(EV / "05-会话标定删完回到未标定.png")},
            {"op": "console"},
        ])
        with urllib.request.urlopen("http://127.0.0.1:8321/api/traj/sessions", timeout=20) as resp:
            ses = json.loads(resp.read().decode("utf-8")).get("sessions") or []
        sb = [x for x in ses if x.get("name") == SID]
        pp = json.loads(B.ev(res, "pickProd") or "{}")
        c.add("轨迹页：选中一份带基线的合成结果，出现「删除这份标定…」按钮且可点",
              pp.get("found") and pp.get("hidden") is False and pp.get("disabled") is False and "基线" in (pp.get("label") or ""), pp)
        dl = json.loads(B.ev(res, "dialog") or "{}")
        c.add("点它弹确认框：标题在、写明名字、基线 123.46 mm 与 RMS",
              dl.get("mask") and "123.46" in (dl.get("body") or "") and PID in (dl.get("body") or "") and "RMS" in (dl.get("body") or ""), dl)
        cj = json.loads(B.ev(res, "canceled") or "{}")
        c.add("点「取消」只关弹框、不删东西", cj.get("mask") is True and cj.get("stillThere") is True, cj)
        ap = json.loads(B.ev(res, "afterProd") or "{}")
        c.add("确认删除：产物文件夹没了、下拉里不再有它、页面提示已删除并进回收站",
              not prod.exists() and ap.get("still") is False and ap.get("mask") is True and "已删除" in (ap.get("hint") or ""), ap)
        rp = [p for p in rec_root.glob("*-" + PID)] if rec_root.is_dir() else []
        created_recs += rp
        c.add("回收站里留着这份产物与删除记录", bool(rp) and (rp[0] / "calibration.json").is_file() and (rp[0] / "删除记录.json").is_file(), [p.name for p in rp])
        so = json.loads(B.ev(res, "sessOwn") or "{}")
        c.add("新会话（自带双目标定）默认选中自己的标定，删除按钮可见", "自带双目" in (so.get("st") or "") and so.get("btnHidden") is False, so)
        sdl = json.loads(B.ev(res, "sessDialog") or "{}")
        c.add("删除会话自己的标定：确认框写明「照片一张不动」「会话会变回未标定」", sdl.get("mask") and "未标定" in (sdl.get("body") or ""), sdl)
        ase = json.loads(B.ev(res, "afterSess") or "{}")
        c.add("确认后：会话的 calib/calibration.json 没了、会话目录与照片目录还在",
              not (sess / "calib" / "calibration.json").exists() and (sess / "session.json").is_file() and (sess / "raw" / "left").is_dir(), ase)
        c.add("页面里这个会话变回「未标定」", bool(sb) and sb[0].get("calibrated") is False and "未标定" in (ase.get("opt") or ""), (sb[0].get("calibrated") if sb else None, ase.get("opt")))
        rs = [p for p in rec_root.glob("*-" + SID)] if rec_root.is_dir() else []
        created_recs += rs
        c.add("会话标定也进了回收站（带删除记录）", bool(rs) and (rs[0] / "calibration.json").is_file() and (rs[0] / "删除记录.json").is_file(), [p.name for p in rs])
        errs = [x for x in res.get("results") or [] if x.get("op") == "console"]
        c.add("轨迹页控制台零报错", not (errs and errs[-1].get("errors")), str((errs[-1].get("errors") if errs else [])[:2]))
    finally:
        shutil.rmtree(prod, ignore_errors=True)
        shutil.rmtree(sess, ignore_errors=True)
        for p in created_recs:
            shutil.rmtree(p, ignore_errors=True)
        for p in started:
            try: p.terminate()
            except Exception: pass


if __name__ == "__main__":
    import _browser as B

    class _C(B.Checks):
        def add(self, name, passed, detail=""):
            super().add(name, passed, detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False))

    c = _C()
    part_a(c)
    part_b(c)
    sys.exit(c.summary())
