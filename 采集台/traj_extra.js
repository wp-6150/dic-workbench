/* 轨迹追踪页 · 序号连续 + 会话记忆 + 上次结果恢复 + run（从 traj_page.js 拆出：单文件 20 KB 上限）。
   脚本在 traj_page.js 之前加载；这里只声明函数与常量，运行时才去取 S / $ / jget / jpost / say / afterRun。 */
const LAST_SESS="dic-traj-last-session";

/* 可见卡片的序号永远从 1 连续排：隐藏的卡片（没结果 / 千分表模式不显示的那几张）不占号，
   不会出现「1 · … 8 · …」这种跳号。卡片增删显隐之后调 renumberSections()。 */
function renumberSections(){
  let n=0;
  document.querySelectorAll("main section.card").forEach(sec=>{
    if(sec.hidden)return;
    const el=sec.querySelector("h2 .secn");if(!el)return;
    n+=1;el.textContent=String(n);
  });
}
function syncPickGrid(){const g=$("pickGrid"),b=$("cardBoards");if(g)g.classList.toggle("solo",!b||b.hidden);}
function resetResultCards(){
  ["cardWork","cardSteps","cardAnalysis","cardTrack","cardChart","cardTable","cardGauge"].forEach(id=>{const e=$(id);if(e)e.hidden=true;});
  const h=$("cardHow");if(h)h.hidden=false;
  syncPickGrid();renumberSections();
}
/* 该显示哪张棋盘格卡：平板/普通会话显示，千分表会话不显示（出结果后 arrangeCards 也会收） */
function trajSyncPick(){
  const cb=$("cardBoards"),gz=!!(S.data&&S.data.gauge&&S.data.gauge.available);
  if(cb&&!S.gaugeInfo&&!gz)cb.hidden=false;
  if(cb&&gz)cb.hidden=true;
  syncPickGrid();renumberSections();
}
/* 会话优先级：URL ?session= → 上次看的会话（localStorage）→ 空（用列表第一项） */
function trajPickSession(want){
  const has=n=>!!n&&(S.sessions||[]).some(s=>s.name===n);
  if(has(want))return want;
  let saved="";try{saved=localStorage.getItem(LAST_SESS)||"";}catch(e){}
  return has(saved)?saved:"";
}
function trajOnSessionStart(name){
  try{localStorage.setItem(LAST_SESS,name);}catch(e){}
  resetResultCards();S.data=null;
}
function trajAfterSession(){trajSyncPick();}

