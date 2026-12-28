const $=id=>document.getElementById(id),S={sessions:[],calibs:[],stereos:[],opt:null,data:null,frame:0,corner:-1,imgSrc:"",imgReady:false,viewSide:"L"};
const mk=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e;};
const req=(u,o)=>fetch(u,o).then(r=>r.json().catch(()=>({ok:false,error:`服务返回的不是 JSON（HTTP ${r.status}）`})),e=>({ok:false,error:`请求没发出去：${e}`}));
const jget=u=>req(u,{cache:"no-store"});
const jpost=(u,b)=>req(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b)});
const say=(m,bad)=>{const e=$("pickHint");e.textContent=m;e.className=bad?"hint err mt":"hint mt";};
const fmt=(v,n)=>(v===null||v===undefined||isNaN(v))?"—":Number(v).toFixed(n);
const esc=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
/* 挠度对比在工作台（8770 的 /bridge）：地址在这里拼，页面源码里不写死外链（test_traj 的「零外部资源」要过） */
document.querySelectorAll("a[data-wb]").forEach(a=>{a.href="http://"+location.hostname+":8770/bridge";a.target="_blank";a.rel="noopener";});
document.querySelectorAll("a[data-home]").forEach(a=>{a.href="http://"+location.hostname+":8770/";});


async function init(){
  const r=await jget("/api/traj/sessions");
  if(!r.ok){say(r.error||"读取会话列表失败",true);return;}
  const ord={traj:0,calib:1,bridge:2,other:3};
  S.sessions=(r.sessions||[]).slice().sort((a,b)=>(ord[a.purpose]===undefined?9:ord[a.purpose])-(ord[b.purpose]===undefined?9:ord[b.purpose]));
  const rc=await jget("/api/traj/calibrations");
  S.calibs=(rc&&rc.ok&&rc.calibrations)||[];S.stereos=(rc&&rc.ok&&rc.stereo)||[];
  let ra=null;try{ra=await jget("/api/stereo/assignments");}catch(e){}
  S.stereoAssign=(ra&&ra.ok&&ra.assignments)||{};S.stereoChoices=(ra&&ra.ok&&ra.choices)||{};
  fillIntrSel();
  const rg=await jget("/api/traj/gauge/sessions");
  S.gaugeMap=(rg&&rg.ok&&rg.sessions)||{};S.manualMap=(rg&&rg.ok&&rg.manual)||{};
  const sel=$("selSession");sel.innerHTML="";
  S.sessions.forEach(s=>{const base=`${s.name_display||s.name}（左 ${s.left} 张 / 右 ${s.right} 张，${s.calibrated?"已标定":"未标定"}${s.truth?"，已知真值":""}${S.gaugeMap[s.name]?"，千分表真值":""}`;const o=mk("option",null,base+(S.manualMap[s.name]?"，手动真值":"")+"）");o.value=s.name;o.dataset.base=base;sel.appendChild(o);});
  const qp=new URLSearchParams(location.search),want=qp.get("session");S.wantStereo=qp.get("stereo_id")?{session:want||"",id:qp.get("stereo_id")}:null;
  /* 会话优先级：URL ?session= → 上次看的会话（localStorage）→ 列表第一项；上次算过的结果由 extra 脚本自动恢复 */
  const pick=trajPickSession(want);if(pick)sel.value=pick;
  if(!S.sessions.length){say("数据目录里还没有采集会话。先回「数据处理」页拍一组照片，再回来追踪。",false);$("btnRun").disabled=true;loadBoards();renumberSections();return;}
  await onSession();loadBoards();renumberSections();
  if(pick)tryRestoreLast();
}

/* 单目标定来源（单相机模式用）：本会话没标定过就借一个同分辨率已标定会话的内参 */
function fillCalibSel(){
  const side=$("selSide").value,cur=$("selSession").value,sel=$("selCalib");
  const own=((S.opt&&S.opt.calib)||{})[side];
  let h=`<option value="">本会话（${own?"已标定":"未标定"}）</option>`;
  (S.calibs||[]).forEach(c=>{
    const m=c[side];if(!m)return;
    h+=`<option value="${esc(c.name)}">${esc(c.name)}${c.image_size?" · "+c.image_size.join("×"):""} · ${side} 目 fx≈${fmt(m.fx,1)}，RMS ${fmt(m.rms_px,3)} px</option>`;
  });
  sel.innerHTML=h;
  if(own){sel.value="";return;}
  const first=(S.calibs||[]).find(c=>c[side]&&c.name!==cur);
  sel.value=first?first.name:"";
}

