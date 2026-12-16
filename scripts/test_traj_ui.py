# -*- coding: utf-8 -*-
"""轨迹追踪页的真浏览器自测（无头 Edge + cdp.js + 合成双目会话）。

跑法：.venv/Scripts/python.exe scripts/test_traj_ui.py（退出码 0 = 全过）
自己起 8422 采集台（复用已在跑的）与 9333 无头 Edge；在 数据/runs 建一个临时合成双目会话，跑完删掉。
覆盖：默认双目 + 自带标定、开始追踪 → 运动轨迹三视图/位移曲线/逐帧表都出现、左右画面与关注点切换；
      画布上用 fillText 画的文字（帧号/刻度/轴范围/角点编号）不出界、不重叠（含 3 个已知坏框的反例自检）；
      桌面 1400 宽下量画布文字、页面不横向溢出；CSV 导出内容；控制台零报错。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "采集台"))
sys.path.insert(0, os.path.join(ROOT, "标定"))

import _browser as B            # noqa: E402
import test_traj_stereo as TS   # noqa: E402  复用它的合成双目会话生成器

PORT = 8422
DATA_RUNS = os.path.join(ROOT, "数据", "runs")
SESS = "_uitest_stereo"
SHOTS = os.path.join(ROOT, "out", "迭代38-轨迹追踪双目", "evidence")

# 在页面里量画布文字：给 fillText 打桩，重画位移曲线 + 三视图，逐条算文字框；
# 出界 = 文字框跑出所在 canvas；重叠 = 同一张 canvas 上两个文字框有正面积交集。
# 顺手用同一把尺子量 3 个已知坏框（溢出 / 重叠 / 出画），检查必须报出 3 条 —— 证明它真的在量。
MEASURE_JS = r"""(()=>{
const P=CanvasRenderingContext2D.prototype,orig=P.fillText,rec=[];
P.fillText=function(text,x,y){
  let w=0;try{w=this.measureText(String(text)).width;}catch(e){}
  const m=(this.font||"12px").match(/(\d+(?:\.\d+)?)px/),fs=m?parseFloat(m[1]):12;
  let x0=x;if(this.textAlign==="right")x0=x-w;else if(this.textAlign==="center")x0=x-w/2;
  let y0=y;if(this.textBaseline==="top")y0=y;else if(this.textBaseline==="middle")y0=y-fs/2;else if(this.textBaseline==="bottom")y0=y-fs;else y0=y-fs*0.8;
  rec.push({cv:this.canvas.id,text:String(text),x:x0,y:y0,w:w,h:fs,fs:fs});
  return orig.apply(this,arguments);
};
try{drawCharts();drawTrajectory();}finally{P.fillText=orig;}
const q=window.devicePixelRatio||1;
function issues(list,W,H){
  const out=[];
  list.forEach((b,i)=>{
    if(b.x<-0.6||b.y<-0.6||b.x+b.w>W+0.6||b.y+b.h>H+0.6)out.push("出界:"+b.cv+":"+b.text+"@"+Math.round(b.x)+","+Math.round(b.y)+" "+Math.round(b.w)+"x"+Math.round(b.h));
    for(let j=i+1;j<list.length;j++){const c=list[j];if(c.cv!==b.cv)continue;
      const ox=Math.min(b.x+b.w,c.x+c.w)-Math.max(b.x,c.x),oy=Math.min(b.y+b.h,c.y+c.h)-Math.max(b.y,c.y);
      if(ox>0.5&&oy>0.5)out.push("重叠:"+b.cv+":"+b.text+"/"+c.text);}
  });
  return out;
}
const per={};
[...new Set(rec.map(r=>r.cv))].forEach(id=>{const cv=document.getElementById(id);per[id]=issues(rec.filter(r=>r.cv===id),cv.width/q,cv.height/q);});
const bad=[{cv:"x",text:"溢出",x:95,y:10,w:20,h:12},{cv:"x",text:"A",x:10,y:10,w:40,h:12},{cv:"x",text:"B",x:30,y:14,w:40,h:12},{cv:"x",text:"出画",x:-10,y:10,w:20,h:12}];
const badFound=issues(bad,100,40);
const badIssues=[],allIssues=[];Object.keys(per).forEach(k=>{per[k].forEach(s=>allIssues.push(s));});
return JSON.stringify({n:rec.length,minFont:Math.min(...rec.map(r=>r.fs)),badFound:badFound.length,badIssues:badFound,allIssues:allIssues,cvs:Object.keys(per)});
})()"""

READY_JS = "(typeof S!=='undefined'&&S.data)?'DONE':'WAIT'"


def get(url):
    with urllib.request.urlopen(url, timeout=15) as r:
        return r.read().decode("utf-8")


class _Checks(B.Checks):
    """Checks.add 的 detail 要字符串；这里允许直接传 dict/list/tuple，自动转 JSON。"""

    def add(self, name, passed, detail=""):
        if not isinstance(detail, str):
            detail = json.dumps(detail, ensure_ascii=False) if isinstance(detail, (dict, list, tuple)) else str(detail)
        super().add(name, passed, detail)


def main() -> int:
    c = _Checks()
    os.makedirs(SHOTS, exist_ok=True)
    # 合成双目会话：4 对，1330×1000，自带 mono L/R + stereo 外参（标定 RMS=0）→ 页面自动选「本会话（自带双目）」
    tmp_data = os.path.join(ROOT, "_uitest_tmp")     # 只是为了不污染真实 数据/runs：先建在项目外层的临时夹
    shutil.rmtree(tmp_data, ignore_errors=True)
    os.makedirs(tmp_data, exist_ok=True)
    d, truth, cal, (cols, rows) = TS.make_stereo_session(tmp_data, name=SESS, n_frames=4)
    os.makedirs(DATA_RUNS, exist_ok=True)
    dst = os.path.join(DATA_RUNS, SESS)
    shutil.rmtree(dst, ignore_errors=True)
    shutil.move(d, dst)

    started = [p for p in (
        B.ensure_service(PORT, ["采集台/web_capture.py", "--no-browser", "--host", "127.0.0.1", "--port", str(PORT)],
                         "/trajectory"),
    ) if p]
    br = B.ensure_browser()
    try:
        base = "http://127.0.0.1:%d" % PORT
        url = base + "/trajectory?session=" + SESS
        res = B.run_ops([
            {"op": "viewport", "width": 1400, "height": 1000},
            {"op": "goto", "url": url, "settle": 3500},
            {"op": "wait", "ms": 900},
            {"op": "eval", "label": "init", "js":
                "JSON.stringify({mode:document.getElementById('selMode').value,stereo:document.getElementById('selStereo').value,"
                "cols:document.getElementById('inCols').value,rows:document.getElementById('inRows').value,sq:document.getElementById('inSq').value,"
                "board:document.getElementById('pickHint').textContent.slice(0,80),info:document.getElementById('stereoInfo').textContent.slice(0,80)})"},
            {"op": "shot", "path": os.path.join(SHOTS, "10-桌面-选择与双目标定来源.png")},
            {"op": "click", "sel": "#btnRun"},
            {"op": "wait", "ms": 6000},
            {"op": "eval", "label": "ready", "js": READY_JS},
            {"op": "eval", "label": "after", "js":
                "(()=>{if(typeof S==='undefined'||!S.data)return JSON.stringify({none:true});const d=S.data;"
                "const pix=id=>{const c=document.getElementById(id),g=c.getContext('2d');const a=g.getImageData(0,0,c.width,c.height).data;let n=0;"
                "for(let i=0;i<a.length;i+=4){if(a[i]!==252||a[i+1]!==252||a[i+2]!==253)n++;}return n;};"
                "return JSON.stringify({ok:d.ok,mode:d.mode,n_ok:d.n_ok,n_frames:d.n_frames,ref:d.reference_index,"
                "cardTrack:!document.getElementById('cardTrack').hidden,cardChart:!document.getElementById('cardChart').hidden,"
                "cardTable:!document.getElementById('cardTable').hidden,viewSide:!document.getElementById('wrapViewSide').hidden,"
                "tblRows:document.getElementById('tblBody').children.length,focusOpts:document.getElementById('selFocus').options.length,"
                "centerOk:Array.isArray(d.frames[0].center_mm)&&d.frames[0].center_mm.length===3,cornerR:Array.isArray(d.frames[0].corners_r)&&d.frames[0].corners_r.length===28,"
                "pixels:{xy:pix('cvXY'),xz:pix('cvXZ'),yz:pix('cvYZ'),px:pix('cvPx'),mm:pix('cvMm')},"
                "trackMeta:document.getElementById('trackMeta').textContent,trackSummary:document.getElementById('trackSummary').textContent,"
                "ptInfo:document.getElementById('ptInfo').textContent.slice(0,90)});})()"},
            {"op": "eval", "label": "measure_desktop", "js": MEASURE_JS},
            {"op": "shot", "path": os.path.join(SHOTS, "11-桌面-轨迹页顶部.png")},
            {"op": "eval", "label": "scroll", "js":
                "(()=>{const e=document.getElementById('cardTrack');window.scrollTo(0,e.offsetTop-60);return String(window.scrollY);})()"},
            {"op": "wait", "ms": 400},
            {"op": "shot", "path": os.path.join(SHOTS, "12-桌面-运动轨迹三视图.png")},
            # 关注点换到角点 3、画面换到右相机：用户会点的两个切换
            {"op": "eval", "label": "focus", "js":
                "(()=>{const e=document.getElementById('selFocus');e.value='2';e.dispatchEvent(new Event('change',{bubbles:true}));"
                "return document.getElementById('trackSummary').textContent.slice(0,40)+'|'+document.getElementById('ptInfo').textContent.slice(0,40);})()"},
            {"op": "eval", "label": "sideR", "js":
                "(async()=>{const e=document.getElementById('selViewSide');e.value='R';e.dispatchEvent(new Event('change',{bubbles:true}));"
                "await new Promise(r=>setTimeout(r,800));return document.getElementById('img').src.split('file=')[1]+'|'+document.getElementById('ptInfo').textContent.slice(0,50);})()", "await": True},
            # CSV 导出：拦下 Blob 文本，核对表头/行数/整板中心行
            {"op": "eval", "label": "csv", "js":
                "(()=>{let cap=null;const OB=window.Blob,OC=URL.createObjectURL,OK=HTMLAnchorElement.prototype.click;"
                "window.Blob=function(p,o){cap=(p||[]).join('');return new OB(p,o);};URL.createObjectURL=()=>'blob:uitest';HTMLAnchorElement.prototype.click=function(){};"
                "try{exportCsv();}finally{window.Blob=OB;URL.createObjectURL=OC;HTMLAnchorElement.prototype.click=OK;}"
                "const clean=(cap||'').split(String.fromCharCode(65279)).join('').trim();const lines=clean?clean.split(String.fromCharCode(10)).map(s=>s.split(String.fromCharCode(13)).join('')):[];"
                "return JSON.stringify({lines:lines.length,head:lines[0],hasCenter:lines.some(l=>l.indexOf('整板中心')>=0),sample:lines[1]||''});})()"},
            # 单目切换：只检查界面显隐（单目跑模型由 test_traj.py 的合成单目会话覆盖）
            {"op": "eval", "label": "modeUI", "js":
                "(()=>{const e=document.getElementById('selMode');e.value='mono';e.dispatchEvent(new Event('change',{bubbles:true}));"
                "const a=!document.getElementById('wrapSide').hidden,b=document.getElementById('wrapStereoCal').hidden;"
                "e.value='stereo';e.dispatchEvent(new Event('change',{bubbles:true}));"
                "return JSON.stringify({monoShowsSide:a,monoHidesStereo:b,backHidesSide:document.getElementById('wrapSide').hidden});})()"},
            {"op": "eval", "label": "layout", "js":
                "(()=>{const ls=[...document.querySelectorAll('.row label')].filter(l=>l.offsetParent!==null);"
                "const hs=ls.map(l=>l.getBoundingClientRect().height);"
                "return JSON.stringify({ok:document.documentElement.scrollWidth<=window.innerWidth+1&&Math.max(...hs)<=40,"
                "scrollW:document.documentElement.scrollWidth,innerW:window.innerWidth,labelMaxH:Math.max(...hs)});})()"},
            {"op": "console"},
        ])
        # 如果 6 秒还没算完（机器慢），再等一轮
        if B.ev(res, "ready") != "DONE":
            res2 = B.run_ops([{"op": "wait", "ms": 8000}, {"op": "eval", "label": "ready", "js": READY_JS}])
            ready = B.ev(res2, "ready")
        else:
            ready = "DONE"

        init = json.loads(B.ev(res, "init") or "{}")
        c.add("默认追踪方式=双目立体，双目标定来源自动选中本会话（自带双目）",
              init.get("mode") == "stereo" and init.get("stereo") == "session:" + SESS, init.get("stereo"))
        c.add("默认棋盘格取自标定结果：7×4 @ 10 mm（不是 session.json 的旧 11×8）",
              (init.get("cols"), init.get("rows"), init.get("sq")) == ("7", "4", "10"), init)
        c.add("等待 4 对合成照片算完", ready == "DONE", ready)

        after = json.loads(B.ev(res, "after") or "{}")
        c.add("双目追踪成功：4/4 对、mode=stereo、参考帧=0",
              after.get("ok") and after.get("mode") == "stereo" and after.get("n_ok") == 4
              and after.get("n_frames") == 4 and after.get("ref") == 0, (after.get("n_ok"), after.get("mode")))
        c.add("运动轨迹卡、位移曲线卡、逐帧表都出现；左右画面开关出现",
              after.get("cardTrack") and after.get("cardChart") and after.get("cardTable") and after.get("viewSide"))
        c.add("整板中心字段与右目角点都在返回里（29 个关注点 = 中心 + 28 角点，4 行表）",
              after.get("centerOk") and after.get("cornerR") and after.get("focusOpts") == 29
              and after.get("tblRows") == 4, (after.get("focusOpts"), after.get("tblRows")))
        c.add("五张 canvas 都画出了东西（三视图 + 像素位移 + 毫米位移）",
              all((after.get("pixels") or {}).get(k, 0) > 200 for k in ("xy", "xz", "yz", "px", "mm")),
              after.get("pixels"))
        c.add("轨迹摘要只保留一份信息（轨迹总长/起终点/范围），不再重复轴方向和帧号说明",
              "轨迹总长" in (after.get("trackSummary") or "") and "红点" not in (after.get("trackSummary") or "")
              and "相机系" not in (after.get("trackSummary") or ""), (after.get("trackSummary") or "")[:60])

        md = json.loads(B.ev(res, "measure_desktop") or "{}")
        c.add("桌面宽度：画布文字量到了足够多（≥30 条）且字号 ≥ 12 px",
              md.get("n", 0) >= 30 and md.get("minFont", 0) >= 12, "n=%s minFont=%s cvs=%s" % (md.get("n"), md.get("minFont"), md.get("cvs")))
        c.add("桌面宽度：画布文字不出界、不重叠", md.get("allIssues") == [], (md.get("allIssues") or [])[:3])
        c.add("文字检查的反例自检：3 个已知坏框（溢出/重叠/出画）都被报出来",
              md.get("badFound") == 3, md.get("badIssues"))

        c.add("关注点切到角点 3 后摘要跟着变",
              "角点" in (B.ev(res, "focus") or "") and "整板中心" not in (B.ev(res, "focus") or ""), B.ev(res, "focus"))
        c.add("画面切到右相机后加载的是右目原图", "raw%2Fright%2F" in (B.ev(res, "sideR") or ""), B.ev(res, "sideR"))

        csv = json.loads(B.ev(res, "csv") or "{}")
        c.add("CSV 导出：1 行表头 + 4 帧 ×（28 角点 + 1 整板中心）= 117 行，含整板中心与左右像素列",
              csv.get("lines") == 117 and "点类型" in (csv.get("head") or "") and "u右_px" in (csv.get("head") or "")
              and csv.get("hasCenter"), "lines=%s" % csv.get("lines"))
        c.add("CSV 的整板中心行有坐标数值", ("整板中心" in (csv.get("sample") or "")) and ("成功" in (csv.get("sample") or "")),
              (csv.get("sample") or "")[:80])

        mu = json.loads(B.ev(res, "modeUI") or "{}")
        c.add("切换单目/双目时，相机侧与双目标定来源的显隐跟着变",
              mu.get("monoShowsSide") and mu.get("monoHidesStereo") and mu.get("backHidesSide"), mu)

        errs = [x for x in (res.get("results") or []) if x.get("op") == "console"]
        allerr = []
        for e in errs:
            allerr += e.get("errors") or []
        allerr += res.get("pageErrors") or []
        c.add("桌面流程控制台零报错 / 零页面异常", not allerr, allerr[:3])
        c.add("桌面 1400 宽：页面不横向溢出、标题不折字、表单标签不挤成竖排",
              (json.loads(B.ev(res, "layout") or "{}") or {}).get("ok") is True, B.ev(res, "layout"))
        return c.summary()
    finally:
        for p in started:
            p.terminate()
        if br is not None:
            br.terminate()
        shutil.rmtree(os.path.join(DATA_RUNS, SESS), ignore_errors=True)
        shutil.rmtree(tmp_data, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
