# -*- coding: utf-8 -*-
"""实验五 · 挠度对比的真浏览器回归（隔离数据根 + 合成双目会话，8103 端口）。

覆盖：侧栏第五个实验入口 → 实验五页 → 工具页挠度对比面板（选标定来源/试验会话、改格子规格、逐级填表读数、
点计算对比得到逐级对照表与两张曲线图）→ 导出接口返回真正的 xlsx；控制台零报错。
不改真实 dic.db / 数据/runs；跑完关服务、删临时目录。

用法：  .venv/Scripts/python.exe scripts/test_bridge_ui.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

from _browser import ROOT, Checks, ensure_browser, ev, run_ops, say
from test_bridge import COLS, ROWS, SQ, TRUE, DIAL0, GAUGE_ERR, build_session, make_calib, make_rows

PORT = 8103
SHOTS = os.path.join(ROOT, "out", "迭代47-实验五挠度对比", "evidence")
SID = "20261230T120000_bridge"
CID = "20261230T110000_calib"


def wait_http(url, seconds=45):
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def call(base, path, method="GET", body=None, timeout=150):
    data, headers = None, {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            try:
                return r.status, json.loads(raw.decode("utf-8")), dict(r.headers)
            except Exception:
                return r.status, raw, dict(r.headers)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8") or "null"), dict(e.headers)
        except Exception:
            return e.code, None, dict(e.headers)


def main():
    os.makedirs(SHOTS, exist_ok=True)
    base = os.path.join(ROOT, "out", "_test_tmp", "bridgeui_%d" % os.getpid())
    if os.path.isdir(base):
        shutil.rmtree(base)
    os.makedirs(base)
    runs = os.path.join(base, "runs")
    os.makedirs(os.path.join(runs, CID, "calib"))
    with open(os.path.join(runs, CID, "calib", "calibration.json"), "w", encoding="utf-8") as f:
        json.dump(make_calib(), f, ensure_ascii=False)
    build_session(os.path.join(runs, SID))
    env = dict(os.environ, DIC_DATA_ROOT=base, DIC_RUNS_ROOT=runs, PYTHONIOENCODING="utf-8")
    py = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
    if not os.path.isfile(py):
        py = sys.executable
    log = open(os.path.join(base, "server.log"), "w", encoding="utf-8")
    proc = subprocess.Popen([py, "app/server.py", "--port", str(PORT)], cwd=ROOT, env=env,
                            stdout=log, stderr=subprocess.STDOUT)
    browser = None
    c = Checks()
    try:
        U = "http://127.0.0.1:%d" % PORT
        if not wait_http(U + "/api/settings"):
            raise SystemExit("[失败] 隔离服务 8103 没起来，看 %s" % log.name)

        # —— 先验接口 ——
        st, j, _h = call(U, "/api/bridge/sessions")
        c.add("会话列表里认得合成试验会话与合成标定来源",
              st == 200 and any(s["id"] == SID and s["n_pairs"] == len(TRUE) for s in j.get("sessions", []))
              and any(x["id"] == CID for x in j.get("calibs", [])), "%s %s" % (st, str(j)[:160]))
        rows = make_rows()
        payload = {"session": SID, "calib_session": CID, "board": {"cols": COLS, "rows": ROWS, "square_mm": SQ},
                   "dial_dir": 1, "ref_pair": "P0001", "rows": rows}
        t0 = time.time()
        st, j, _h = call(U, "/api/bridge/analyze", "POST", payload)
        ok200 = st == 200 and isinstance(j, dict) and j.get("ok")
        c.add("分析接口 200 且 9 级都算成", ok200 and len(j.get("stages", [])) == 9,
              "HTTP %s，%.1f 秒" % (st, time.time() - t0))
        if ok200:
            worst = max(abs(a["cam_down_mm"] - d) for a, d in zip(j["stages"], TRUE))
            c.add("接口算出的相机挠度与合成真值一致（误差 < 0.05 mm）", worst < 0.05, "最大误差 %.4f mm" % worst)
            ex, raw, hd = call(U, "/api/bridge/export", "POST", dict(j, session=SID, calib_session=CID))
            c.add("导出接口返回真正的 xlsx（PK 开头的二进制）",
                  ex == 200 and isinstance(raw, bytes) and raw[:2] == b"PK" and len(raw) > 1500,
                  "HTTP %s，%d 字节，%s" % (ex, len(raw) if isinstance(raw, bytes) else 0, hd.get("content-type")))
        st, j, _h = call(U, "/api/bridge/analyze", "POST", dict(payload, ref_pair="P9999"))
        c.add("0 点选不存在的照片：400 且给中文原因", st == 400 and "0 点" in str(j.get("detail")), str(j)[:100])

        # —— 再验界面 ——
        browser = ensure_browser()
        dials = [round(DIAL0 + TRUE[k] + GAUGE_ERR[k], 3) for k in range(len(TRUE))]
        ops = [
            {"op": "viewport", "width": 1440, "height": 900},
            {"op": "goto", "url": U + "/#lab5", "settle": 3000},
            {"op": "reload", "settle": 2600},
            {"op": "eval", "label": "init", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));await w(1200);
                const on=document.querySelector('.view.on'); const wrap=document.querySelector('.lab-wrap[data-lab=\"lab5\"]');
                return JSON.stringify({view:on&&on.id, title:(document.getElementById('vtitle')||{}).textContent,
                  nav:[...document.querySelectorAll('.nav-i')].map(x=>x.dataset.v),
                  head:(wrap&&wrap.querySelector('.lab-head h2')||{}).textContent,
                  tabs:[...document.querySelectorAll('.lab-wrap[data-lab=\"lab5\"] .lab-tab')].map(t=>t.textContent.trim()),
                  wraps:document.querySelectorAll('.lab-wrap[data-lab]').length});})()"""},
            {"op": "eval", "label": "tools", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const tab=[...document.querySelectorAll('.lab-wrap[data-lab=\"lab5\"] .lab-tab')].find(t=>t.dataset.tab==='tools');
                tab.click(); await w(2500);
                const box=document.getElementById('bridge-box-lab5'); if(!box) return JSON.stringify({noBox:true});
                const q=s=>box.querySelector(s);
                const opts=el=>el?[...el.options].map(o=>o.value):[];
                return JSON.stringify({sess:opts(q('[data-b=\"sess\"]')), calib:opts(q('[data-b=\"calib\"]')),
                  inl:opts(q('[data-b=\"inl\"]')), inr:opts(q('[data-b=\"inr\"]')),
                  rows:box.querySelectorAll('tbody[data-b=\"tbody\"] tr').length,
                  cols:q('[data-b=\"cols\"]')&&q('[data-b=\"cols\"]').value,
                  sq:q('[data-b=\"sq\"]')&&q('[data-b=\"sq\"]').value,
                  ref:q('[data-b=\"ref\"]')&&q('[data-b=\"ref\"]').value});})()"""},
            {"op": "eval", "label": "run", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const dials=""" + json.dumps(dials) + """; const CID=""" + json.dumps(CID) + """;
                const box=document.getElementById('bridge-box-lab5'); const q=s=>box.querySelector(s);
                const setVal=(el,v,evn)=>{el.value=v;el.dispatchEvent(new Event(evn||'input',{bubbles:true}));};
                setVal(q('[data-b=\"cols\"]'),'7'); setVal(q('[data-b=\"rows\"]'),'5'); setVal(q('[data-b=\"sq\"]'),'3');
                setVal(q('[data-b=\"inl\"]'),CID,'change'); setVal(q('[data-b=\"inr\"]'),CID,'change');
                const trs=[...box.querySelectorAll('tbody[data-b=\"tbody\"] tr')];
                trs.forEach((tr,i)=>{ setVal(tr.querySelector('[data-r=\"dial\"]'), String(dials[i]));
                  if(i>=6){ const sel=tr.querySelector('[data-r=\"phase\"]'); sel.value='unload'; sel.dispatchEvent(new Event('change',{bubbles:true})); }
                  if(i>0) setVal(tr.querySelector('[data-r=\"load\"]'), String(5*Math.min(i,5))); });
                await w(150); q('[data-b=\"run\"]').click();
                const t0=Date.now();
                while(Date.now()-t0<150000){ const out=box.querySelector('[data-b=\"out\"]');
                  const msg=q('[data-b=\"msg\"]').textContent||'';
                  if(out&&out.querySelector('tbody tr')&&out.querySelector('canvas.annot-sheet')) break;
                  if(msg.indexOf('计算中')<0&&msg&&!/^算好了/.test(msg)) break; await w(500); }
                const out=box.querySelector('[data-b=\"out\"]');
                const tables=out?[...out.querySelectorAll('table')]:[];
                const rows=tables.length?[...tables[0].querySelectorAll('tbody tr')].map(tr=>[...tr.cells].map(td=>td.textContent.trim())):[];
                const heads=tables.map(t=>(t.querySelector('thead')||{}).textContent||'');
                const detail=(tables[1]||{}).textContent||'';
                const cans=out?[...out.querySelectorAll('canvas[data-b=\"c1\"],canvas[data-b=\"c2\"]')].map(x=>({w:x.width,h:x.height})):[];
                const sh=out?out.querySelector('canvas.annot-sheet'):null;
                const sheet=sh?{w:sh.width,h:sh.height,n:(out._annotSheet?out._annotSheet.stages.length:0),rects:(out._annotSheet?out._annotSheet.rects.length:0),caps:(out._annotSheet?out._annotSheet.stages.map(r=>'第'+r.no+'级 '+r.pair+' x='+(r.annot&&r.annot.target?r.annot.target.x_mm:'')+' cam='+(r.cam_down_mm==null?'':Number(r.cam_down_mm).toFixed(3))):[])}:null;
                const layout=(sh&&tables[0])?{sameCard:sh.closest('.card')===tables[0].closest('.card'),leftOfTable:sh.getBoundingClientRect().right<=tables[0].getBoundingClientRect().left+2}:null;
                const secT=out?[...out.querySelectorAll('.sec-t h2')].map(h=>h.textContent):[];
                return JSON.stringify({msg:q('[data-b=\"msg\"]').textContent, n:rows.length, rows, heads, detail, cans, sheet, layout, secT,
                  xls:!q('[data-b=\"xls\"]').disabled, sum:(out&&out.querySelector('p.tiny')||{}).textContent||''});})()"""},
            {"op": "shot", "path": os.path.join(SHOTS, "01-实验五-挠度对比-算完.png")},
            {"op": "eval", "label": "scroll", "js": "(()=>{const o=document.querySelector('#bridge-box-lab5 [data-b=\"out\"]');if(o)o.scrollIntoView({block:'start'});return 1;})()"},
            {"op": "shot", "path": os.path.join(SHOTS, "02-实验五-逐级对照与曲线.png")},
            {"op": "eval", "label": "annotview", "js": "(()=>{const out=document.querySelector('#bridge-box-lab5 [data-b=\"out\"]');const h=out&&[...out.querySelectorAll('.sec-t h2')].find(x=>x.textContent.indexOf('标注图')>=0);if(h)h.scrollIntoView({block:'start'});return 1;})()"},
            {"op": "shot", "path": os.path.join(SHOTS, "03-实验五-标注图-合并总览.png")},
            {"op": "eval", "label": "lb", "js": "(()=>{const out=document.querySelector('#bridge-box-lab5 [data-b=\"out\"]');const cv=out&&out.querySelector('canvas.annot-sheet');const sh=out&&out._annotSheet;if(!cv||!sh||!sh.rects[4])return JSON.stringify({no:true});const c=sh.rects[4];const r=cv.getBoundingClientRect();const x=r.left+(c.x+c.w/2)*r.width/sh.W,y=r.top+(c.y+c.h/2)*r.height/sh.H;cv.dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:x,clientY:y}));const lb=document.getElementById('bridge-lb');const li=lb&&lb.querySelector('img');const open=!!lb&&lb.style.display!=='none';const a=li?li.getAttribute('src').length:0;if(li)li.click();const b=li?li.getAttribute('src').length:0;const cap=(lb&&lb.querySelector('div')||{}).textContent||'';return JSON.stringify({open,a,b,cap});})()"},
            {"op": "shot", "path": os.path.join(SHOTS, "04-实验五-标注图-点开放大.png")},
            {"op": "eval", "label": "lbclose", "js": "(()=>{const lb=document.getElementById('bridge-lb');if(lb)lb.click();return JSON.stringify({closed:!lb||lb.style.display==='none'});})()"},
            {"op": "eval", "label": "export", "await": True, "js": """(async()=>{
                const payload=""" + json.dumps(payload) + """;
                const r=await fetch('/api/bridge/analyze',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
                const j=await r.json();
                const e=await fetch('/api/bridge/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(j)});
                const b=await e.arrayBuffer(); const u=new Uint8Array(b);
                return JSON.stringify({an:r.status, ex:e.status, ct:e.headers.get('content-type'),
                  cd:e.headers.get('content-disposition'), bytes:u.length, pk:u[0]===80&&u[1]===75});})()"""},
            {"op": "console"},
        ]
        res = run_ops(ops)
        page_errors = res.get("pageErrors") or []
        init = json.loads(ev(res, "init") or "{}")
        c.add("侧栏有第五个实验入口 lab5", "lab5" in (init.get("nav") or []), str(init.get("nav")))
        c.add("#lab5 落在实验五页：标题与页头对、四个页签齐全、五块实验页都在",
              init.get("view") == "v-lab5" and init.get("title") == "实验五 · 挠度对比"
              and init.get("head") == "实验五 挠度对比" and init.get("tabs") == ["方案", "工具", "数据", "结论"]
              and init.get("wraps") == 5, str(init)[:220])
        tl = json.loads(ev(res, "tools") or "{}")
        c.add("工具页出现挠度对比面板：会话/标定/左右内参都能选，逐级表 9 行",
              SID in (tl.get("sess") or []) and CID in (tl.get("calib") or []) and tl.get("rows") == 9
              and tl.get("sq") == "3" and tl.get("ref") == "P0001"
              and (tl.get("inl") or [None])[0] == "" and CID in (tl.get("inl") or [])
              and CID in (tl.get("inr") or []), str(tl)[:300])
        rr = json.loads(ev(res, "run") or "{}")
        rows = rr.get("rows") or []
        c.add("点计算对比后出 9 行逐级对照表", rr.get("n") == 9, "msg=%s" % rr.get("msg"))
        if len(rows) == 9:
            def fv(i, k):
                try: return float(rows[i][k])
                except Exception: return None
            c.add("0 点行相机挠度 0.000、表位移 0.000", fv(0, 4) == 0.0 and fv(0, 6) == 0.0, str(rows[0]))
            c.add("最大一级相机挠度 ≈ 1.5 mm、表位移 1.51 mm、差值 −0.01 mm",
                  fv(5, 4) is not None and abs(fv(5, 4) - TRUE[5]) < 0.05 and abs(fv(5, 6) - 1.51) < 1e-6
                  and abs(fv(5, 7) + 0.01) < 0.02, str(rows[5]))
            c.add("阶段列：前 6 行加载、后 3 行卸载",
                  [rows[i][2] for i in range(9)] == ["加载"] * 6 + ["卸载"] * 3)
            c.add("摘要写着参与对比 8 级", "参与对比 8 级" in (rr.get("sum") or ""), (rr.get("sum") or "")[:120])
            heads = rr.get("heads") or []
            c.add("逐级对照表后还有「测头位置与选列明细」表：含测头中心/外接框、中心列、所选列、列均值、距离、权重、该列位移",
                  len(heads) == 2 and all(k in heads[1] for k in ("测头中心", "测头外接框", "中心列", "所选列", "缺列", "该列角点均值", "到测头水平距离", "权重", "该列竖向位移")),
                  str(heads)[:200])
            dt = rr.get("detail") or ""
            c.add("明细表里有测头中心坐标、三列角色（中心列/左邻列/右邻列）与权重 0.x",
                  "中心列" in dt and "左邻列" in dt and "右邻列" in dt and "0." in dt, dt[:120])
            c.add("选了左右内参来源后，结果里注明内参来源", ("内参：" in (rr.get("sum") or "")) and CID in (rr.get("sum") or ""), (rr.get("sum") or "")[-80:])
        sh = rr.get("sheet") or {}
        c.add("结果里 9 级合并成一张标注拼图（canvas，逐格带级号/照片/所求点 x/相机挠度）",
              any("标注图" in h for h in (rr.get("secT") or [])) and sh.get("w", 0) > 400 and sh.get("h", 0) > 800
              and sh.get("n") == 9 and sh.get("rects") == 9 and len(sh.get("caps") or []) == 9
              and "P0005" in str((sh.get("caps") or [""] * 9)[4]) and "cam=1.202" in str((sh.get("caps") or [""] * 9)[4]),
              "sheet=%s" % str(sh)[:200])
        lay = rr.get("layout") or {}
        c.add("标注图、逐级对照、测头选列明细合并在同一张卡里：左边是图、右边是两张数据表",
              lay.get("sameCard") is True and lay.get("leftOfTable") is True, str(lay))
        lb = json.loads(ev(res, "lb") or "{}")
        c.add("点拼图里某一格弹出该级大图（灯箱）；再点图片在整幅 / 局部放大之间切换",
              lb.get("open") is True and lb.get("a", 0) > 20000 and lb.get("b", 0) > 5000 and lb.get("a") != lb.get("b")
              and ("第 5 级" in (lb.get("cap") or "")) and ("所求点 x =" in (lb.get("cap") or "")),
              str(lb)[:200])
        lc = json.loads(ev(res, "lbclose") or "{}")
        c.add("点空白处关闭灯箱", lc.get("closed") is True, str(lc))
        cans = rr.get("cans") or []
        c.add("两张曲线图都画出来了（有像素宽高）", len(cans) == 2 and all(x.get("w", 0) > 100 and x.get("h", 0) > 50 for x in cans), str(cans))
        c.add("算完后「导出 Excel」按钮可点", rr.get("xls") is True)
        ex = json.loads(ev(res, "export") or "{}")
        c.add("页面里取分析结果再导出：200、xlsx 类型、PK 开头",
              ex.get("ex") == 200 and "spreadsheetml" in str(ex.get("ct")) and ex.get("pk") is True
              and "attachment" in str(ex.get("cd")), str(ex)[:200])
        c.add("控制台零报错", not page_errors, "报错 %d 条：%s" % (len(page_errors), str(page_errors)[:200]))
        say("[截图] %s" % SHOTS)
        return c.summary()
    finally:
        if browser is not None:
            browser.terminate()
        try:
            proc.terminate(); proc.wait(timeout=5)
        except Exception:
            try: proc.kill()
            except Exception: pass
        try: log.close()
        except Exception: pass
        try: shutil.rmtree(base)
        except OSError: pass


if __name__ == "__main__":
    sys.exit(main())