/* 双目标定来源（双目模式用）：一条记录同时给左右内参和外参（R、T），不混用两次标定 */
/* 左/右相机内参可另选单目标定的结果（默认跟随双目标定来源） */
function fillIntrSel(){
  [["selIntrL","L"],["selIntrR","R"]].forEach(([id,side])=>{
    const sel=$(id);if(!sel)return;const cur=sel.value;
    let h='<option value="">跟随双目标定</option>';
    (S.calibs||[]).forEach(c=>{const m=c[side];if(!m)return;
      h+=`<option value="${esc(c.name)}">${esc(c.name)} · ${side==="L"?"左":"右"}目单目标定 fx≈${fmt(m.fx,1)}，RMS ${fmt(m.rms_px,3)} px</option>`;});
    sel.innerHTML=h;if(cur&&[].some.call(sel.options,o=>o.value===cur))sel.value=cur;else sel.value="";
  });
}
function stereoMatch(c){
  const sz=S.opt&&S.opt.image_size;if(!sz||!c.image_size)return true;
  return c.image_size[0]===sz[0]&&c.image_size[1]===sz[1];
}
function stereoLabel(c){
  const cur=$("selSession").value;
  let h;
  if(c.kind==="product"&&c.intrinsics_from&&c.intrinsics_from.L&&c.intrinsics_from.R)
    h=`合成双目：左内参 ${c.intrinsics_from.L} / 右内参 ${c.intrinsics_from.R}${c.pairs_from?" / 外参配对 "+c.pairs_from:""}`;
  else if(c.kind==="session") h=(c.name===cur?"本会话（自带双目）":`会话 ${c.name}（自带双目）`);
  else h=`产物 ${c.name}`;
  return `基线 ${fmt(c.baseline_mm,2)} mm · 双目 RMS ${fmt(c.rms_px,3)} px ｜ ${h}`;
}
function stereoInfo(){
  const id=$("selStereo").value,c=(S.stereos||[]).find(x=>x.id===id),el=$("stereoInfo");
  const _db=$("btnDelStereo");if(_db)_db.disabled=!id;
  if(S.gaugeInfo){el.textContent=gaugeStereoNote(S.gaugeInfo);return;}
  if(!c){el.textContent="没有可用的双目标定记录：请先在数据处理页做双目标定，或用「合成双目」把左目、右目单目内参和同瞬间的双目照片解出转角与基线。";return;}
  let t;
  if(c.kind==="product"&&c.intrinsics_from&&c.intrinsics_from.L&&c.intrinsics_from.R)
    t=`左目内参来自 ${c.intrinsics_from.L}，右目内参来自 ${c.intrinsics_from.R}，外参（转角/基线）来自 ${c.pairs_from||"同一次合成"}`;
  else if(c.kind==="session") t=`内参和外参都取自会话 ${c.name} 自己的标定`;
  else t=`内参和外参都取自产物 ${c.name} 这一份结果`;
  const ov=[];const il=($("selIntrL")||{}).value,ir=($("selIntrR")||{}).value,ci=c.intrinsics_from||{};
  if(il&&ci.L!==il)ov.push("左相机内参改用 "+il);if(ir&&ci.R!==ir)ov.push("右相机内参改用 "+ir);
  el.textContent=ov.length?`双目标定：${t}；${ov.join("，")}（外参用标定来源的配对照片重解）。`:`双目标定：${t}；基线 ${fmt(c.baseline_mm,2)} mm · RMS ${fmt(c.rms_px,3)} px。`;
  if(window.gaugeCalibNote)gaugeCalibNote(el,id);
}
function fillStereoSel(){
  const cur=$("selSession").value,sel=$("selStereo");
  const list=(S.stereos||[]).filter(stereoMatch).slice().sort((a,b)=>{
    const ai=a.intrinsics_from?0:1,bi=b.intrinsics_from?0:1;if(ai!==bi)return ai-bi;
    const ar=a.rms_px==null?9:a.rms_px,br=b.rms_px==null?9:b.rms_px;if(ar!==br)return ar-br;
    return a.name<b.name?1:-1;
  });
  sel.innerHTML="";
  list.forEach(c=>{const o=mk("option",null,stereoLabel(c));o.value=c.id;sel.appendChild(o);});
  const pick=(typeof pickDefaultStereo==="function")?pickDefaultStereo(list,cur):list[0];
  if(pick)sel.value=pick.id;
  const ch=(S.stereoChoices&&S.stereoChoices[cur])||{};
  const setOpt=(id,v)=>{const el=$(id);if(el)el.value=([].some.call(el.options,o=>o.value===v))?v:"";};
  setOpt("selIntrL",ch.left_intr||"");setOpt("selIntrR",ch.right_intr||"");
  if(typeof gaugePickStereo==="function")gaugePickStereo(sel,list,cur);
  stereoInfo();
}

