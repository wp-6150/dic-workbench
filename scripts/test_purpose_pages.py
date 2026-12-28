# -*- coding: utf-8 -*-
"""迭代59 自测：拍照页「这组照片用于什么实验？」对话框 + 轨迹追踪/挠度对比独立页面。

A 接口与落盘（假相机 Hub + Flask test_client，不碰真相机、不写真实数据目录）：
  - /api/purpose_choices 五个选项
  - 带用途开始会话 → 写进 session.json，状态快照里能看到
  - 不带用途 / 乱写用途 → 兼容老调用，purpose 记 null
  - session_purpose.annotate：选过用途的会话按写的标；没选过的老会话照旧按文件/绑定推断
B 真浏览器（8770 工作台 + 8321 采集台，已在跑就复用）：
  - 采集台首页三个入口：数据处理 / 轨迹追踪 / 挠度对比
  - 点「开始会话」先弹对话框；五个选项；取消能关；选一个才发 /api/session/start（带 purpose）
  - /bridge 是挠度对比独立页，表单与「计算对比」按钮都在
  - 工作台侧栏有 数据处理 / 轨迹追踪 / 挠度对比 三个入口
  - 数据处理页会话卡片带【用途】前缀；轨迹页双目标定来源把基线写在最前、且不再列出已清理的重复产物
C 免窗口启动器：工作台已在跑时不重复起第二份，只记日志

跑法：.venv\\Scripts\\python.exe scripts/test_purpose_pages.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "采集台"))
sys.path.insert(0, str(ROOT / "scripts"))

import session_purpose as SP  # noqa: E402
import web_capture as WC  # noqa: E402

EV = ROOT / "out" / "迭代59-干净入口与用途标注" / "evidence"


def _fake_hub(out_root):
    caps = [WC.FakeCap(0), WC.FakeCap(1)]
    sides = list(WC.PROFILE.sides)
    idxs = [0, 1]
    infos = [{"side": s, "index": i, "width": 640, "height": 480, "fourcc_readback": "MJPG",
              "fps_measured": 23.0, "brightness": 90.0 + i * 20, "brightness_ripple_pct": 0.2,
              "exposure_raw": None, "gain_raw": None, "wb_raw": None}
             for s, i in zip(sides, idxs)]
    hub = WC.Hub(caps, sides, idxs, infos, Path(out_root), note="purpose-test")
    hub.start()
    return hub


def part_a(c):
    tmp = Path(tempfile.mkdtemp(prefix="dic_purpose_"))
    hub = _fake_hub(tmp)
    try:
        cl = WC.create_app(hub).test_client()
        r = cl.get("/api/purpose_choices").get_json()
        labels = [x["label"] for x in r["choices"]]
        c.add("用途选项 5 个：双目标定 / 单目标定 / 轨迹追踪 / 挠度测定 / 其他",
              labels == ["双目标定", "单目标定", "轨迹追踪", "挠度测定", "其他"]
              and any("基线" in x["desc"] for x in r["choices"]), labels)

        r1 = cl.post("/api/session/start", json={"purpose": {"key": "calib", "label": "双目标定", "note": "3 mm 靶子"}}).get_json()
        d1 = Path(r1.get("dir") or "")
        sj1 = json.loads((d1 / "session.json").read_text(encoding="utf-8")) if (d1 / "session.json").is_file() else {}
        snap = cl.get("/api/state").get_json()
        sess = snap.get("session") or {}
        c.add("带用途开始会话：返回里带 purpose，session.json 记下，状态快照也能看到",
              r1.get("ok") and r1.get("purpose", {}).get("label") == "双目标定"
              and (sj1.get("purpose") or {}).get("key") == "calib"
              and (sj1.get("purpose") or {}).get("note") == "3 mm 靶子"
              and (sess.get("purpose") or {}).get("label") == "双目标定",
              (r1.get("purpose"), sj1.get("purpose"), sess.get("purpose")))
        cl.post("/api/capture")
        cl.post("/api/session/end")

        r1c = cl.post("/api/session/start", json={"purpose": {"key": "calib", "label": "双目标定", "note": "带内外参"},
              "calib": {"left_intr": "20261216Tzuo", "right_intr": "20261216Tyou", "extr_from": "20261224T1710shuang"}}).get_json()
        sj1c = json.loads((Path(r1c["dir"]) / "session.json").read_text(encoding="utf-8"))
        c.add("开始会话可带内外参来源：session.json 记下 calib_choice（左内参/右内参/外参来源）",
              r1c.get("ok") and sj1c.get("calib_choice") == {"left_intr": "20261216Tzuo", "right_intr": "20261216Tyou", "extr_from": "20261224T1710shuang"},
              (r1c.get("calib"), sj1c.get("calib_choice")))
        cl.post("/api/session/end")

        card = SP.annotate({"name": d1.name}, root=tmp)
        c.add("选过用途的会话：会话名以【双目标定】打头",
              card["name_display"] == "【双目标定】" + d1.name
              and card["purpose"] == "calib" and card["purpose_label"] == "双目标定", card)

        r2 = cl.post("/api/session/start", json={}).get_json()
        sj2 = json.loads((Path(r2["dir"]) / "session.json").read_text(encoding="utf-8"))
        sess2 = (cl.get("/api/state").get_json().get("session") or {})
        c.add("不带用途开始会话（老调用）：照常成功，purpose 记 null",
              r2.get("ok") and sj2.get("purpose") is None and sess2.get("purpose") is None,
              (r2.get("ok"), sj2.get("purpose"), sess2.get("purpose")))
        cl.post("/api/session/end")

        r3 = cl.post("/api/session/start", json={"purpose": {"key": "不认识的", "label": "x"}}).get_json()
        sj3 = json.loads((Path(r3["dir"]) / "session.json").read_text(encoding="utf-8"))
        c.add("乱写用途不报错，但不会把脏值记进去", r3.get("ok") and sj3.get("purpose") is None, sj3.get("purpose"))
        cl.post("/api/session/end")

        old = tmp / "20260101T000000_L0R2"
        (old / "calib").mkdir(parents=True)
        (old / "calib" / "calibration.json").write_text("{}", encoding="utf-8")
        card2 = SP.annotate({"name": old.name}, root=tmp)
        c.add("没选过用途的老会话：照旧按文件推断（有标定 → 【标定】）",
              card2["name_display"].startswith("【标定】") and card2["purpose"] == "calib", card2)
    finally:
        try:
            hub.close_session(silent=True)
        except Exception:
            pass
        hub.stop()
        shutil.rmtree(tmp, ignore_errors=True)


def part_b(c):
    import _browser as B
    started = [p for p in (
        B.ensure_service(8321, ["采集台/web_capture.py", "--no-browser", "--host", "127.0.0.1", "--port", "8321"],
                         "/api/purpose_choices"),
        B.ensure_service(8770, ["app/server.py", "--host", "127.0.0.1", "--port", "8770"], "/api/health"),
    ) if p]
    try:
        B.ensure_browser()
        EV.mkdir(parents=True, exist_ok=True)
        res = B.run_ops([
            {"op": "viewport", "width": 1366, "height": 900},
            {"op": "goto", "url": "http://127.0.0.1:8321/", "settle": 2500},
            {"op": "eval", "label": "nav", "js":
                "JSON.stringify([...document.querySelectorAll('header a.hlink')].map(a=>a.getAttribute('href')))"},
            {"op": "click", "sel": "#btnStart"},
            {"op": "wait", "ms": 500},
            {"op": "eval", "label": "dlg", "js":
                "JSON.stringify({open:!document.getElementById('purposeMask').hidden,"
                "title:document.getElementById('purposeTitle').textContent,"
                "picks:[...document.querySelectorAll('#purposePicks .pick')].map(b=>b.textContent),"
                "note:!!document.getElementById('purposeNote')})"},
            {"op": "shot", "path": str(EV / "01-拍照页-用途对话框.png")},
            {"op": "click", "sel": "#purposeCancel"},
            {"op": "wait", "ms": 300},
            {"op": "eval", "label": "closed", "js": "String(document.getElementById('purposeMask').hidden)"},
            {"op": "click", "sel": "#btnStart"},
            {"op": "wait", "ms": 600},
            {"op": "click", "sel": "#purposePicks .pick:nth-child(1)"},
            {"op": "wait", "ms": 250},
            {"op": "eval", "label": "stereoPick", "js":
                "JSON.stringify({open:!document.getElementById('purposeMask').hidden,wrapHidden:document.getElementById('purposeCalWrap').hidden,"
                "extrHidden:document.getElementById('purposeExtrRow').hidden,inL:document.getElementById('purposeInL').value,"
                "inR:document.getElementById('purposeInR').value,goOff:document.getElementById('purposeGo').disabled,"
                "order:(document.getElementById('purposePicks').compareDocumentPosition(document.getElementById('purposeCalWrap'))&4)!==0})"},
            {"op": "click", "sel": "#purposePicks .pick:nth-child(2)"},
            {"op": "wait", "ms": 250},
            {"op": "eval", "label": "monoPick", "js":
                "JSON.stringify({wrapHidden:document.getElementById('purposeCalWrap').hidden,hint:document.getElementById('purposeCalHint').textContent,goOff:document.getElementById('purposeGo').disabled})"},
            {"op": "click", "sel": "#purposePicks .pick:nth-child(3)"},
            {"op": "wait", "ms": 250},
            {"op": "eval", "label": "trajPick", "js":
                "JSON.stringify({wrapHidden:document.getElementById('purposeCalWrap').hidden,extrHidden:document.getElementById('purposeExtrRow').hidden,"
                "extrOpts:[...document.getElementById('purposeExtr').options].map(o=>o.value),goOff:document.getElementById('purposeGo').disabled})"},
            {"op": "click", "sel": "#purposePicks .pick:nth-child(1)"},
            {"op": "wait", "ms": 250},
            {"op": "shot", "path": str(EV / "02-拍照页-选完用途再选内外参.png")},
            {"op": "click", "sel": "#purposeGo"},
            {"op": "wait", "ms": 1500},
            {"op": "eval", "label": "afterPick", "js":
                "JSON.stringify({mask:document.getElementById('purposeMask').hidden,"
                "msg:document.getElementById('msg').textContent,cls:document.getElementById('msg').className})"},
            {"op": "goto", "url": "http://127.0.0.1:8770/bridge", "settle": 3500},
            {"op": "eval", "label": "bridge", "js":
                "JSON.stringify({title:document.title,hasCalib:!!document.querySelector('#bridge-box-lab5 [data-b=calib]'),"
                "hasSess:!!document.querySelector('#bridge-box-lab5 [data-b=sess]'),"
                "run:(document.querySelector('#bridge-box-lab5 [data-b=run]')||{}).textContent||'',"
                "empty:(document.querySelector('#bridge-box-lab5 .empty')||{}).textContent||''})"},
            {"op": "shot", "path": str(EV / "03-挠度对比独立页.png")},
            {"op": "goto", "url": "http://127.0.0.1:8770/", "settle": 3500},
            {"op": "eval", "label": "sidebar", "js":
                "JSON.stringify({ext:[...document.querySelectorAll('.nav-i[data-ext]')].map(e=>e.dataset.ext),"
                "bridge:[...document.querySelectorAll('a.nav-i')].map(a=>a.getAttribute('href'))})"},
            {"op": "shot", "path": str(EV / "04-工作台侧栏工具入口.png")},
            {"op": "goto", "url": "http://127.0.0.1:8321/process", "settle": 5000},
            {"op": "eval", "label": "proc", "js":
                "JSON.stringify({links:[...document.querySelectorAll('header a.link')].map(a=>a.getAttribute('href')),"
                "tagged:[...document.querySelectorAll('.nm')].map(e=>e.textContent).filter(t=>t.indexOf('【')===0).length,"
                "opts:[...document.querySelectorAll('#sess option')].map(o=>o.textContent.trim()).filter(t=>t.indexOf('【')===0).length})"},
            {"op": "goto", "url": "http://127.0.0.1:8321/trajectory?session=20261226T1649shuang", "settle": 5000},
            {"op": "wait", "ms": 800},
            {"op": "eval", "label": "traj", "js":
                "JSON.stringify({links:[...document.querySelectorAll('header a.link')].map(a=>a.getAttribute('href')),"
                "st:(document.getElementById('selStereo')||{}).selectedOptions?document.getElementById('selStereo').selectedOptions[0].textContent:'',"
                "opts:[...document.querySelectorAll('#selStereo option')].map(o=>o.textContent),"
                "sess:(document.getElementById('selSession')||{}).selectedOptions?document.getElementById('selSession').selectedOptions[0].textContent:''})"},
            {"op": "shot", "path": str(EV / "05-轨迹页-标定来源标签.png")},
            {"op": "console"},
        ])
        nav = json.loads(B.ev(res, "nav") or "[]")
        c.add("采集台首页顶部有 数据处理 / 轨迹追踪 / 挠度对比 三个入口",
              "/process" in nav and "/trajectory" in nav and any("/bridge" in x for x in nav), nav)
        dlg = json.loads(B.ev(res, "dlg") or "{}")
        picks = dlg.get("picks") or []
        c.add("点「开始会话」先弹「这组照片用于什么实验？」：标题在、五个选项、有备注框",
              dlg.get("open") and "这组照片用于什么实验" in (dlg.get("title") or "") and len(picks) == 5
              and any("双目标定" in p for p in picks) and any("基线" in p for p in picks) and dlg.get("note") is True, dlg)
        c.add("点「取消」能关掉对话框、不会开始会话", B.ev(res, "closed") == "true", B.ev(res, "closed"))
        sp = json.loads(B.ev(res, "stereoPick") or "{}")
        c.add("先选用途再选内外参：双目标定只让选左右内参（外参/基线这次自己解，不用选）",
              sp.get("open") is True and sp.get("wrapHidden") is False and sp.get("extrHidden") is True
              and sp.get("inL") == "20261216Tzuo" and sp.get("inR") == "20261216Tyou"
              and sp.get("goOff") is False and sp.get("order") is True, sp)
        mp = json.loads(B.ev(res, "monoPick") or "{}")
        c.add("单目标定：这次要解内参，不显示内参/外参选择（整块收起），提示写明原因",
              mp.get("wrapHidden") is True and "单目标定" in (mp.get("hint") or "") and mp.get("goOff") is False, mp)
        tp = json.loads(B.ev(res, "trajPick") or "{}")
        c.add("轨迹追踪/挠度测定：内参和四项外参来源（自动+四个双目会话）都能选",
              tp.get("wrapHidden") is False and tp.get("extrHidden") is False
              and len(tp.get("extrOpts") or []) == 5 and tp.get("extrOpts", ["x"])[0] == "" and tp.get("goOff") is False, tp)
        ap = json.loads(B.ev(res, "afterPick") or "{}")
        c.add("选用途→（按需选内外参）→点「开始拍摄」才提交：对话框收起、页面给出结果提示（没相机时如实报原因）",
              ap.get("mask") is True and bool(ap.get("msg")) and "show" in (ap.get("cls") or ""), ap)
        br = json.loads(B.ev(res, "bridge") or "{}")
        c.add("挠度对比独立页（/bridge）：表单的标定来源、试验会话、计算对比按钮都在",
              br.get("hasCalib") and br.get("hasSess") and br.get("run") == "计算对比", br)
        sb = json.loads(B.ev(res, "sidebar") or "{}")
        c.add("工作台侧栏有 数据处理 / 轨迹追踪 / 挠度对比 三个独立入口",
              "/process" in (sb.get("ext") or []) and "/trajectory" in (sb.get("ext") or [])
              and "/bridge" in (sb.get("bridge") or []), sb)
        pr = json.loads(B.ev(res, "proc") or "{}")
        c.add("数据处理页顶部有工具导航、会话名带【用途】前缀",
              "/trajectory" in (pr.get("links") or []) and any("/bridge" in x for x in (pr.get("links") or []))
              and pr.get("tagged", 0) > 0 and pr.get("opts", 0) > 0, pr)
        tr = json.loads(B.ev(res, "traj") or "{}")
        opts = tr.get("opts") or []
        c.add("轨迹页双目标定来源：基线写在选项最前；只剩在用的，已清理的重复产物不再出现",
              bool(opts) and all(o.startswith("基线 ") for o in opts)
              and not any("20261226-152446" in o or "20261226-164129" in o or "20261224-213529" in o for o in opts)
              and any("199.01" in o for o in opts), opts[:4])
        errs = [x for x in res.get("results") or [] if x.get("op") == "console"]
        c.add("三个页面控制台零报错", not (errs and errs[-1].get("errors")),
              str((errs[-1].get("errors") if errs else [])[:2]))
    finally:
        for p in started:
            try:
                p.terminate()
            except Exception:
                pass


def part_c(c):
    py = ROOT / ".venv" / "Scripts" / "python.exe"
    env = dict(os.environ)
    env["DIC_NO_BROWSER"] = "1"
    log = ROOT / "数据" / "日志" / "工作台.log"
    before = log.stat().st_size if log.is_file() else 0
    r = subprocess.run([str(py), str(ROOT / "启动" / "隐藏启动.py")], cwd=str(ROOT), env=env,
                       capture_output=True, text=True, timeout=60)
    tail = log.read_text(encoding="utf-8")[-400:] if log.is_file() else ""
    c.add("免窗口启动器：工作台已在跑时不重复起第二份，只记一行日志、返回 0",
          r.returncode == 0 and log.stat().st_size >= before and "已经在运行" in tail, tail[-120:])


if __name__ == "__main__":
    import _browser as B

    class _C(B.Checks):
        def add(self, name, passed, detail=""):
            super().add(name, passed, detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False))

    c = _C()
    part_a(c)
    part_b(c)
    part_c(c)
    sys.exit(c.summary())
