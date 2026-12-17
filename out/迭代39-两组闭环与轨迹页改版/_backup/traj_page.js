const $=id=>document.getElementById(id),S={sessions:[],calibs:[],stereos:[],opt:null,data:null,frame:0,corner:-1,imgSrc:"",imgReady:false,viewSide:"L"};
const mk=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e;};
const req=(u,o)=>fetch(u,o).then(r=>r.json().catch(()=>({ok:false,error:`服务返回的不是 JSON（HTTP ${r.status}）`})),e=>({ok:false,error:`请求没发出去：${e}`}));
const jget=u=>req(u,{cache:"no-store"});
const jpost=(u,b)=>req(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b)});
const say=(m,bad)=>{const e=$("pickHint");e.textContent=m;e.className=bad?"hint err mt":"hint mt";};
const fmt=(v,n)=>(v===null||v===undefined||isNaN(v))?"—":Number(v).toFixed(n);
const esc=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));

async function init(){
  const r=await jget("/api/traj/sessions");
  if(!r.ok){say(r.error||"读取会话列表失败",true);return;}
  S.sessions=r.sessions||[];
  const rc=await jget("/api/traj/calibrations");
  S.calibs=(rc&&rc.ok&&rc.calibrations)||[];S.stereos=(rc&&rc.ok&&rc.stereo)||[];
  const sel=$("selSession");sel.innerHTML="";
  S.sessions.forEach(s=>{const o=mk("option",null,`${s.name_display||s.name}（左 ${s.left} 张 / 右 ${s.right} 张，${s.calibrated?"已标定":"未标定"}${s.truth?"，已知真值":""}）`);o.value=s.name;sel.appendChild(o);});
  const want=new URLSearchParams(location.search).get("session");
  if(want&&S.sessions.some(s=>s.name===want))sel.value=want;
  if(!S.sessions.length){say("数据目录里还没有采集会话。先回「数据处理」页拍一组照片，再回来追踪。",false);$("btnRun").disabled=true;loadBoards();return;}
  onSession();loadBoards();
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
  return `${h} · 基线 ${fmt(c.baseline_mm,2)} mm · 双目 RMS ${fmt(c.rms_px,3)} px`;
}
function stereoInfo(){
  const id=$("selStereo").value,c=(S.stereos||[]).find(x=>x.id===id),el=$("stereoInfo");
  if(!c){el.textContent="没有可用的双目标定记录：请先在数据处理页做双目标定，或用「合成双目」把左目、右目单目内参和同瞬间的双目照片解出转角与基线。";return;}
  let t;
  if(c.kind==="product"&&c.intrinsics_from&&c.intrinsics_from.L&&c.intrinsics_from.R)
    t=`左目内参来自 ${c.intrinsics_from.L}，右目内参来自 ${c.intrinsics_from.R}，外参（转角/基线）来自 ${c.pairs_from||"同一次合成"}`;
  else if(c.kind==="session") t=`内参和外参都取自会话 ${c.name} 自己的标定`;
  else t=`内参和外参都取自产物 ${c.name} 这一份结果`;
  el.textContent=`双目标定记录：${t}；基线 ${fmt(c.baseline_mm,3)} mm，相对转角 ${fmt(c.rel_rotation_deg,2)}°，标定质量 RMS ${fmt(c.rms_px,3)} px。左右内参与外参必须出自同一次标定（混用两次标定会让三角化误差变大），追踪只用这一条记录。`;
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
  const own=list.find(c=>c.kind==="session"&&c.name===cur);
  const ownOk=own&&(own.rms_px==null||own.rms_px<=0.5);
  const good=list.find(c=>c.intrinsics_from&&(c.rms_px==null||c.rms_px<=0.5));
  const ok=list.find(c=>c.rms_px==null||c.rms_px<=0.5);
  const pick=ownOk?own:(good||ok||list[0]);
  if(pick)sel.value=pick.id;
  stereoInfo();
}