function applyMode(){
  const st=$("selMode").value==="stereo";
  $("wrapSide").hidden=st;$("wrapMonoCal").hidden=st;$("wrapStereoCal").hidden=!st;$("stereoInfo").hidden=!st;
  ["wrapIntrL","wrapIntrR"].forEach(id=>{const e=$(id);if(e)e.hidden=!(st&&!S.gaugeInfo);});
  const db=$("btnDelStereo");if(db){db.hidden=!st;db.disabled=!$("selStereo").value;}
  $("wrapViewSide").hidden=!(st&&S.data&&S.data.mode==="stereo");
  modeHint();
}
function modeHint(){
  const o=S.opt;if(!o)return;
  if(S.gaugeInfo){say(gaugeModeNote(S.gaugeInfo),false);showPlanHint();if($("selMode").value==="stereo")stereoInfo();return;}
  const st=$("selMode").value==="stereo",bits=[],b=o.board||(S.calibHint&&S.calibHint.board);
  if(b)bits.push(`棋盘格：内角点 ${b.cols}×${b.rows}，方格 ${b.square_mm} mm`);
  else bits.push("棋盘格：请填内角点列×行、方格边长");
  if(o.truth)bits.push(`已知真值 · ${o.truth.states} 帧`);
  if(S.manual&&S.manual.available)bits.push(`手动真值 · ${S.manual.values.length} 帧`);
  if(!st&&!(o.calib||{}).available&&!$("selCalib").value)bits.push("这个会话未标定");
  say(bits.join(" · "),false);
  showPlanHint();
  if(st)stereoInfo();
}

function showPlanHint(){
  const el=$("planHint"),p=S.opt&&S.opt.plan;
  if(!el)return;
  if(!p){el.hidden=true;return;}
  if(!p.available){el.hidden=true;return;}
  el.hidden=false;
  el.textContent=`理论轨迹 · ${p.sequence.length} 步`+(p.closed_loop?"（闭环）":"");
}

async function onSession(){
  const name=$("selSession").value;if(!name)return;
  trajOnSessionStart(name);                  /* 记住会话 + 收起上一个会话的结果，别拿别人的图冒充 */
  if(window.gaugeReset)gaugeReset();
  say("正在读取这个会话的照片和标定信息…",false);
  const r=await jget("/api/traj/options?session="+encodeURIComponent(name));
  if(!r.ok){S.opt=null;say(r.error||"读取会话信息失败",true);return;}
  S.opt=r;
  let gi=null,ch=null;
  try{const gr=await gaugeFetchInfo(name,jget);if(gr){ch=gr.calib||null;if(gr.available)gi=gr;}}catch(e){}
  let mr=null;try{if(window.manualFetch)mr=await manualFetch(name);}catch(e){}
  S.gaugeInfo=gi;S.calibHint=ch;
  const ss=$("selSide"),cur=ss.value;ss.innerHTML="";
  (r.sides||[]).forEach(s=>{const o=mk("option",null,`${s.side==="L"?"左相机 L":"右相机 R"}（${s.count} 张，${s.calibrated_side?"已标定":"未标定"}）`);o.value=s.side;ss.appendChild(o);});
  if([].some.call(ss.options,o=>o.value===cur))ss.value=cur;
  if(r.board){$("inCols").value=r.board.cols;$("inRows").value=r.board.rows;$("inSq").value=r.board.square_mm;}
  if(window.gaugeFillBoard)gaugeFillBoard(gi,ch);
  if(window.manualApply)manualApply(mr,r,gi);
  const both=(r.sides||[]).filter(s=>s.count>0).length>=2;
  $("selMode").value=gi?"stereo":((both&&(S.stereos||[]).length)?"stereo":"mono");
  $("selMode").disabled=!!gi;
  fillCalibSel();fillStereoSel();applyMode();
  if(window.manualRefreshStatus)manualRefreshStatus();
  trajAfterSession();
}