/* 这次请求的全部参数（缓存 key 也用它）：会话 / 模式 / 标定来源 / 棋盘格规格 */
function runBody(){
  const gauge=!!S.gaugeInfo,mode=$("selMode").value;
  const body=gauge?{session:$("selSession").value}:{session:$("selSession").value,mode,cols:parseInt($("inCols").value,10),rows:parseInt($("inRows").value,10),square_mm:parseFloat($("inSq").value)};
  if(!gauge){if(mode==="stereo"){body.stereo_id=$("selStereo").value;
    const il=$("selIntrL")?$("selIntrL").value:"",ir=$("selIntrR")?$("selIntrR").value:"";
    if(il)body.mono_left_session=il;if(ir)body.mono_right_session=ir;}
  else{body.side=$("selSide").value;body.calib_session=$("selCalib").value||"";}
  if(typeof manualVisible==="function"&&manualVisible()&&S.manual&&S.manual.available)body.truth_values=S.manual.values;}
  return body;
}
async function run(){
  const gauge=!!S.gaugeInfo,mode=$("selMode").value;
  if(!gauge&&typeof manualVisible==="function"&&manualVisible()){
    const ok=await manualSync();if(!ok)return;
  }
  const body=runBody(),useGauge=gauge||(!gauge&&!!(body.truth_values&&body.truth_values.length));
  if(!body.session){say("先选一个会话",true);return;}
  if(!gauge&&mode==="stereo"&&!body.stereo_id){say("没有可用的双目标定记录：请先做双目标定，或改用单相机模式",true);return;}
  const key=JSON.stringify(body);
  $("btnRun").disabled=true;$("btnRun").textContent=gauge?"正在对照…":"正在追踪…";
  say(useGauge?"正在按千分表真值对照算全部内角点位移（首次要解双目外参，等一会儿）…":(mode==="stereo"?"正在逐对检左右角点、三角化三维坐标，照片多的时候要等一会儿…":"正在逐帧检角点、解位姿，照片多的时候要等一会儿…"),false);
  try{
    const r=await jpost(useGauge?"/api/traj/gauge/run":"/api/traj/run",Object.assign({},body,{_key:key}));
    if(!r.ok){say(r.error||"追踪失败",true);return;}
    S.data=r;S.frame=r.reference_index||0;S.corner=-1;S.imgSrc="";S.imgReady=false;S.viewSide="L";
    afterRun();
    if(r.cached)say("用了上次的结果（照片和参数都没变，没有重算；保存于 "+String(r.saved_at||"").slice(0,16)+"）。",false);
  }finally{$("btnRun").disabled=false;$("btnRun").textContent="开始追踪";}
}
/* 再次进入页面：后端有这个会话上次落盘的结果、且参数/照片都没变 → 直接铺出来，不用重算 */
async function tryRestoreLast(){
  const body=runBody();if(!body.session)return;
  const key=JSON.stringify(body);
  const r=await jget("/api/traj/last?session="+encodeURIComponent(body.session));
  if(!(r&&r.ok&&r.available&&r.result)||r.key!==key)return;
  S.data=r.result;S.frame=r.result.reference_index||0;S.corner=-1;S.imgSrc="";S.imgReady=false;S.viewSide="L";
  afterRun();
  say("已恢复上次结果（保存于 "+String(r.saved_at||"").slice(0,16)+"），不用重新追踪；改了参数再点「开始追踪」。",false);
}

/* 双目标定来源默认选哪份：
   1) 本会话自己的双目标定（外参就是这场拍的）；
   2) 用本会话照片合成的合成双目（pairs_from === 本会话）；
   3) 都没有时，按「同一天/时间最近」选一份完整标定——不同日期相机夹角/基线可能不一样，不能只按 RMS 挑。 */
function stereoStamp(name){
  const m=String(name||"").match(/^(20\d{6})[T_](\d{6})/);
  if(!m)return 0;
  const d=m[1],t=m[2];
  const v=Date.parse(d.slice(0,4)+"-"+d.slice(4,6)+"-"+d.slice(6,8)+"T"+t.slice(0,2)+":"+t.slice(2,4)+":"+t.slice(4,6));
  return isNaN(v)?0:v;
}
function pickDefaultStereo(list,cur){
  if(!list||!list.length)return null;
  const amap=(typeof S!=="undefined"&&S.stereoAssign)||{};
  const asg=amap[cur]||"";
  if(asg){const hit=list.find(c=>c.kind==="session"&&(c.name===asg||c.id==="session:"+asg));if(hit)return hit;}
  const own=list.find(c=>c.kind==="session"&&(c.name===cur||c.id==="session:"+cur));
  if(own)return own;
  const same=list.find(c=>c.kind==="product"&&c.pairs_from===cur);
  if(same)return same;
  const t0=stereoStamp(cur);
  const good=list.filter(c=>c.intrinsics_from&&c.intrinsics_from.L&&c.intrinsics_from.R);
  const pool=good.length?good:list;
  if(t0>0){
    let best=null,bestDt=Infinity,bestRms=Infinity;
    pool.forEach(c=>{
      const t=stereoStamp(c.pairs_from||c.name||"");
      if(!t)return;
      const dt=Math.abs(t-t0),rms=(c.rms_px==null?99:c.rms_px);
      if(dt<bestDt-60000||(Math.abs(dt-bestDt)<=60000&&rms<bestRms)){best=c;bestDt=dt;bestRms=rms;}
    });
    if(best)return best;
  }
  return pool.find(c=>c.rms_px==null||c.rms_px<=0.5)||pool[0];
}