function applyMode(){
  const st=$("selMode").value==="stereo";
  $("wrapSide").hidden=st;$("wrapMonoCal").hidden=st;$("wrapStereoCal").hidden=!st;$("stereoInfo").hidden=!st;
  $("wrapViewSide").hidden=!(st&&S.data&&S.data.mode==="stereo");
  modeHint();
}
function modeHint(){
  const o=S.opt;if(!o)return;
  const st=$("selMode").value==="stereo",bits=[],b=o.board;
  if(b){
    bits.push(`棋盘格参数取自${b.source}：内角点 ${b.cols} 列 × ${b.rows} 行，方格 ${b.square_mm} mm。`);
    const b2=o.board_session;
    if(b2&&(b2.cols!==b.cols||b2.rows!==b.rows||Math.abs(b2.square_mm-b.square_mm)>1e-6))
      bits.push(`采集时手填的是 ${b2.cols}×${b2.rows} @ ${b2.square_mm} mm，与标定用的不同；这里按标定结果预填，以照片里实际那块板为准，不对请直接改上面的数。`);
  }else bits.push("会话里没记棋盘格参数，请照实际用的棋盘格填「内角点列 / 行 / 方格边长」——列和行是内角点个数，不是方格数。");
  if(!st){
    const c=o.calib||{};
    if(!c.available){const pick=$("selCalib").value;bits.push(pick?`这个会话自己没有标定；标定来源已选 ${pick}（借它的内参把像素换成毫米）。`:`这个会话没有标定，也没有可借的已标定会话（${c.error||"缺标定结果"}）；请先去「数据处理」页做一次单目标定。`);}
    else bits.push("单目内参：左相机"+(c.L?"有":"没有")+"，右相机"+(c.R?"有":"没有")+"。");
  }
  if(o.truth)bits.push(`这是已知真值序列（${o.truth.direction_cn}，${o.truth.states} 帧，每帧 ${o.truth.step_px} px = ${o.truth.step_mm} mm）。`);
  say(bits.join(""),false);
  if(st)stereoInfo();
}

async function onSession(){
  const name=$("selSession").value;if(!name)return;
  say("正在读取这个会话的照片和标定信息…",false);
  const r=await jget("/api/traj/options?session="+encodeURIComponent(name));
  if(!r.ok){S.opt=null;say(r.error||"读取会话信息失败",true);return;}
  S.opt=r;
  const ss=$("selSide"),cur=ss.value;ss.innerHTML="";
  (r.sides||[]).forEach(s=>{const o=mk("option",null,`${s.side==="L"?"左相机 L":"右相机 R"}（${s.count} 张，${s.calibrated_side?"已标定":"未标定"}）`);o.value=s.side;ss.appendChild(o);});
  if([].some.call(ss.options,o=>o.value===cur))ss.value=cur;
  if(r.board){$("inCols").value=r.board.cols;$("inRows").value=r.board.rows;$("inSq").value=r.board.square_mm;}
  const both=(r.sides||[]).filter(s=>s.count>0).length>=2;
  $("selMode").value=(both&&(S.stereos||[]).length)?"stereo":"mono";
  fillCalibSel();fillStereoSel();applyMode();
}

async function run(){
  const mode=$("selMode").value;
  const body={session:$("selSession").value,mode,cols:parseInt($("inCols").value,10),rows:parseInt($("inRows").value,10),square_mm:parseFloat($("inSq").value)};
  if(mode==="stereo")body.stereo_id=$("selStereo").value;
  else{body.side=$("selSide").value;body.calib_session=$("selCalib").value||"";}
  if(!body.session){say("先选一个会话",true);return;}
  if(mode==="stereo"&&!body.stereo_id){say("没有可用的双目标定记录：请先做双目标定，或改用单相机模式",true);return;}
  $("btnRun").disabled=true;$("btnRun").textContent="正在追踪…";
  say(mode==="stereo"?"正在逐对检左右角点、三角化三维坐标，照片多的时候要等一会儿…":"正在逐帧检角点、解位姿，照片多的时候要等一会儿…",false);
  try{
    const r=await jpost("/api/traj/run",body);
    if(!r.ok){say(r.error||"追踪失败",true);return;}
    S.data=r;S.frame=r.reference_index||0;S.corner=-1;S.imgSrc="";S.imgReady=false;S.viewSide="L";
    afterRun();
  }finally{$("btnRun").disabled=false;$("btnRun").textContent="开始追踪";}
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
  const d=S.data;["cardView","cardTrack","cardChart","cardTable"].forEach(id=>{$(id).hidden=false;});
  const st=d.mode==="stereo";
  $("viewMeta").textContent=st?`${d.session} · 双目立体 · ${d.n_frames} 对（成功 ${d.n_ok} 对）· 内角点 ${d.cols}×${d.rows}、方格 ${d.square_mm} mm`
    :`${d.session} · ${d.side==="L"?"左相机":"右相机"} · ${d.n_frames} 帧（成功 ${d.n_ok} 帧）· 内角点 ${d.cols}×${d.rows}、方格 ${d.square_mm} mm`;
  $("slFrame").max=String(d.n_frames-1);
  const sf=$("selFocus");sf.innerHTML="";
  const o0=mk("option",null,`整板中心（${d.n_corners} 个内角点的平均）`);o0.value="-1";sf.appendChild(o0);
  for(let k=0;k<d.n_corners;k++){const o=mk("option",null,`角点 ${k+1}（第 ${Math.floor(k/d.cols)+1} 行，第 ${k%d.cols+1} 列）`);o.value=String(k);sf.appendChild(o);}
  S.corner=-1;sf.value="-1";S.viewSide="L";$("selViewSide").value="L";S.frame=d.reference_index||0;
  $("wrapViewSide").hidden=!st;
  let msg=st?`已算出 ${d.n_ok} / ${d.n_frames} 对（双目立体），参考帧是第 ${d.reference_index+1} 对，坐标和位移都相对它。`
    :`已算出 ${d.n_ok} / ${d.n_frames} 帧，参考帧是第 ${d.reference_index+1} 帧，位移都相对它。`;
  msg+=calDesc(d);
  if(d.n_ok<d.n_frames)msg+=`有 ${d.n_frames-d.n_ok} ${st?"对":"帧"}没用上，原因见下表「说明」列。`;
  if(d.truth&&d.truth.available){const e=d.truth.errors;msg+=` 真值对照：位移误差 RMS ${fmt(e.disp_px.rms,3)} px / ${fmt(e.disp_mm.rms,4)} mm，最大 ${fmt(e.disp_px.max,3)} px / ${fmt(e.disp_mm.max,4)} mm；角点位置最大误差 ${fmt(e.err_px.max,3)} px。`;}
  say(msg+" 第 3 张卡就是运动轨迹；点图上的角点或换「关注点」可以看别的点。",false);
  showFrame(S.frame);fillTable();drawCharts();drawTrajectory();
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

function pickCorner(k){S.corner=k;$("selFocus").value=String(k);showPoint();draw();drawCharts();fillTable();drawTrajectory();}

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
    tr.appendChild(mk("td","why",f.ok?"":(f.why||"没用上")));
    tr.onclick=()=>showFrame(i);tb.appendChild(tr);
  });
}

