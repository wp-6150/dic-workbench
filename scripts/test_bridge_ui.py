# -*- coding: utf-8 -*-
"""实验五 · 挠度对比的真浏览器回归（隔离数据根 + 合成双目会话，8103 端口）。

覆盖：侧栏第五个实验入口 → 实验五页 → 工具页挠度对比面板（选标定来源/试验会话、改格子规格、逐级填表读数、
点计算对比得到四块编号小节：单图标注查看器 / 逐级对照 / 测头选列明细 / 曲线）→ 编号气泡、上一级/下一级、
点表格行切图、点图开灯箱并切整幅/局部 → 导出接口返回真正的 xlsx；控制台零报错。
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
SHOTS = os.path.join(ROOT, "out", "迭代54-实验五测头中线与插值比较", "evidence")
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
    # 固定配对文件（DIC_DATA_ROOT=base → 这个隔离数据目录的 data/bridge_truth_binding.json）：页面一打开就该自动填表
    bd = [round(DIAL0 + TRUE[k] + GAUGE_ERR[k], 3) for k in range(len(TRUE))]
    bph = ["load"] * 6 + ["unload"] * 3
    bpairs = ["P%04d" % (k + 1) for k in range(len(TRUE))]
    bind = {"ok": True, "source": "合成真值固定配对.xlsx", "generated_at": "2026-12-24 20:00:00", "note": "",
            "blocks": [{"label": "标靶尺寸8*6 3mm", "cols": COLS, "rows": ROWS, "square_mm": SQ,
                        "sessions": {SID: {"count_ok": True, "n_pairs": len(TRUE), "n_values": len(TRUE), "missing_numbers": [],
                                           "pairs": bpairs, "values": bd, "phases": bph, "seq": [k for k in range(len(TRUE))],
                                           "types": ["加" if x == "load" else "卸" for x in bph],
                                           "bindings": [{"no": k + 1, "pair": bpairs[k], "phase": bph[k],
                                                         "type": "加" if bph[k] == "load" else "卸", "seq": k, "dial": bd[k]} for k in range(len(TRUE))]}}}]}
    os.makedirs(os.path.join(base, "data"), exist_ok=True)
    with open(os.path.join(base, "data", "bridge_truth_binding.json"), "w", encoding="utf-8") as f:
        json.dump(bind, f, ensure_ascii=False)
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
        # 真值表上传接口：按会话名找列、按行序取读数
        import base64
        sys.path.insert(0, os.path.join(ROOT, "app"))
        import xlsx_min
        dials_all = [round(DIAL0 + TRUE[k] + GAUGE_ERR[k], 3) for k in range(len(TRUE))]
        PHASES_NAME = ["load"] * 6 + ["unload"] * 3
        trows = [["标靶尺寸8*6 3mm", "", "采集对话"], ["类型", "序号", SID]]
        for k in range(len(TRUE)):
            trows.append(["卸" if PHASES_NAME[k] == "unload" else "加", 0 if k < 6 else 3, dials_all[k]])
        twb = xlsx_min.build_xlsx([{"name": "真值", "rows": trows}])
        st_t, jt, _ht = call(U, "/api/bridge/truth", "POST", {"name": "合成真值.xlsx", "data_base64": base64.b64encode(twb).decode("ascii")})
        blk = (jt or {}).get("blocks", [{}])[0] if isinstance(jt, dict) else {}
        col_t = (blk.get("sessions") or {}).get(SID) or {}
        c.add("真值表上传接口：8*6 3mm → 7×5 内角点，按列读出 9 条读数与阶段",
              st_t == 200 and blk.get("cols") == COLS and blk.get("rows") == ROWS and blk.get("square_mm") == SQ
              and col_t.get("values") == dials_all and col_t.get("phases") == PHASES_NAME and jt.get("name") == "合成真值.xlsx",
              str(jt)[:160])

        # —— 再验界面 ——
        browser = ensure_browser()
        dials = [round(DIAL0 + TRUE[k] + GAUGE_ERR[k], 3) for k in range(len(TRUE))]
        import base64
        if os.path.join(ROOT, "app") not in sys.path:
            sys.path.insert(0, os.path.join(ROOT, "app"))
        import xlsx_min
        trows = [["标靶尺寸8*6 3mm", "", "采集对话"], ["类型", "序号", SID]]
        for k in range(len(TRUE)):
            trows.append(["卸" if k >= 6 else "加", [0, 1, 2, 3, 4, 5, 3, 2, 1][k], dials[k]])
        TW = base64.b64encode(xlsx_min.build_xlsx([{"name": "真值", "rows": trows}])).decode("ascii")

        def shot(name):
            return os.path.join(SHOTS, name)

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
                const R=e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,r:r.right,b:r.bottom}};
                const form=box.querySelector('.br-form');
                const ctr=form?[...form.querySelectorAll('.input')]:[], labs=form?[...form.querySelectorAll('.br-f-label')]:[];
                const ftop=ctr.slice(0,4), fbot=ctr.slice(4);
                const formInfo=form?{heights:[...new Set(ctr.map(x=>Math.round(x.getBoundingClientRect().height)))],
                  labelH:[...new Set(labs.map(x=>Math.round(x.getBoundingClientRect().height)))],
                  top:ftop.map(R),bot:fbot.map(R),docW:document.documentElement.scrollWidth,winW:innerWidth}:null;
                return JSON.stringify({sess:opts(q('[data-b=\"sess\"]')), calib:opts(q('[data-b=\"calib\"]')),
                  inl:opts(q('[data-b=\"inl\"]')), inr:opts(q('[data-b=\"inr\"]')),
                  rows:box.querySelectorAll('tbody[data-b=\"tbody\"] tr').length,
                  cols:q('[data-b=\"cols\"]')&&q('[data-b=\"cols\"]').value,
                  sq:q('[data-b=\"sq\"]')&&q('[data-b=\"sq\"]').value,
                  ref:q('[data-b=\"ref\"]')&&q('[data-b=\"ref\"]').value,brows:q('[data-b=\"rows\"]')&&q('[data-b=\"rows\"]').value,form:formInfo,
                  dials:[...box.querySelectorAll('tbody[data-b=\"tbody\"] tr')].map(tr=>tr.querySelector('[data-r=\"dial\"]').value),
                  phases:[...box.querySelectorAll('tbody[data-b=\"tbody\"] tr')].map(tr=>tr.querySelector('[data-r=\"phase\"]').value),
                  tmsg:(q('[data-b=\"truthmsg\"]')||{}).textContent||'',sopts:opts(q('[data-b=\"sess\"]'))});})()"""},
            {"op": "eval", "label": "truthimport", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));const b64=""" + json.dumps(TW) + """;
                const bin=atob(b64);const u=new Uint8Array(bin.length);for(let i=0;i<bin.length;i++)u[i]=bin.charCodeAt(i);
                const f=new File([u],'合成真值.xlsx',{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
                const box=document.getElementById('bridge-box-lab5');const inp=box.querySelector('[data-b="truthfile"]');if(!inp)return JSON.stringify({noInput:true});
                const dt=new DataTransfer();dt.items.add(f);inp.files=dt.files;inp.dispatchEvent(new Event('change',{bubbles:true}));
                await w(3000);const q=s=>box.querySelector(s);const val=s=>{const e=q(s);return e?e.value:''};
                const trs=[...box.querySelectorAll('tbody[data-b="tbody"] tr')];
                return JSON.stringify({msg:(q('[data-b="truthmsg"]')||{}).textContent||'',cols:val('[data-b="cols"]'),rows:val('[data-b="rows"]'),sq:val('[data-b="sq"]'),
                  dials:trs.map(tr=>tr.querySelector('[data-r="dial"]').value),phases:trs.map(tr=>tr.querySelector('[data-r="phase"]').value),ref:val('[data-b="ref"]')});})()"""},
            {"op": "eval", "label": "run", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const dials=""" + json.dumps(dials) + """; const CID=""" + json.dumps(CID) + """;
                const box=document.getElementById('bridge-box-lab5'); const q=s=>box.querySelector(s);
                const setVal=(el,v,evn)=>{el.value=v;el.dispatchEvent(new Event(evn||'input',{bubbles:true}));};
                setVal(q('[data-b=\"inl\"]'),CID,'change'); setVal(q('[data-b=\"inr\"]'),CID,'change');
                const trs=[...box.querySelectorAll('tbody[data-b=\"tbody\"] tr')];
                trs.forEach((tr,i)=>{ if(i>0) setVal(tr.querySelector('[data-r=\"load\"]'), String(5*Math.min(i,5))); });
                await w(150); q('[data-b=\"run\"]').click();
                const t0=Date.now();
                while(Date.now()-t0<150000){ const out=box.querySelector('[data-b=\"out\"]');
                  const msg=q('[data-b=\"msg\"]').textContent||'';
                  if(out&&out.querySelector('.br-pill')&&out.querySelector('table')&&(out.querySelector('[data-b=\"v-open\"]')||out.querySelector('.br-missing'))) break;
                  if(msg.indexOf('计算中')<0&&msg&&!/^算好了/.test(msg)) break; await w(500); }
                await w(350);
                const out=box.querySelector('[data-b=\"out\"]');
                const tables=out?[...out.querySelectorAll('table')]:[];
                const rows=tables.length?[...tables[0].querySelectorAll('tbody tr')].map(tr=>[...tr.cells].map(td=>td.textContent.trim())):[];
                const heads=tables.map(t=>(t.querySelector('thead')||{}).textContent||'');
                const detail=(tables[1]||{}).textContent||'';
                const detail2=(tables[2]||{}).textContent||'';
                const cans=out?[...out.querySelectorAll('canvas[data-b=\"c1\"],canvas[data-b=\"c2\"]')].map(x=>({w:x.width,h:x.height})):[];
                const R=e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,r:r.right,b:r.bottom}};
                const uniqH=arr=>[...new Set(arr.map(x=>Math.round(x.getBoundingClientRect().height)))];
                const pills=out?[...out.querySelectorAll('.br-pill')]:[];
                const stats=out?[...out.querySelectorAll('.br-stat')]:[];
                const metrics=out?[...out.querySelectorAll('.br-metric')]:[];
                const kvs=out?[...out.querySelectorAll('.br-kvcell')]:[];
                const legs=out?[...out.querySelectorAll('.br-leg')]:[];
                const badges=out?[...out.querySelectorAll('.br-summary-table .badge')]:[];
                const stage=out?out.querySelector('[data-b=\"v-stage\"]'):null, head=out?out.querySelector('[data-b=\"v-head\"]'):null;
                const box3=arr=>arr.length?{first:R(arr[0]),last:R(arr[arr.length-1]),wrap:R(arr[0].parentElement)}:null;
                const viewer={pillCount:pills.length,pillH:uniqH(pills),pillW:pills.map(x=>+x.getBoundingClientRect().width.toFixed(1)),
                  pillTop:[...new Set(pills.map(x=>Math.round(x.getBoundingClientRect().top)))],pillBox:box3(pills),
                  active:pills.findIndex(x=>x.classList.contains('on')),
                  imgCount:stage?stage.querySelectorAll('img.br-shot').length:0,
                  headText:head?head.innerText.replace(/\\s+/g,' '):'',headRect:head?R(head):null,stageRect:stage?R(stage):null,
                  count:(out.querySelector('[data-b=\"v-count\"]')||{}).textContent||'',
                  prevDisabled:out.querySelector('[data-b=\"v-prev\"]').disabled,nextDisabled:out.querySelector('[data-b=\"v-next\"]').disabled,
                  metrics:metrics.length,metricH:uniqH(metrics),metricBox:box3(metrics),
                  kvs:kvs.length,kvH:uniqH(kvs),legs:legs.length,legH:uniqH(legs),
                  stats:stats.length,statH:uniqH(stats),statTop:[...new Set(stats.map(x=>Math.round(x.getBoundingClientRect().top)))],statBox:box3(stats),
                  badgeH:uniqH(badges),badgeW:badges.map(x=>Math.round(x.getBoundingClientRect().width)),
                  sections:out?[...out.querySelectorAll('.br-card-h h3')].map(x=>x.textContent.trim()):[],
                  cards:out?out.querySelectorAll('.br-card').length:0,
                  title:(out.querySelector('.br-result-head h2')||{}).textContent||'',
                  sub:(out.querySelector('.br-result-sub')||{}).textContent||'',
                  rowCount:out?out.querySelectorAll('tr[data-stage]').length:0,
                  rowOn:out?[...out.querySelectorAll('tr[data-stage]')].findIndex(x=>x.classList.contains('on')):-1,
                  docW:document.documentElement.scrollWidth,winW:innerWidth};
                return JSON.stringify({msg:q('[data-b=\"msg\"]').textContent, n:rows.length, rows, heads, detail, detail2, cans, viewer,
                  xls:!q('[data-b=\"xls\"]').disabled, sum:(out&&out.querySelector('[data-b=\"sumline\"]')||{}).textContent||''});})()"""},
            {"op": "eval", "label": "scroll1", "await": True, "js": "(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));const out=document.querySelector('#bridge-box-lab5 [data-b=\"out\"]');out.querySelector('.br-result').scrollIntoView({block:'start'});window.scrollBy(0,-64);await w(260);return 1;})()"},
            {"op": "shot", "path": shot("01-实验五-结果页-标题与提示条.png")},
            {"op": "eval", "label": "scroll2", "await": True, "js": "(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));document.querySelector('#bridge-box-lab5 [data-b=\"sec-annot\"]').scrollIntoView({block:'start'});window.scrollBy(0,-64);await w(260);return 1;})()"},
            {"op": "shot", "path": shot("02-实验五-标注图-单图与信息条.png")},
            {"op": "eval", "label": "pill5", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const out=document.querySelector('#bridge-box-lab5 [data-b=\"out\"]'); const pills=[...out.querySelectorAll('.br-pill')];
                pills[4].click(); await w(280); const stage=out.querySelector('[data-b=\"v-stage\"]'); const im=stage.querySelector('img.br-shot');
                return JSON.stringify({active:pills.findIndex(x=>x.classList.contains('on')),imgCount:stage.querySelectorAll('img.br-shot').length,
                  srcLen:im?im.getAttribute('src').length:0,head:out.querySelector('[data-b=\"v-head\"]').innerText.replace(/\\s+/g,' '),
                  count:out.querySelector('[data-b=\"v-count\"]').textContent,rowOn:[...out.querySelectorAll('tr[data-stage]')].findIndex(x=>x.classList.contains('on'))});})()"""},
            {"op": "shot", "path": shot("03-实验五-标注图-切到第5级.png")},
            {"op": "eval", "label": "rowpick", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const out=document.querySelector('#bridge-box-lab5 [data-b=\"out\"]'); out.querySelector('tr[data-stage=\"2\"]').click(); await w(280);
                return JSON.stringify({active:[...out.querySelectorAll('.br-pill')].findIndex(x=>x.classList.contains('on')),
                  rowOn:[...out.querySelectorAll('tr[data-stage]')].findIndex(x=>x.classList.contains('on')),
                  head:out.querySelector('[data-b=\"v-head\"]').innerText.replace(/\\s+/g,' ')});})()"""},
            {"op": "eval", "label": "scroll3", "await": True, "js": "(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));document.querySelector('#bridge-box-lab5 [data-b=\"sec-summary\"]').scrollIntoView({block:'start'});window.scrollBy(0,-64);await w(240);return 1;})()"},
            {"op": "shot", "path": shot("04-实验五-逐级对照-指标块与表格.png")},
            {"op": "eval", "label": "scroll4", "await": True, "js": "(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));document.querySelector('#bridge-box-lab5 [data-b=\"sec-detail\"]').scrollIntoView({block:'start'});window.scrollBy(0,-64);await w(240);return 1;})()"},
            {"op": "shot", "path": shot("05-实验五-测头位置与选列明细.png")},
            {"op": "eval", "label": "scroll5", "await": True, "js": "(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));document.querySelector('#bridge-box-lab5 [data-b=\"sec-chart\"]').scrollIntoView({block:'start'});window.scrollBy(0,-64);await w(240);return 1;})()"},
            {"op": "shot", "path": shot("06-实验五-曲线.png")},
            {"op": "eval", "label": "lbopen", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const out=document.querySelector('#bridge-box-lab5 [data-b=\"out\"]'); out.querySelectorAll('.br-pill')[4].click(); await w(260);
                document.querySelector('#bridge-box-lab5 [data-b=\"sec-annot\"]').scrollIntoView({block:'start'}); window.scrollBy(0,-64); await w(120);
                out.querySelector('[data-b=\"v-open\"]').click(); const lb=document.getElementById('bridge-lb'); const li=lb&&lb.querySelector('img');
                return JSON.stringify({open:!!lb&&lb.style.display!=='none',a:li?li.getAttribute('src').length:0,cap:(lb&&lb.querySelector('.br-lb-cap')||{}).textContent||''});})()"""},
            {"op": "shot", "path": shot("07-实验五-灯箱-整幅.png")},
            {"op": "eval", "label": "lbzoom", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));const lb=document.getElementById('bridge-lb');const li=lb.querySelector('img');
                const a=li.getAttribute('src').length; li.click(); await w(260); return JSON.stringify({a:a,b:li.getAttribute('src').length});})()"""},
            {"op": "shot", "path": shot("08-实验五-灯箱-局部放大.png")},
            {"op": "eval", "label": "lbclose", "js": "(()=>{const lb=document.getElementById('bridge-lb');if(lb)lb.click();return JSON.stringify({closed:!lb||lb.style.display==='none'});})()"},
            {"op": "eval", "label": "nav", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const out=document.querySelector('#bridge-box-lab5 [data-b=\"out\"]'); const pills=[...out.querySelectorAll('.br-pill')];
                pills[4].click(); await w(160); const prev=out.querySelector('[data-b=\"v-prev\"]'), next=out.querySelector('[data-b=\"v-next\"]');
                prev.click(); await w(140); const a=pills.findIndex(x=>x.classList.contains('on'));
                next.click(); await w(140); const b=pills.findIndex(x=>x.classList.contains('on'));
                next.click(); await w(200); const c=pills.findIndex(x=>x.classList.contains('on'));
                return JSON.stringify({a:a,b:b,c:c,count:out.querySelector('[data-b=\"v-count\"]').textContent,
                  head:out.querySelector('[data-b=\"v-head\"]').innerText.replace(/\\s+/g,' '),
                  imgCount:out.querySelector('[data-b=\"v-stage\"]').querySelectorAll('img.br-shot').length});})()"""},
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
        fm = tl.get("form") or {}
        ft, fb = fm.get("top") or [], fm.get("bot") or []
        def near(a, b): return abs(a - b) <= 0.6
        fconds = [len(ft) == 4, len(fb) == 6, fm.get("heights") == [36], fm.get("labelH") == [20]]
        if len(ft) == 4 and len(fb) == 6:
            fconds += [max(x["w"] for x in ft) - min(x["w"] for x in ft) <= 0.6,
                       max(x["w"] for x in fb) - min(x["w"] for x in fb) <= 0.6,
                       near(ft[0]["x"], ft[2]["x"]), near(ft[1]["x"], ft[3]["x"]),
                       near(ft[0]["r"], ft[2]["r"]), near(ft[1]["r"], ft[3]["r"]),
                       near(fb[0]["x"], ft[0]["x"]), near(fb[-1]["r"], ft[1]["r"]), near(fb[3]["x"], ft[1]["x"]),
                       len(set(round(x["y"]) for x in fb)) == 1]
        c.add("表单横竖对齐：上两行两列等宽、下六项等宽同排、控件同高 36、标签同高 20，左右边线与中线对齐",
              all(fconds),
              "heights=%s labels=%s top=%s bot=%s ybot=%s" % (fm.get("heights"), fm.get("labelH"),
                                                       [(round(x["x"], 1), round(x["w"], 1), round(x["r"], 1)) for x in ft],
                                                       [(round(x["x"], 1), round(x["w"], 1), round(x["r"], 1)) for x in fb],
                                                       [round(x["y"], 2) for x in fb]))
        c.add("固定配对自动填表：页面一打开就按 data/bridge_truth_binding.json 把 9 级读数、阶段、标靶规格填好（不用先点导入）",
              [float(x) for x in (tl.get("dials") or [])] == dials and tl.get("phases") == ["load"] * 6 + ["unload"] * 3
              and tl.get("cols") == "7" and tl.get("brows") == "5" and tl.get("sq") == "3"
              and "已按固定配对填好真值" in (tl.get("tmsg") or "") and "P0001、P0002" in (tl.get("tmsg") or ""),
              "dials=%s cols=%s tmsg=%s" % (tl.get("dials"), tl.get("cols"), (tl.get("tmsg") or "")[:80]))
        ti = json.loads(ev(res, "truthimport") or "{}")
        c.add("导入真值 Excel：按会话名找到列，按现存照片顺序自动填 9 级读数与阶段，并按标靶标题改格子规格 7×5 / 3 mm",
              "已从 合成真值.xlsx 填入 9 级" in (ti.get("msg") or "") and "7×5" in (ti.get("msg") or "")
              and ti.get("cols") == "7" and ti.get("rows") == "5" and ti.get("sq") == "3" and ti.get("ref") == "P0001"
              and [float(x) for x in (ti.get("dials") or [])] == dials
              and ti.get("phases") == ["load"] * 6 + ["unload"] * 3, str(ti)[:220])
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
            c.add("逐级对照表后只有 LOESS 插值明细表：待求点 x / 相机挠度 / 转角 / 所用点 / 权重 / 带宽 / 外推；不再有四种算法表和算法对比表",
                  len(heads) == 2 and "相机挠度" in heads[0] and "相对误差" in heads[0]
                  and all(k in heads[1] for k in ("待求点 x(mm)", "相机挠度 LOESS(mm)", "转角 θ(°)", "所用的已知点", "权重", "带宽 h(mm)", "外推")),
                  str(heads)[:240])
            dt = (rr.get("detail") or "") + (rr.get("detail2") or "")
            c.add("插值明细里有待求点 x（≈13.1）、LOESS 挠度值、所用点编号与权重",
                  "13.1" in dt and "LOESS" in dt and ("P" in dt) and (" " in dt), dt[:160])
            c.add("选了左右内参来源后，结果里注明内参来源", ("内参：" in (rr.get("sum") or "")) and CID in (rr.get("sum") or ""), (rr.get("sum") or "")[-80:])

        vw = rr.get("viewer") or {}
        c.add("结果按四块编号小节排列：1 标注图 / 2 逐级对照 / 3 测头中线·LOESS 插值 / 4 曲线",
              vw.get("title") == "挠度对比结果" and vw.get("cards") == 4
              and vw.get("sections") == ["1 · 标注图", "2 · 逐级对照", "3 · 测头中线 · LOESS 插值", "4 · 曲线"],
              str(vw.get("sections")))
        c.add("图片区一次只显示一张图：舞台里只有 1 张图，9 个编号气泡同一行、等高、铺满整行",
              vw.get("imgCount") == 1 and vw.get("pillCount") == 9 and len(vw.get("pillH") or []) == 1
              and len(vw.get("pillTop") or []) == 1 and max(vw.get("pillW") or [0]) - min(vw.get("pillW") or [0]) <= 1.5
              and bool(vw.get("pillBox")) and abs(vw["pillBox"]["first"]["x"] - vw["pillBox"]["wrap"]["x"]) <= 1.5
              and abs(vw["pillBox"]["wrap"]["r"] - vw["pillBox"]["last"]["r"]) <= 1.5,
              "img=%s pills=%s h=%s tops=%s" % (vw.get("imgCount"), vw.get("pillCount"), vw.get("pillH"), vw.get("pillTop")))
        hr, sr = vw.get("headRect") or {}, vw.get("stageRect") or {}
        ht = vw.get("headText") or ""
        c.add("级号 / 照片 / 待求点 x / 相机挠度 / 转角 的信息条在图片上方（不再放在图底）",
              bool(hr) and bool(sr) and hr.get("b", 1e9) <= sr.get("y", 0) + 1
              and "第 1 级" in ht and "P0001" in ht and "待求点 x" in ht and "相机挠度" in ht and "转角" in ht,
              "headBottom=%s stageTop=%s head=%s" % (hr.get("b"), sr.get("y"), ht[:80]))
        c.add("标注图右侧：4 个指标块、本级测头与待求点 6 格标签、7 条图例都等高对齐并铺满行宽",
              vw.get("metrics") == 4 and len(vw.get("metricH") or []) == 1 and bool(vw.get("metricBox"))
              and abs(vw["metricBox"]["wrap"]["r"] - vw["metricBox"]["last"]["r"]) <= 1.5
              and vw.get("kvs") == 6 and len(vw.get("kvH") or []) == 1
              and vw.get("legs") == 7 and len(vw.get("legH") or []) == 1,
              "metrics=%s/%s kvs=%s/%s legs=%s/%s" % (vw.get("metrics"), vw.get("metricH"), vw.get("kvs"), vw.get("kvH"), vw.get("legs"), vw.get("legH")))
        c.add("逐级对照 5 个指标块同一行、等高、铺满整行；状态徽章高度一致",
              vw.get("stats") == 5 and len(vw.get("statH") or []) == 1 and len(vw.get("statTop") or []) == 1
              and bool(vw.get("statBox")) and abs(vw["statBox"]["wrap"]["r"] - vw["statBox"]["last"]["r"]) <= 1.5
              and len(vw.get("badgeH") or []) == 1,
              "stats=%s/%s tops=%s badges=%s" % (vw.get("stats"), vw.get("statH"), vw.get("statTop"), vw.get("badgeH")))
        c.add("初始停在第 1 级：上一级按钮禁用、下一级可用、第 1 行高亮",
              vw.get("active") == 0 and vw.get("prevDisabled") is True and vw.get("nextDisabled") is False
              and vw.get("rowOn") == 0 and vw.get("count") == "第 1 / 9 级", str(vw.get("count")))
        p5 = json.loads(ev(res, "pill5") or "{}")
        c.add("点第 5 级气泡：只换成第 5 级这一张图，信息条与高亮行同步",
              p5.get("active") == 4 and p5.get("imgCount") == 1 and p5.get("srcLen", 0) > 20000
              and "第 5 级" in (p5.get("head") or "") and "P0005" in (p5.get("head") or "")
              and "相机挠度" in (p5.get("head") or "") and p5.get("rowOn") == 4 and p5.get("count") == "第 5 / 9 级",
              str(p5)[:200])
        rp = json.loads(ev(res, "rowpick") or "{}")
        c.add("点逐级对照表第 3 行也能切到第 3 级（表格与图联动）",
              rp.get("active") == 2 and rp.get("rowOn") == 2 and "第 3 级" in (rp.get("head") or "")
              and "P0003" in (rp.get("head") or ""), str(rp)[:160])
        lb = json.loads(ev(res, "lbopen") or "{}")
        c.add("点单图舞台里的图片弹出该级大图（灯箱）",
              lb.get("open") is True and lb.get("a", 0) > 20000 and ("第 5 级" in (lb.get("cap") or ""))
              and ("待求点 x =" in (lb.get("cap") or "")) and ("测头中线 u =" in (lb.get("cap") or "")), str(lb)[:200])
        lz = json.loads(ev(res, "lbzoom") or "{}")
        c.add("灯箱里再点图片在整幅 / 局部放大之间切换",
              lz.get("a", 0) > 20000 and lz.get("b", 0) > 5000 and lz.get("a") != lz.get("b"), str(lz))
        lc = json.loads(ev(res, "lbclose") or "{}")
        c.add("点空白处关闭灯箱", lc.get("closed") is True, str(lc))
        nv = json.loads(ev(res, "nav") or "{}")
        c.add("上一级 / 下一级按钮逐级切换：第 5 级 → 第 4 级 → 第 5 级 → 第 6 级",
              nv.get("a") == 3 and nv.get("b") == 4 and nv.get("c") == 5 and nv.get("count") == "第 6 / 9 级"
              and "第 6 级" in (nv.get("head") or "") and "P0006" in (nv.get("head") or "") and nv.get("imgCount") == 1,
              str(nv)[:200])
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
