# -*- coding: utf-8 -*-
"""轨迹页闭环步进自测（真浏览器 + 合成 9 帧闭环双目会话 + plan.json）。
覆盖：理论/实际/差异、29 行角点表、左图右图布局与联动、像素步长、夹角与分段分析、逐步 CSV。
跑法：.venv/Scripts/python.exe scripts/test_traj_steps.py（退出码 0 = 全过）
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "采集台"))
import _browser as B            # noqa: E402
import test_traj_stereo as TS   # noqa: E402


class _C(B.Checks):
    def add(self, name, passed, detail=""):
        super().add(name, passed, detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False))


PORT = 8437
SESS = "_steptest_loop"
DATA_RUNS = ROOT / "数据" / "runs"
EVID = ROOT / "out" / "迭代39-两组闭环与轨迹页改版" / "evidence"
POS_MM = [0.0, 14.296296, 28.518519, 42.814815, 57.037037]
SEQ = [0, 1, 2, 3, 4, 3, 2, 1, 0]


def make_loop_session(tmp: Path, name: str):
    """9 帧闭环：板面姿态固定、只沿板面 X 平移（位置 0→1→2→3→4→3→2→1→0），纯平移可精确对理论值。"""
    meta = json.loads((TS.BOARD_DIR / (TS.DEFAULT_STEM + ".json")).read_text(encoding="utf-8"))
    cols, rows, sq_px = meta["cols"], meta["rows"], meta["square_px"]
    mmp = TS.SYN_SQ_MM / sq_px
    board = TS.read_png(TS.BOARD_DIR / (TS.DEFAULT_STEM + ".png"))
    x0, y0 = meta["margins_px"]["left"], meta["margins_px"]["top"]
    gw, gh = (cols + 1) * sq_px, (rows + 1) * sq_px
    crop = board[y0 - sq_px:y0 + gh + sq_px, x0 - sq_px:x0 + gw + sq_px]
    k = 4
    src = cv2.resize(crop, None, fx=1.0 / k, fy=1.0 / k, interpolation=cv2.INTER_AREA)
    off = ((0.5 * k - 0.5) - 2.0 * sq_px) * mmp
    S = np.array([[mmp * k, 0.0, off], [0.0, mmp * k, off], [0.0, 0.0, 1.0]])
    obj = np.array([[c * TS.SYN_SQ_MM, r * TS.SYN_SQ_MM, 0.0] for r in range(rows) for c in range(cols)], dtype=np.float64)
    rv_l = np.array([0.18, 0.10, 0.03])
    R_l = cv2.Rodrigues(rv_l)[0]
    tv0 = np.array([-24.0, -15.0, 300.0])
    R_r = TS.R_RL @ R_l
    d = tmp / "runs" / name
    for sub in ("raw/left", "raw/right", "calib"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    for i, p in enumerate(SEQ):
        tv_l = tv0 + R_l @ np.array([POS_MM[p], 0.0, 0.0])
        tv_r = TS.R_RL @ tv_l + TS.T_RL
        rv_r = cv2.Rodrigues(R_r)[0]
        H_l = TS.KL @ np.column_stack([R_l[:, 0], R_l[:, 1], tv_l]) @ S
        H_r = TS.KR @ np.column_stack([R_r[:, 0], R_r[:, 1], tv_r]) @ S
        im_l = cv2.warpPerspective(src, H_l, (TS.SYN_W, TS.SYN_H), flags=cv2.INTER_LINEAR, borderValue=255)
        im_r = cv2.warpPerspective(src, H_r, (TS.SYN_W, TS.SYN_H), flags=cv2.INTER_LINEAR, borderValue=255)
        cv2.imencode(".png", im_l)[1].tofile(str(d / "raw" / "left" / ("P%04d_L.png" % (i + 1))))
        cv2.imencode(".png", im_r)[1].tofile(str(d / "raw" / "right" / ("P%04d_R.png" % (i + 1))))
        for rv, tv, K, im in ((rv_l, tv_l, TS.KL, im_l), (rv_r, tv_r, TS.KR, im_r)):
            px = cv2.projectPoints(obj.astype(np.float32), rv, tv, K, np.zeros(5))[0].reshape(-1, 2)
            assert px[:, 0].min() > 8 and px[:, 0].max() < TS.SYN_W - 8 and px[:, 1].min() > 8 and px[:, 1].max() < TS.SYN_H - 8, "合成棋盘格出画"
    cal = {"schema": "dic-calibration/test", "board": {"cols": cols, "rows": rows, "square_mm": TS.SYN_SQ_MM},
           "image_size": [TS.SYN_W, TS.SYN_H],
           "mono": {"L": {"fx": 1500.0, "fy": 1500.0, "cx": 665.0, "cy": 500.0, "dist": [0.0] * 5, "rms_px": 0.0},
                    "R": {"fx": 1510.0, "fy": 1510.0, "cx": 640.0, "cy": 495.0, "dist": [0.0] * 5, "rms_px": 0.0}},
           "stereo": {"R": TS.R_RL.tolist(), "T_mm": TS.T_RL.tolist(), "baseline_mm": float(np.linalg.norm(TS.T_RL)),
                      "rms_px": 0.0, "rel_rotation_deg": 3.45},
           "quality": {"intrinsics_from": {"L": "synL", "R": "synR"}, "pairs_from": "synPairs"}}
    (d / "calib" / "calibration.json").write_text(json.dumps(cal, ensure_ascii=False), encoding="utf-8")
    sj = {"session_id": name, "board": {"cols": cols, "rows": rows, "square_mm": TS.SYN_SQ_MM},
          "capture": {"shot_mode": "both"}}
    (d / "session.json").write_text(json.dumps(sj, ensure_ascii=False), encoding="utf-8")
    plan = {"schema": "dic-traj-plan/1", "kind": "tablet-track-loop", "source": "测试用 5 位置闭环",
            "cols": cols, "rows": rows, "square_mm": TS.SYN_SQ_MM,
            "positions_px": [243, 436, 628, 821, 1013], "positions_mm": POS_MM,
            "sequence": SEQ, "closed_loop": True}
    (d / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    return d


READY_JS = "(typeof S!=='undefined'&&S.data&&S.steps&&S.steps.length)?'DONE':'WAIT'"
MEASURE_STEP_JS = r"""(()=>{
const P=CanvasRenderingContext2D.prototype,orig=P.fillText,rec=[];
P.fillText=function(text,x,y){
  let w=0;try{w=this.measureText(String(text)).width;}catch(e){}
  const m=(this.font||"12px").match(/(\d+(?:\.\d+)?)px/),fs=m?parseFloat(m[1]):12;
  let x0=x;if(this.textAlign==="right")x0=x-w;else if(this.textAlign==="center")x0=x-w/2;
  let y0=y;if(this.textBaseline==="top")y0=y;else if(this.textBaseline==="middle")y0=y-fs/2;else if(this.textBaseline==="bottom")y0=y-fs;else y0=y-fs*0.8;
  rec.push({text:String(text),x:x0,y:y0,w:w,h:fs,fs:fs});return orig.apply(this,arguments);
};
try{drawStepChart();}finally{P.fillText=orig;}
const cv=document.getElementById('cvStep'),q=window.devicePixelRatio||1,W=cv.width/q,H=cv.height/q,out=[];
rec.forEach((b,i)=>{
  if(b.x<-0.6||b.y<-0.6||b.x+b.w>W+0.6||b.y+b.h>H+0.6)out.push("出界:"+b.text+"@"+Math.round(b.x)+","+Math.round(b.y)+" "+Math.round(b.w)+"x"+Math.round(b.h));
  for(let j=i+1;j<rec.length;j++){const c=rec[j];const ox=Math.min(b.x+b.w,c.x+c.w)-Math.max(b.x,c.x),oy=Math.min(b.y+b.h,c.y+c.h)-Math.max(b.y,c.y);if(ox>0.5&&oy>0.5)out.push("重叠:"+b.text+"/"+c.text);}
});
return JSON.stringify({n:rec.length,minFont:Math.min(...rec.map(r=>r.fs)),issues:out,W:W,H:H});
})()"""


def main() -> int:
    c = _C()
    EVID.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="traj_steps_", dir=str(ROOT / "out" / "_test_tmp")))
    d = make_loop_session(tmp, SESS)
    dst = DATA_RUNS / SESS
    old_dir = ROOT / "out" / "_test_tmp" / ("_old_%s_%d" % (SESS, os.getpid()))
    try:
        shutil.rmtree(dst, ignore_errors=True)
        if dst.exists():
            os.replace(str(dst), str(old_dir))
    except OSError:
        pass
    shutil.move(str(d), str(dst))
    started = B.ensure_service(PORT, ["采集台/web_capture.py", "--no-browser", "--host", "127.0.0.1", "--port", str(PORT)], "/trajectory")
    br = B.ensure_browser()
    try:
        url = "http://127.0.0.1:%d/trajectory?session=%s" % (PORT, SESS)
        res = B.run_ops([
            {"op": "viewport", "width": 1400, "height": 1000},
            {"op": "goto", "url": url, "settle": 3000},
            {"op": "wait", "ms": 700},
            {"op": "eval", "label": "pre", "js":
                "JSON.stringify({stereo:document.getElementById('selStereo').value,planHidden:document.getElementById('planHint').hidden,"
                "plan:document.getElementById('planHint').textContent.slice(0,90),cols:document.getElementById('inCols').value,sq:document.getElementById('inSq').value})"},
            {"op": "click", "sel": "#btnRun"},
            {"op": "wait", "ms": 8000},
            {"op": "eval", "label": "ready", "js": READY_JS},
            {"op": "eval", "label": "state", "js":
                "(()=>{const d=S.data,g=id=>document.getElementById(id),step=S.steps[S.step];"
                "return JSON.stringify({ok:d.ok,n:d.n_frames,nok:d.n_ok,planOk:!!(d.plan&&d.plan.available),bp:!!(d.board_pose&&d.board_pose.summary),"
                "nSteps:S.steps.length,theory0:step.theoryAbs,step0Ok:step.ok,roStep:g('roStep').textContent,roPx:g('roPx').textContent,roMm:g('roMm').textContent,"
                "roTh:g('roTheory').textContent,roDiff:g('roDiff').textContent,roFocus:g('roFocus').textContent,roPxSub:g('roPxSub').textContent,"
                "rows:g('tblStepBody').children.length,centerRow:g('tblStepBody').children[0]?g('tblStepBody').children[0].textContent.slice(0,40):'',"
                "sum:g('stepSummary').textContent,stats:g('stepStats').textContent,meta:g('stepTableMeta').textContent,"
                "hint:g('stepChartHint').textContent,trig:g('trigBox').textContent,piece:g('pieceBox').textContent,"
                "maxDiff:(()=>{let m=0;S.steps.forEach(st=>{if(!st.ok)return;st.stat&&(m=Math.max(m,st.stat.meanDiff===null?0:Math.abs(st.stat.meanDiff)));});return m;})(),"
                "maxCornerDiff:(()=>{let m=0;S.steps.forEach(st=>{if(!st.ok)return;st.rows.forEach(r=>{if(r.k>=0&&r.diff!==null)m=Math.max(m,Math.abs(r.diff));});});return m;})()});})()"},
            {"op": "shot", "path": str(EVID / "10-合成闭环-左图右图.png")},
            {"op": "eval", "label": "layout", "js":
                "(()=>{const g=id=>document.getElementById(id),vr=g('viewer').getBoundingClientRect(),cw=g('cvStep').getBoundingClientRect(),wp=g('cardView').getBoundingClientRect();"
                "const ls=[...document.querySelectorAll('.row label')].filter(l=>l.offsetParent!==null),hs=ls.map(l=>l.getBoundingClientRect().height);"
                "const card=document.getElementById('cardWork').getBoundingClientRect();"
                "return JSON.stringify({noOverflow:document.documentElement.scrollWidth<=window.innerWidth+1,scrollW:document.documentElement.scrollWidth,innerW:window.innerWidth,"
                "labelMaxH:Math.max(...hs),viewerW:Math.round(vr.width),viewerH:Math.round(vr.height),chartW:Math.round(cw.width),chartH:Math.round(cw.height),"
                "viewerLeftSmaller:vr.width<cw.width*0.6,chartRightOfPhoto:cw.left>=wp.right-1,cardWorkVisible:!g('cardWork').hidden,cardStepsVisible:!g('cardSteps').hidden,cardAnalysisVisible:!g('cardAnalysis').hidden});})()"},
            {"op": "eval", "label": "measure", "js": MEASURE_STEP_JS},
            {"op": "eval", "label": "next2", "js":
                "(()=>{const g=id=>document.getElementById(id);g('btnNext').click();const a={f:S.frame,s:S.step,ro:g('roStep').textContent};g('btnNext').click();"
                "return JSON.stringify({a,b:{f:S.frame,s:S.step,ro:g('roStep').textContent,px:g('roPx').textContent,mm:g('roMm').textContent,sub:g('roPxSub').textContent,hint:g('stepChartHint').textContent,meta:g('stepTableMeta').textContent},"
                "on:[...document.querySelectorAll('#stepTabs .tab')].findIndex(x=>x.classList.contains('on')),hintHasStep2:g('stepChartHint').textContent.indexOf('第 2 步')>=0});})()"},
            {"op": "eval", "label": "tabclick", "js":
                "(()=>{const bs=document.querySelectorAll('#stepTabs .tab');bs[3].click();return JSON.stringify({f:S.frame,s:S.step,ro:document.getElementById('roStep').textContent,on:[...document.querySelectorAll('#stepTabs .tab')].findIndex(x=>x.classList.contains('on')),tabText:bs[3].textContent});})()"},
            {"op": "eval", "label": "canvasclick", "js":
                "(()=>{const cv=document.getElementById('cvStep'),L=S.stepChartLayout,rect=cv.getBoundingClientRect();const i=4;const x=L.L+(i+0.5)*(L.pw/L.n);"
                "cv.dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:rect.left+x*(rect.width/L.W),clientY:rect.top+rect.height/2}));"
                "return JSON.stringify({f:S.frame,s:S.step,ro:document.getElementById('roStep').textContent});})()"},
            {"op": "eval", "label": "rowclick", "js":
                "(()=>{const rows=document.querySelectorAll('#tblStepBody tr');rows[3].click();return JSON.stringify({corner:S.corner,focus:document.getElementById('roFocus').textContent,sel:document.getElementById('selFocus').value,roPx:document.getElementById('roPx').textContent});})()"},
            {"op": "eval", "label": "sideR", "js":
                "(async()=>{const e=document.getElementById('selViewSide');e.value='R';e.dispatchEvent(new Event('change',{bubbles:true}));await new Promise(r=>setTimeout(r,700));"
                "return JSON.stringify({sub:document.getElementById('roPxSub').textContent,th:document.getElementById('thStepPx').textContent,px:document.getElementById('roPx').textContent,img:document.getElementById('img').src.split('file=')[1]});})()",
                "await": True},
            {"op": "eval", "label": "csv", "js":
                "(()=>{let cap=null;const OB=window.Blob,OC=URL.createObjectURL,OK=HTMLAnchorElement.prototype.click;"
                "window.Blob=function(p,o){cap=(p||[]).join('');return new OB(p,o);};URL.createObjectURL=()=>'blob:steptest';HTMLAnchorElement.prototype.click=function(){};"
                "try{exportStepCsv();}finally{window.Blob=OB;URL.createObjectURL=OC;HTMLAnchorElement.prototype.click=OK;}"
                "const clean=(cap||'').split(String.fromCharCode(65279)).join('').trim();const lines=clean.split(String.fromCharCode(10)).map(s=>s.split(String.fromCharCode(13)).join(''));"
                "return JSON.stringify({lines:lines.length,head:lines[0],centerRow:lines[1]||'',cornerRow:lines[2]||'',tail:lines[lines.length-1]||''});})()"},
            {"op": "console"},
        ])
        ready = B.ev(res, "ready")
        if ready != "DONE":
            res2 = B.run_ops([{"op": "wait", "ms": 6000}, {"op": "eval", "label": "ready", "js": READY_JS}])
            ready = B.ev(res2, "ready")
        pre = json.loads(B.ev(res, "pre") or "{}")
        st = json.loads(B.ev(res, "state") or "{}")
        lay = json.loads(B.ev(res, "layout") or "{}")
        ms = json.loads(B.ev(res, "measure") or "{}")
        nx = json.loads(B.ev(res, "next2") or "{}")
        tb = json.loads(B.ev(res, "tabclick") or "{}")
        cc = json.loads(B.ev(res, "canvasclick") or "{}")
        rc = json.loads(B.ev(res, "rowclick") or "{}")
        sr = json.loads(B.ev(res, "sideR") or "{}")
        csv = json.loads(B.ev(res, "csv") or "{}")

        c.add("页面预选带 plan.json 的会话：双目标定自动选好、planHint 显示闭环理论轨迹",
              pre.get("stereo") == "session:" + SESS and pre.get("planHidden") is False and "闭环" in (pre.get("plan") or ""), pre)
        c.add("合成闭环 9 帧双目追踪成功、plan 与 board_pose 都在返回里", ready == "DONE" and st.get("ok") and st.get("n") == 9 and st.get("nok") == 9 and st.get("planOk") and st.get("bp"), st.get("nok"))
        c.add("步数为 8，第 1 步理论 14.296 mm，28 角点实际与理论差异都很小（≤0.15 mm）",
              st.get("nSteps") == 8 and abs((st.get("theory0") or 0) - 14.296296) < 1e-4 and (st.get("maxCornerDiff") or 9) <= 0.15,
              (st.get("maxCornerDiff"), st.get("maxDiff")))
        c.add("第 1 步读数：帧 1→2、像素步长/实际步长/理论/差异齐全，实际≈14.30 mm",
              st.get("roStep") == "第 1 步 · 帧 1→2" and float(st.get("roPx") or 0) > 20 and abs(float(st.get("roMm") or 0) - 14.296) < 0.15
              and "14.296" in (st.get("roTh") or "") and ("差异" in (st.get("roDiff") or "")), (st.get("roStep"), st.get("roPx"), st.get("roMm"), st.get("roDiff")))
        c.add("逐步角点表：29 行（整板中心 + 28 角点），首行是整板中心，摘要含 28 个角点",
              st.get("rows") == 29 and "整板中心" in (st.get("centerRow") or "") and "28 个角点" in (st.get("sum") or ""), (st.get("rows"), st.get("sum", "")[:50]))
        c.add("布局：左侧照片窗口更小、右侧步进位移图在其右边，三张关键卡可见，无横向溢出",
              lay.get("viewerLeftSmaller") and lay.get("chartRightOfPhoto") and lay.get("cardWorkVisible") and lay.get("cardStepsVisible") and lay.get("cardAnalysisVisible")
              and lay.get("noOverflow") and (lay.get("labelMaxH") or 99) <= 40, lay)
        c.add("步进位移图画布文字：≥12 条、字号 ≥12 px、不出界不重叠",
              (ms.get("n") or 0) >= 12 and (ms.get("minFont") or 0) >= 12 and ms.get("issues") == [], ms)
        c.add("切换照片联动：连点两次下一帧 → 停在第 3 张/第 2 步，读数、步签、表头、图标题都跟着变",
              nx.get("a", {}).get("f") == 1 and nx.get("a", {}).get("s") == 0 and nx.get("b", {}).get("f") == 2 and nx.get("b", {}).get("s") == 1
              and "第 2 步 · 帧 2→3" == (nx.get("b", {}).get("ro") or "") and nx.get("on") == 1 and nx.get("hintHasStep2")
              and "第 2 / 8 步" in (nx.get("b", {}).get("meta") or ""), nx)
        c.add("点上方步签「第 4 步」→ 照片与读数跳到帧 4→5、步签高亮第 4 个", tb.get("f") == 4 and tb.get("s") == 3 and "第 4 步 · 帧 4→5" in (tb.get("ro") or "") and tb.get("on") == 3, tb)
        c.add("点右侧步进位移图第 5 槽 → 跳到第 5 步（帧 6）", cc.get("f") == 5 and cc.get("s") == 4 and "第 5 步 · 帧 5→6" in (cc.get("ro") or ""), cc)
        c.add("点逐步表「角点 3」行 → 关注点切到角点 3，读数跟着按角点 3 重算",
              rc.get("corner") == 2 and rc.get("sel") == "2" and "角点 3" in (rc.get("focus") or "") and float(rc.get("roPx") or 0) > 20, rc)
        c.add("画面切到右相机：读数改为右目像素步长、表头列名同步为右目、原图是右目",
              "右目" in (sr.get("sub") or "") and "右目" in (sr.get("th") or "") and "raw%2Fright%2F" in (sr.get("img") or ""), sr)
        c.add("逐步 CSV：1 行表头 + 8 步 × 29 点 = 233 行，表头含 实际距离_mm / 理论值_mm / 差异_mm",
              csv.get("lines") == 233 and "实际距离_mm" in (csv.get("head") or "") and "理论值_mm" in (csv.get("head") or "")
              and "差异_mm" in (csv.get("head") or "") and "中心" in (csv.get("centerRow") or "") and "角点" in (csv.get("cornerRow") or ""),
              (csv.get("lines"), (csv.get("head") or "")[:60]))
        c.add("夹角分析：给出板面与相机夹角 α、cos α，并判定存在三角函数（余弦投影）关系",
              ("α" in (st.get("trig") or "")) and ("cos α ≈" in (st.get("trig") or "")) and ("三角函数" in (st.get("trig") or "")) and ("偏小" in (st.get("trig") or "")), (st.get("trig") or "")[:80])
        c.add("分段分析：拟合上行/下行两段斜率与 R²，判定可视为一次分段函数",
              ("一次分段函数" in (st.get("piece") or "")) and ("上行段" in (st.get("piece") or "")) and ("下行段" in (st.get("piece") or ""))
              and ("R²" in (st.get("piece") or "")) and ("1.0000" in (st.get("piece") or "")), (st.get("piece") or "")[:90])
        errs = []
        for x in res.get("results") or []:
            if x.get("op") == "console":
                errs += x.get("errors") or []
        errs += res.get("pageErrors") or []
        c.add("整个流程控制台零报错 / 零页面异常", not errs, errs[:3])
        return c.summary()
    finally:
        for p in (started, br):
            if p is not None:
                try:
                    p.terminate()
                except Exception:
                    pass
        for path in (DATA_RUNS / SESS, tmp):
            try:
                shutil.rmtree(path, ignore_errors=True)
                if path.exists():
                    os.replace(str(path), str(ROOT / "out" / "_test_tmp" / ("_old_%s_%d" % (path.name, os.getpid()))))
            except OSError:
                pass


if __name__ == "__main__":
    sys.exit(main())