async function loadBoards(){
  const box=$("boards"),r=await jget("/api/traj/boards");
  box.innerHTML="";
  if(!r.ok||!(r.boards||[]).length){box.appendChild(mk("div","hint","还没生成追踪用的棋盘格图案。在项目目录运行 .venv/Scripts/python.exe 标定/make_tracking_board.py 之后再刷新本页。"));return;}
  r.boards.forEach(b=>{
    const det=mk("details","board");
    if(b.kind==="print"){
      const a=mk("a",null,"打开 PDF 打印（按 100% 实际大小）");a.href=b.pdf_url;a.target="_blank";a.rel="noopener";
      det.appendChild(mk("summary",null,`可打印棋盘格 · ${b.paper} · 内角点 ${b.cols} 列 × ${b.rows} 行 · 方格 ${b.square_mm} mm（名义）`));
      const row=mk("div","row mt");row.appendChild(a);det.appendChild(row);
      det.appendChild(mk("div","hint mt",(b.note||"")+" 页面下方带 100 mm 校验尺，打出来先用直尺量它；若打印机有缩放，把量到的方格实际毫米数填到上面的「方格边长 mm」。"));
      if(b.png_url){const im=mk("img","bimg");im.loading="lazy";im.alt=b.name;im.src=b.png_url;det.appendChild(im);}
      box.appendChild(det);return;
    }
    det.appendChild(mk("summary",null,`${b.name} · 内角点 ${b.cols} 列 × ${b.rows} 行 · 方格 ${b.square_px} px（名义 ${b.square_mm} mm）`));
    det.appendChild(mk("div","hint",`屏幕 ${(b.screen_px||[]).join("×")} px，共 ${(b.squares||[]).join("×")} 个方格。显示时整屏 1:1、不要缩放；量过实物后再填上面的方格边长。`));
    const im=mk("img","bimg");im.loading="lazy";im.alt=b.name;im.src=b.png_url;det.appendChild(im);
    box.appendChild(det);
  });
}

[["selSession","change",onSession],["selMode","change",applyMode],["selSide","change",fillCalibSel],["selStereo","change",stereoInfo],["selViewSide","change",()=>{S.viewSide=$("selViewSide").value;if(S.data)showFrame(S.frame);}],["btnRun","click",run],["btnPrev","click",()=>showFrame(S.frame-1)],["btnNext","click",()=>showFrame(S.frame+1)],["slFrame","input",()=>showFrame(+$("slFrame").value)],["selFocus","change",()=>pickCorner(+$("selFocus").value)],["btnCsv","click",exportCsv]].forEach(a=>$(a[0]).addEventListener(a[1],a[2]));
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
window.addEventListener("resize",()=>{if(S.data){draw();drawCharts();drawTrajectory();}});
init();
