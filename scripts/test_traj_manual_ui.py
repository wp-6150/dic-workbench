# -*- coding: utf-8 -*-
"""轨迹追踪 · 手动输入真值：真浏览器流程自测（由 scripts/test_traj_manual.py 调起）。

自起 8424 采集台服务 + 无头 Edge（已在跑就复用）；在 数据/runs 建临时合成双目会话，跑完删掉。
覆盖：未绑定会话出现「手动输入真值」卡 → 填读数 → 保存 → 开始追踪 → 千分表真值对照卡出现、
      逐步表理论值用相邻读数变化 → 刷新自动恢复 → 清除真值；控制台零报错；
      截图存 out/迭代57-轨迹手动真值/evidence/。
"""
from __future__ import annotations

import json
import shutil
import sys
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


def test_ui(tmp):
    import _browser as B
    import test_traj_stereo as TS
    class _C(B.Checks):
        def add(self, name, passed, detail=""):
            super().add(name, passed, detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False))
    c = _C()
    PORT = 8424
    SESS = "_mantest_ui"
    runs = ROOT / "数据" / "runs"
    evid = ROOT / "out" / "迭代57-轨迹手动真值" / "evidence"
    evid.mkdir(parents=True, exist_ok=True)
    store_file = ROOT / "data" / "traj_gauge_manual.json"
    had_store = store_file.is_file()
    old_store = store_file.read_bytes() if had_store else None
    td = Path(tmp) / "ui_mk"
    shutil.rmtree(td, ignore_errors=True)
    d, truth, cal, (cols, rows) = TS.make_stereo_session(td, name=SESS, n_frames=4)
    dst = runs / SESS
    shutil.rmtree(dst, ignore_errors=True)
    shutil.move(str(d), str(dst))
    vals = [round(-float(np.mean(tr["P"][:, 1])), 3) for tr in truth]
    started = []
    br = None
    try:
        started = [p for p in (B.ensure_service(PORT, ["采集台/web_capture.py", "--no-browser", "--host", "127.0.0.1", "--port", str(PORT)], "/trajectory"),) if p]
        br = B.ensure_browser()
        base = "http://127.0.0.1:%d" % PORT
        url = base + "/trajectory?session=" + SESS
        text_js = json.dumps("\n".join("%.3f" % v for v in vals))
        READY_JS = "(typeof S!=='undefined'&&S.data&&S.data.gauge&&S.data.gauge.available)?'DONE':'WAIT'"
        res = B.run_ops([
            {"op": "viewport", "width": 1400, "height": 1000},
            {"op": "goto", "url": url, "settle": 3500},
            {"op": "wait", "ms": 900},
            {"op": "eval", "label": "init", "js":
                "JSON.stringify({card:!document.getElementById('cardManual').hidden,need:document.getElementById('manualNeed').textContent,"
                "ta:document.getElementById('inManualTruth').value,status:document.getElementById('manualStatus').textContent,"
                "gaugeInfo:!!S.gaugeInfo,label:document.getElementById('selSession').selectedOptions[0].textContent.slice(-40)})"},
            {"op": "shot", "path": str(evid / "01-未绑定会话-手动真值卡.png")},
            {"op": "eval", "label": "fill", "js":
                "(()=>{const ta=document.getElementById('inManualTruth');ta.value=" + text_js + ";"
                "ta.dispatchEvent(new Event('input',{bubbles:true}));return document.getElementById('manualStatus').textContent;})()"},
            {"op": "click", "sel": "#btnManualSave"},
            {"op": "wait", "ms": 800},
            {"op": "eval", "label": "saved", "js":
                "JSON.stringify({avail:!!(S.manual&&S.manual.available),n:(S.manual&&S.manual.values||[]).length,"
                "status:document.getElementById('manualStatus').textContent,label:document.getElementById('selSession').selectedOptions[0].textContent.slice(-20)})"},
            {"op": "shot", "path": str(evid / "02-已保存手动真值.png")},
            {"op": "click", "sel": "#btnRun"},
            {"op": "wait", "ms": 7000},
            {"op": "eval", "label": "ready", "js": READY_JS},
            {"op": "eval", "label": "after", "js":
                "(()=>{if(typeof S==='undefined'||!S.data)return JSON.stringify({none:true});const d=S.data,g=d.gauge||{},st=S.steps&&S.steps[0];"
                "const rows=[...document.querySelectorAll('#tblGaugeBody tr')];"
                "return JSON.stringify({ok:d.ok,gaugeAvail:!!g.available,manual:!!g.manual,nComp:(g.summary||{}).n_compared,"
                "cardGauge:!document.getElementById('cardGauge').hidden,cardTrack:document.getElementById('cardTrack').hidden,cardBoards:document.getElementById('cardBoards').hidden,"
                "cardSteps:!document.getElementById('cardSteps').hidden,rows:rows.length,"
                "meta:document.getElementById('gaugeMeta').textContent.slice(0,60),stats:document.getElementById('gaugeStats').textContent.slice(0,120),"
                "calib:document.getElementById('gaugeCalib').textContent.slice(0,120),"
                "stepTheory:st?st.theoryAbs:null,stepDiff:st&&st.rows?st.rows.find(r=>r.k<0).diff:null,"
                "roTheory:document.getElementById('roTheory').textContent,roDiff:document.getElementById('roDiff').textContent.slice(0,60),"
                "theoryRows:document.querySelectorAll('#tblStepBody tr').length,"
                "say:document.getElementById('pickHint').textContent.slice(0,80)});})()"},
            {"op": "shot", "path": str(evid / "03-手动真值对照结果.png")},
            {"op": "eval", "label": "scrollG", "js": "(()=>{const e=document.getElementById('cardGauge');window.scrollTo(0,e.offsetTop-70);return String(e.offsetTop);})()"},
            {"op": "wait", "ms": 400},
            {"op": "shot", "path": str(evid / "05-千分表真值对照卡.png")},
            {"op": "goto", "url": url, "settle": 3500},
            {"op": "wait", "ms": 1200},
            {"op": "eval", "label": "reload", "js":
                "(()=>{const d=S.data||{},g=d.gauge||{};return JSON.stringify({hasData:!!S.data,gaugeAvail:!!g.available,manual:!!g.manual,"
                "cardGauge:!document.getElementById('cardGauge').hidden,ta:document.getElementById('inManualTruth').value.split('\\n').length,"
                "status:document.getElementById('manualStatus').textContent.slice(0,50)});})()"},
            {"op": "shot", "path": str(evid / "04-刷新后自动恢复.png")},
            {"op": "click", "sel": "#btnManualClear"},
            {"op": "wait", "ms": 800},
            {"op": "eval", "label": "cleared", "js":
                "JSON.stringify({avail:!!(S.manual&&S.manual.available),ta:document.getElementById('inManualTruth').value,"
                "status:document.getElementById('manualStatus').textContent,label:document.getElementById('selSession').selectedOptions[0].textContent.slice(-20)})"},
            {"op": "console"},
        ])
        if B.ev(res, "ready") != "DONE":
            res2 = B.run_ops([{"op": "wait", "ms": 8000}, {"op": "eval", "label": "ready", "js": READY_JS}])
            ready = B.ev(res2, "ready")
        else:
            ready = "DONE"
        init = json.loads(B.ev(res, "init") or "{}")
        c.add("未绑定真值的会话：出现「手动输入真值」卡，提示本会话帧数、没有千分表绑定",
              init.get("card") is True and "双目 4 对" in (init.get("need") or "") and init.get("gaugeInfo") is False, init)
        fill = B.ev(res, "fill") or ""
        c.add("填 4 条后状态提示条数对得上（还没保存）", "已填 4 条" in fill and "需要 4 条" in fill, fill)
        saved = json.loads(B.ev(res, "saved") or "{}")
        c.add("点「保存真值」：存下 4 条、状态写明已保存、会话下拉标「手动真值」",
              saved.get("avail") and saved.get("n") == 4 and "已保存手动真值" in (saved.get("status") or "")
              and "手动真值" in (saved.get("label") or ""), saved)
        c.add("点「开始追踪」算出带手动真值对照的结果", ready == "DONE", ready)
        after = json.loads(B.ev(res, "after") or "{}")
        exp_theory = abs(vals[1] - vals[0])
        c.add("千分表真值对照卡出现、三视图卡与棋盘格卡收起、逐帧对照表 4 行",
              after.get("gaugeAvail") and after.get("manual") and after.get("cardGauge") and after.get("cardTrack")
              and after.get("cardSteps") and after.get("rows") == 4 and after.get("cardBoards") is True, (after.get("rows"), after.get("cardBoards")))
        c.add("对照口径：n_compared=3（参考帧不算）", after.get("nComp") == 3, after.get("nComp"))
        c.add("逐步表理论值 = 相邻两帧读数变化（|%.3f-%.3f|）" % (vals[1], vals[0]),
              after.get("stepTheory") is not None and abs(after.get("stepTheory") - exp_theory) < 1e-6
              and "理论" in (after.get("roTheory") or ""), after.get("stepTheory"))
        c.add("逐步表有差异值、当前步读数条显示理论/差异", after.get("stepDiff") is not None and "差异" in (after.get("roDiff") or ""),
              (after.get("stepDiff"), after.get("roDiff")))
        c.add("卡片说明写出手动真值，标定/统计/图都填上",
              "手动输入真值" in (after.get("meta") or "") and "最大 |差值|" in (after.get("stats") or "")
              and "重投影中位数" in (after.get("calib") or ""), (after.get("meta"), after.get("calib")))
        reload = json.loads(B.ev(res, "reload") or "{}")
        c.add("刷新页面：手动真值自动带出，上次对照结果自动恢复",
              reload.get("hasData") and reload.get("gaugeAvail") and reload.get("manual") and reload.get("cardGauge")
              and reload.get("ta") == 4, reload)
        cleared = json.loads(B.ev(res, "cleared") or "{}")
        c.add("点「清除真值」：手动真值清掉、框里清空、下拉不再标手动真值",
              cleared.get("avail") is False and cleared.get("ta") == "" and "手动真值" not in (cleared.get("label") or ""), cleared)
        with urllib.request.urlopen(base + "/api/traj/gauge/manual?session=" + SESS, timeout=10) as rr:
            mj = json.loads(rr.read().decode("utf-8"))
        c.add("服务端也确实清掉了手动真值", mj.get("available") is False)
        errs = []
        for x in (res.get("results") or []):
            if x.get("op") == "console":
                errs += x.get("errors") or []
        errs += res.get("pageErrors") or []
        c.add("整个流程控制台零报错 / 零页面异常", not errs, errs[:3])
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
        shutil.rmtree(dst, ignore_errors=True)
        shutil.rmtree(td, ignore_errors=True)
        try:
            (ROOT / "数据" / "traj" / "_last" / (SESS + ".json")).unlink()
        except OSError:
            pass
        try:
            if had_store:
                store_file.write_bytes(old_store)
            elif store_file.is_file():
                store_file.unlink()
        except OSError:
            pass
    return rc