function calDesc(d){
  const c=d.calib;if(!c)return "";
  if(c.mode==="stereo"){
    let t="标定记录：";
    if(c.intrinsics_from&&c.intrinsics_from.L&&c.intrinsics_from.R)t+=`左内参 ${c.intrinsics_from.L}、右内参 ${c.intrinsics_from.R}、外参 ${c.pairs_from||"同次"}；`;
    else if(c.source_kind==="product")t+=`产物 ${c.source_name}；`;
    else t+=`本会话 ${c.source_name||d.session}；`;
    return t+`基线 ${fmt(c.stereo.baseline_mm,3)} mm、标定 RMS ${fmt(c.stereo.rms_px,3)} px。`;
  }
  return ` 标定来源：${c.borrowed?c.source_session:"本会话"}。`;
}

function afterRun(){
  const d=S.data;["cardWork","cardView","cardSteps","cardAnalysis","cardTrack","cardChart","cardTable"].forEach(id=>{$(id).hidden=false;});
  const st=d.mode==="stereo";
  $("viewMeta").textContent=st?`${d.session} · 双目立体 · ${d.n_frames} 对（成功 ${d.n_ok} 对）· 内角点 ${d.cols}×${d.rows}、方格 ${d.square_mm} mm`
    :`${d.session} · ${d.side==="L"?"左相机":"右相机"} · ${d.n_frames} 帧（成功 ${d.n_ok} 帧）· 内角点 ${d.cols}×${d.rows}、方格 ${d.square_mm} mm`;
  $("slFrame").max=String(d.n_frames-1);
  const sf=$("selFocus");sf.innerHTML="";
  const o0=mk("option",null,`整板中心（${d.n_corners} 个内角点的平均）`);o0.value="-1";sf.appendChild(o0);
  for(let k=0;k<d.n_corners;k++){const o=mk("option",null,`角点 ${k+1}（第 ${Math.floor(k/d.cols)+1} 行，第 ${k%d.cols+1} 列）`);o.value=String(k);sf.appendChild(o);}
  S.corner=-1;sf.value="-1";S.viewSide="L";$("selViewSide").value="L";S.frame=d.reference_index||0;
  $("wrapViewSide").hidden=!st;
  let msg=st?`已算出 ${d.n_ok} / ${d.n_frames} 对 · 参考帧第 ${d.reference_index+1} 对`
    :`已算出 ${d.n_ok} / ${d.n_frames} 帧 · 参考帧第 ${d.reference_index+1} 帧`;
  if(d.swapped_lr)msg+="；这场的左右照片与标定来源相反（相机编号重启后可能互换），已按物理相机对调后计算";
  if(!(d.gauge&&d.gauge.available))msg+=calDesc(d);
  if(d.n_ok<d.n_frames)msg+=`；${d.n_frames-d.n_ok} ${st?"对":"帧"}没用上（见逐帧表说明）`;
  if(d.truth&&d.truth.available){const e=d.truth.errors;msg+=` · 真值位移误差 RMS ${fmt(e.disp_mm.rms,4)} mm`;}
  const sy=d.frames.map(f=>f.sync_delta_ms).filter(v=>v!==null&&v!==undefined);
  const bgt=d.sync_budget_ms, hasBgt=bgt!==null&&bgt!==undefined;
  const overN=hasBgt?sy.filter(v=>v>bgt).length:0;
  if(overN)msg+=`注意：有 ${overN} ${st?"对":"帧"}同步差超过判废线 ${fmt(bgt,1)} ms，见逐帧表「同步差 ms」列。`;
  const sn=$("syncNote");
  if(sn){
    let t="同步差 = 同一对左右两张照片抓帧完成时刻之差（ms）"+(hasBgt?"，判废线 "+fmt(bgt,1)+" ms":"")+"；它量的是电脑取帧完成的时刻，不是快门打开的时刻，板子运动时不能拿它当曝光同步的证明。";
    t+=sy.length?`本场最大 ${fmt(Math.max(...sy),2)} ms。`:"这个会话没有采集记录（manifest.jsonl）或没记同步差，所以这一列显示「—」。";
    sn.textContent=t;
  }
  say(msg,false);
  S.steps=null;S.step=-1;if(typeof initSteps==="function")initSteps();
  showFrame(S.frame);fillTable();drawCharts();drawTrajectory();
  if(typeof arrangeCards==="function")arrangeCards(d);else if(typeof renderGauge==="function")renderGauge(d.gauge||null);
  renumberSections();
  trajSyncPick();
}

function curCorners(f){
  const d=S.data;
  return (d.mode==="stereo"&&S.viewSide==="R"&&f.corners_r&&f.corners_r.length)?f.corners_r:f.corners;
}
function showFrame(i){
  const d=S.data;if(!d)return;
  i=Math.max(0,Math.min(d.n_frames-1,i));S.frame=i;
  $("slFrame").value=String(i);
  const f=d.frames[i],st=d.mode==="stereo",rt=st&&S.viewSide==="R";
  $("lblFrame").textContent=`第 ${i+1} / ${d.n_frames} ${st?"对":"帧"}`;
  const src="/api/process/image?session="+encodeURIComponent(d.session)+"&file="+encodeURIComponent(rt?f.file_r:f.file);
  if(S.imgSrc!==src){S.imgSrc=src;S.imgReady=false;$("img").src=src;}
  $("frameWhy").hidden=!!f.ok;
  if(!f.ok)$("frameWhy").textContent="这一"+(st?"对":"帧")+"没用上："+(f.why||"原因不明");
  [].forEach.call($("tblBody").children,(tr,k)=>tr.classList.toggle("on",k===i));
  showPoint();draw();
  if(S.steps&&typeof syncStepUI==="function")syncStepUI();
}

function showPoint(){
  const d=S.data,k=S.corner,el=$("ptInfo");if(!d||!el)return;
  const f=d.frames[S.frame],r=d.frames[d.reference_index];
  if(!f||!f.ok){el.textContent=(k<0?"整板中心":"角点 "+(k+1))+"：这一"+(d.mode==="stereo"?"对":"帧")+"没用上，没有坐标";return;}
  const c=v=>v.map(x=>x.toFixed(3)).join(" / ");
  if(k<0){
    el.textContent=`整板中心（${d.n_corners} 个内角点的平均）· 当前帧(${S.frame+1}) X/Y/Z = ${c(f.center_mm)} mm · 参考帧(${d.reference_index+1}) X/Y/Z = ${c(r.center_mm)} mm · 位移 ΔX/ΔY/ΔZ = ${c(f.center_disp_mm)} mm`;
    return;
  }
  el.textContent=`角点 ${k+1}（第 ${Math.floor(k/d.cols)+1} 行，第 ${k%d.cols+1} 列）· 当前帧(${S.frame+1}) X/Y/Z = ${c(f.coords_mm[k])} mm · 参考帧(${d.reference_index+1}) X/Y/Z = ${c(r.coords_mm[k])} mm · 位移 ΔX/ΔY/ΔZ = ${c(f.disp_mm[k])} mm`;
}

function pickCorner(k){S.corner=k;$("selFocus").value=String(k);showPoint();draw();drawCharts();fillTable();drawTrajectory();if(S.steps&&typeof syncStepUI==="function")syncStepUI();}

function draw(){
  const img=$("img"),cv=$("cv"),box=$("viewer");
  const br=box.getBoundingClientRect(),r=img.getBoundingClientRect();
  if(r.width<2||r.height<2){cv.width=0;cv.height=0;return;}
  cv.width=Math.round(r.width);cv.height=Math.round(r.height);
  cv.style.left=Math.round(r.left-br.left)+"px";cv.style.top=Math.round(r.top-br.top)+"px";
  const g=cv.getContext("2d");g.clearRect(0,0,cv.width,cv.height);
  const d=S.data;if(!d||!S.imgReady||!img.naturalWidth)return;
  const f=d.frames[S.frame];if(!f||!f.ok)return;
  const sx=r.width/img.naturalWidth,sy=r.height/img.naturalHeight,cs=curCorners(f);
  g.font="12px -apple-system,Segoe UI,sans-serif";g.textBaseline="bottom";
  if(S.corner<0&&cs.length){
    let mx=0,my=0;cs.forEach(p=>{mx+=p[0];my+=p[1];});mx/=cs.length;my/=cs.length;
    g.strokeStyle="#d1242f";g.lineWidth=2;const X=mx*sx,Y=my*sy;
    g.beginPath();g.moveTo(X-6,Y);g.lineTo(X+6,Y);g.moveTo(X,Y-6);g.lineTo(X,Y+6);g.stroke();
  }
  cs.forEach((p,k)=>{
    const x=p[0]*sx,y=p[1]*sy,on=k===S.corner;
    g.beginPath();g.arc(x,y,on?5:2.5,0,6.2832);g.fillStyle=on?"#d1242f":"#2f6feb";g.fill();
    if(on){g.lineWidth=1.5;g.strokeStyle="#fff";g.stroke();}
    const t=String(k+1);
    g.lineWidth=2.5;g.strokeStyle="rgba(255,255,255,.92)";g.strokeText(t,x+4,y-4);
    g.fillStyle=on?"#d1242f":"#1f2328";g.fillText(t,x+4,y-4);
  });
}

function fillTable(){
  const d=S.data,k=S.corner,tb=$("tblBody");tb.innerHTML="";
  d.frames.forEach((f,i)=>{
    const tr=mk("tr",i===S.frame?"on":null),cells=[i+1,esc((f.file||"").split("/").pop())];
    if(f.ok){
      const cpx=k<0?f.center_px:f.corners[k],dp=k<0?f.center_disp_px:f.disp_px[k];
      const co=k<0?f.center_mm:f.coords_mm[k],dm=k<0?f.center_disp_mm:f.disp_mm[k];
      cells.push(fmt(dp[0],3),fmt(dp[1],3),fmt(dm[0],4),fmt(dm[1],4),fmt(dm[2],4),fmt(co[0],4),fmt(co[1],4),fmt(co[2],4),fmt(f.reproj_rms_px,3));
    }else cells.push("—","—","—","—","—","—","—","—","—");
    tr.innerHTML=cells.map(v=>"<td>"+v+"</td>").join("");
    const sv=f.sync_delta_ms,bgt=d.sync_budget_ms;
    const over=sv!==null&&sv!==undefined&&bgt!==null&&bgt!==undefined&&sv>bgt;
    tr.appendChild(mk("td","num"+(over?" over":""),sv===null||sv===undefined?"—":fmt(sv,3)));
    tr.appendChild(mk("td","why",f.ok?"":(f.why||"没用上")));
    tr.onclick=()=>showFrame(i);tb.appendChild(tr);
  });
}

[["selSession","change",onSession],["selMode","change",applyMode],["selSide","change",fillCalibSel],["selStereo","change",stereoInfo],["selIntrL","change",stereoInfo],["selIntrR","change",stereoInfo],["selViewSide","change",()=>{S.viewSide=$("selViewSide").value;if(S.data)showFrame(S.frame);}],["btnRun","click",run],["btnPrev","click",()=>showFrame(S.frame-1)],["btnNext","click",()=>showFrame(S.frame+1)],["slFrame","input",()=>showFrame(+$("slFrame").value)],["selFocus","change",()=>pickCorner(+$("selFocus").value)],["btnCsv","click",exportCsv]].forEach(a=>$(a[0]).addEventListener(a[1],a[2]));
$("img").addEventListener("load",()=>{S.imgReady=true;draw();});
$("img").addEventListener("error",()=>{S.imgReady=false;if(S.data&&S.imgSrc){const e=$("frameWhy");e.hidden=false;e.textContent="这一帧的原图读不出来（文件可能被移走了）";}draw();});
$("viewer").addEventListener("click",ev=>{
  const d=S.data;if(!d||!S.imgReady)return;
  const f=d.frames[S.frame];if(!f||!f.ok)return;
  const img=$("img"),r=img.getBoundingClientRect();
  if(ev.clientX<r.left||ev.clientX>r.right||ev.clientY<r.top||ev.clientY>r.bottom)return;
  const x=(ev.clientX-r.left)*img.naturalWidth/r.width,y=(ev.clientY-r.top)*img.naturalHeight/r.height;
  let best=-1,bd=Infinity;
  curCorners(f).forEach((p,k)=>{const dd=(p[0]-x)**2+(p[1]-y)**2;if(dd<bd){bd=dd;best=k;}});
  const tol=36*img.naturalWidth/r.width;
  if(best>=0&&bd<=tol*tol)pickCorner(best);
});
window.addEventListener("resize",()=>{if(S.data){draw();drawCharts();drawTrajectory();if(S.steps&&typeof drawStepChart==="function")drawStepChart();}});

initStepEvents();init();
