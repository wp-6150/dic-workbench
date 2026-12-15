const $=id=>document.getElementById(id),S={sessions:[],calibs:[],opt:null,data:null,frame:0,corner:0,imgSrc:"",imgReady:false};
const mk=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e;};
const req=(u,o)=>fetch(u,o).then(r=>r.json().catch(()=>({ok:false,error:`服务返回的不是 JSON（HTTP ${r.status}）`})),e=>({ok:false,error:`请求没发出去：${e}`}));
const jget=u=>req(u,{cache:"no-store"});
const jpost=(u,b)=>req(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b)});
const say=(m,bad)=>{const e=$("pickHint");e.textContent=m;e.className=bad?"hint err mt":"hint mt";};
const fmt=(v,n)=>(v===null||v===undefined||isNaN(v))?"—":Number(v).toFixed(n);
const esc=s=>String(s).replace(/[&<>\"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));

async function init(){
  const r=await jget("/api/traj/sessions");
  if(!r.ok){say(r.error||"读取会话列表失败",true);return;}
  S.sessions=r.sessions||[];
  const rc=await jget("/api/traj/calibrations");
  S.calibs=(rc&&rc.ok&&rc.calibrations)||[];
  const sel=$("selSession");sel.innerHTML="";
  S.sessions.forEach(s=>{const o=mk("option",null,`${s.name_display||s.name}（左 ${s.left} 张 / 右 ${s.right} 张，${s.calibrated?"已标定":"未标定"}${s.truth?"，已知真值":""}）`);o.value=s.name;sel.appendChild(o);});
  const want=new URLSearchParams(location.search).get("session");
  if(want&&S.sessions.some(s=>s.name===want))sel.value=want;
  if(!S.sessions.length){say("数据目录里还没有采集会话。先回「数据处理」页拍一组照片，再回来追踪。",false);$("btnRun").disabled=true;loadBoards();return;}
  onSession();loadBoards();
}

/* 标定来源：本会话没标定过（明天实拍的追踪会话通常没标定），就借一个同相机、同分辨率已标定会话的内参 */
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
  fillCalibSel();
  const c=r.calib||{},msg=[];
  if(!c.available){const pick=$("selCalib").value;msg.push(pick?`这个会话自己没有标定；标定来源已选 ${pick}（借它的内参把像素换成毫米）。`:`这个会话没有标定，也没有可借的已标定会话（${c.error||"缺标定结果"}）；请先去「数据处理」页做一次单目标定。`);}
  else msg.push(`标定内参：左相机${c.L?"有":"没有"}，右相机${c.R?"有":"没有"}。`);
  if(r.board)msg.push(`棋盘格参数取自${r.board.source}：内角点 ${r.board.cols} 列 × ${r.board.rows} 行，方格 ${r.board.square_mm} mm。`);
  else msg.push("会话里没记棋盘格参数，请照实际用的棋盘格填「内角点列 / 行 / 方格边长」——列和行是内角点个数，不是方格数。");
  if(r.truth)msg.push(`这是已知真值序列（${r.truth.direction_cn}，${r.truth.states} 帧，每帧 ${r.truth.step_px} px = ${r.truth.step_mm} mm）。`);
  say(msg.join(""),false);
}

async function run(){
  const body={session:$("selSession").value,side:$("selSide").value,calib_session:$("selCalib").value||"",cols:parseInt($("inCols").value,10),rows:parseInt($("inRows").value,10),square_mm:parseFloat($("inSq").value)};
  if(!body.session){say("先选一个会话",true);return;}
  $("btnRun").disabled=true;$("btnRun").textContent="正在追踪…";
  say("正在逐帧检角点、解位姿，照片多的时候要等一会儿…",false);
  try{
    const r=await jpost("/api/traj/run",body);
    if(!r.ok){say(r.error||"追踪失败",true);return;}
    S.data=r;S.frame=r.reference_index||0;S.corner=0;S.imgSrc="";S.imgReady=false;
    afterRun();
  }finally{$("btnRun").disabled=false;$("btnRun").textContent="开始追踪";}
}

function afterRun(){
  const d=S.data;["cardView","cardChart","cardTable"].forEach(id=>{$(id).hidden=false;});
  $("viewMeta").textContent=`${d.session} · ${d.side==="L"?"左相机":"右相机"} · ${d.n_frames} 帧（成功 ${d.n_ok} 帧）· 内角点 ${d.cols}×${d.rows}、方格 ${d.square_mm} mm`;
  $("slFrame").max=String(d.n_frames-1);
  const sc=$("selCorner");sc.innerHTML="";
  for(let k=0;k<d.n_corners;k++){const o=mk("option",null,`角点 ${k+1}（第 ${Math.floor(k/d.cols)+1} 行，第 ${k%d.cols+1} 列）`);o.value=String(k);sc.appendChild(o);}
  sc.value="0";
  let msg=`已算出 ${d.n_ok} / ${d.n_frames} 帧，参考帧是第 ${d.reference_index+1} 帧，位移都相对它。`;
  if(d.calib)msg+=` 标定来源：${d.calib.borrowed?d.calib.source_session:"本会话"}。`;
  if(d.n_ok<d.n_frames)msg+=`有 ${d.n_frames-d.n_ok} 帧没用上，原因见下表「说明」列。`;
  if(d.truth&&d.truth.available){const e=d.truth.errors;msg+=` 真值对照：位移误差 RMS ${fmt(e.disp_px.rms,3)} px / ${fmt(e.disp_mm.rms,4)} mm，最大 ${fmt(e.disp_px.max,3)} px / ${fmt(e.disp_mm.max,4)} mm；角点位置最大误差 ${fmt(e.err_px.max,3)} px。`;}
  say(msg+" 点图上的角点或换下拉框，可以看别的角点轨迹。",false);
  showFrame(S.frame);fillTable();drawCharts();
}

function showFrame(i){
  const d=S.data;if(!d)return;
  i=Math.max(0,Math.min(d.n_frames-1,i));S.frame=i;
  $("slFrame").value=String(i);
  const f=d.frames[i];
  $("lblFrame").textContent=`第 ${i+1} / ${d.n_frames} 帧`;
  const src="/api/process/image?session="+encodeURIComponent(d.session)+"&file="+encodeURIComponent(f.file);
  if(S.imgSrc!==src){S.imgSrc=src;S.imgReady=false;$("img").src=src;}
  $("frameWhy").hidden=!!f.ok;
  if(!f.ok)$("frameWhy").textContent="这一帧没用上："+(f.why||"原因不明");
  [].forEach.call($("tblBody").children,(tr,k)=>tr.classList.toggle("on",k===i));
  showPoint();draw();
}

function showPoint(){
  const d=S.data,k=S.corner,el=$("ptInfo");if(!d||!el)return;
  const f=d.frames[S.frame],r=d.frames[d.reference_index];
  if(!f||!f.ok){el.textContent=`角点 ${k+1}：这一帧没用上，没有坐标`;return;}
  const c=v=>v.map(x=>x.toFixed(3)).join(" / ");
  el.textContent=`角点 ${k+1}（第 ${Math.floor(k/d.cols)+1} 行，第 ${k%d.cols+1} 列）· 当前帧(${S.frame+1}) X/Y/Z = ${c(f.coords_mm[k])} mm · 参考帧(${d.reference_index+1}) X/Y/Z = ${c(r.coords_mm[k])} mm · 位移 ΔX/ΔY/ΔZ = ${c(f.disp_mm[k])} mm`;
}

function pickCorner(k){S.corner=k;$("selCorner").value=String(k);showPoint();draw();drawCharts();fillTable();}

function draw(){
  const img=$("img"),cv=$("cv"),box=$("viewer");
  const br=box.getBoundingClientRect(),r=img.getBoundingClientRect();
  if(r.width<2||r.height<2){cv.width=0;cv.height=0;return;}
  cv.width=Math.round(r.width);cv.height=Math.round(r.height);
  cv.style.left=Math.round(r.left-br.left)+"px";cv.style.top=Math.round(r.top-br.top)+"px";
  const g=cv.getContext("2d");g.clearRect(0,0,cv.width,cv.height);
  const d=S.data;if(!d||!S.imgReady||!img.naturalWidth)return;
  const f=d.frames[S.frame];if(!f||!f.ok)return;
  const sx=r.width/img.naturalWidth,sy=r.height/img.naturalHeight;
  g.font="11px -apple-system,Segoe UI,sans-serif";g.textBaseline="bottom";
  f.corners.forEach((p,k)=>{
    const x=p[0]*sx,y=p[1]*sy,on=k===S.corner;
    g.beginPath();g.arc(x,y,on?5:2.5,0,6.2832);g.fillStyle=on?"#d1242f":"#2f6feb";g.fill();
    if(on){g.lineWidth=1.5;g.strokeStyle="#fff";g.stroke();}
    const t=String(k+1);
    g.lineWidth=2.5;g.strokeStyle="rgba(255,255,255,.92)";g.strokeText(t,x+4,y-4);
    g.fillStyle=on?"#d1242f":"#1f2328";g.fillText(t,x+4,y-4);
  });
}

function drawChart(id,lines){
  const cv=$(id),d=S.data,W=Math.max(320,Math.round(cv.parentElement.clientWidth-20)),H=132,q=window.devicePixelRatio||1;
  cv.width=W*q;cv.height=H*q;cv.style.width=W+"px";cv.style.height=H+"px";
  const g=cv.getContext("2d");g.setTransform(q,0,0,q,0,0);g.fillStyle="#fcfcfd";g.fillRect(0,0,W,H);
  const L=58,R=10,T=8,B=20,pw=W-L-R,ph=H-T-B;let mn=0,mx=0;
  lines.forEach(l=>l.pts.forEach(p=>{mn=Math.min(mn,p.y);mx=Math.max(mx,p.y);}));
  if(mx-mn<1e-9){mx+=1;mn-=1;}
  const pd=(mx-mn)*.12;mx+=pd;mn-=pd;
  const n=Math.max(1,d.n_frames-1),X=i=>L+i/n*pw,Y=v=>T+ph-(v-mn)/(mx-mn)*ph;
  g.font="11px -apple-system,Segoe UI,sans-serif";g.lineWidth=1;g.strokeStyle="#e3e6ea";g.fillStyle="#6a737d";g.textAlign="right";g.textBaseline="middle";
  [mn,(mn+mx)/2,mx].forEach(v=>{const y=Y(v);g.beginPath();g.moveTo(L,y);g.lineTo(L+pw,y);g.stroke();g.fillText(Math.abs(v)>=10?v.toFixed(1):v.toFixed(3),L-4,y);});
  g.textAlign="center";g.textBaseline="top";
  [0,Math.round(n/2),n].forEach(i=>g.fillText(String(i+1),X(i),T+ph+4));
  lines.forEach(l=>{
    g.strokeStyle=l.color;g.lineWidth=1.6;g.beginPath();let pv=null;
    l.pts.forEach(p=>{if(pv===null||p.x-pv>1)g.moveTo(X(p.x),Y(p.y));else g.lineTo(X(p.x),Y(p.y));pv=p.x;});
    g.stroke();g.fillStyle=l.color;
    l.pts.forEach(p=>{g.beginPath();g.arc(X(p.x),Y(p.y),2.2,0,6.2832);g.fill();});
  });
}

function drawCharts(){
  const d=S.data;if(!d)return;
  const k=S.corner,ok=d.frames.filter(f=>f.ok);
  $("lblPx").textContent=`角点 ${k+1} 的像素位移 Δu / Δv（px）`;
  $("lblMm").textContent=`角点 ${k+1} 的毫米位移 ΔX / ΔY / ΔZ（mm，相机系）`;
  drawChart("cvPx",[{color:"#2f6feb",pts:ok.map(f=>({x:f.index,y:f.disp_px[k][0]}))},{color:"#d1242f",pts:ok.map(f=>({x:f.index,y:f.disp_px[k][1]}))}]);
  drawChart("cvMm",[{color:"#2f6feb",pts:ok.map(f=>({x:f.index,y:f.disp_mm[k][0]}))},{color:"#d1242f",pts:ok.map(f=>({x:f.index,y:f.disp_mm[k][1]}))},{color:"#12a150",pts:ok.map(f=>({x:f.index,y:f.disp_mm[k][2]}))}]);
}

function fillTable(){
  const d=S.data,k=S.corner,tb=$("tblBody");tb.innerHTML="";
  d.frames.forEach((f,i)=>{
    const tr=mk("tr",i===S.frame?"on":null);
    const cells=[i+1,esc((f.file||"").split("/").pop())];
    if(f.ok)cells.push(fmt(f.disp_px[k][0],3),fmt(f.disp_px[k][1],3),fmt(f.disp_mm[k][0],4),fmt(f.disp_mm[k][1],4),fmt(f.disp_mm[k][2],4),fmt(f.coords_mm[k][0],4),fmt(f.coords_mm[k][1],4),fmt(f.coords_mm[k][2],4),fmt(f.reproj_rms_px,3));
    else cells.push("—","—","—","—","—","—","—","—","—");
    tr.innerHTML=cells.map(v=>"<td>"+v+"</td>").join("");
    tr.appendChild(mk("td","why",f.ok?"":(f.why||"没用上")));
    tr.onclick=()=>showFrame(i);tb.appendChild(tr);
  });
}

function csvCell(v){const s=(v===null||v===undefined)?"":String(v);return /[",\r\n]/.test(s)?"\""+s.replace(/"/g,"\"\"")+"\"":s;}

function exportCsv(){
  const d=S.data;if(!d)return;
  const rows=[["帧号","文件","帧状态","角点编号","行","列","u_px","v_px","du_px","dv_px","X_mm","Y_mm","Z_mm","dX_mm","dY_mm","dZ_mm","重投影RMS_px","说明"]];
  d.frames.forEach(f=>{
    const name=(f.file||"").split("/").pop();
    if(!f.ok){rows.push([f.index+1,name,"失败","","","","","","","","","","","","","","",f.why||""]);return;}
    for(let k=0;k<d.n_corners;k++){
      rows.push([f.index+1,name,"成功",k+1,Math.floor(k/d.cols)+1,k%d.cols+1,
        f.corners[k][0],f.corners[k][1],f.disp_px[k][0],f.disp_px[k][1],
        f.coords_mm[k][0],f.coords_mm[k][1],f.coords_mm[k][2],
        f.disp_mm[k][0],f.disp_mm[k][1],f.disp_mm[k][2],f.reproj_rms_px,""]);
    }
  });
  const text="\ufeff"+rows.map(r=>r.map(csvCell).join(",")).join("\r\n")+"\r\n";
  const a=mk("a");a.href=URL.createObjectURL(new Blob([text],{type:"text/csv;charset=utf-8"}));
  a.download=`轨迹_${d.session}_${d.side==="L"?"左":"右"}_全部角点.csv`;
  document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href),3000);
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

[["selSession","change",onSession],["selSide","change",fillCalibSel],["btnRun","click",run],["btnPrev","click",()=>showFrame(S.frame-1)],["btnNext","click",()=>showFrame(S.frame+1)],["slFrame","input",()=>showFrame(+$("slFrame").value)],["selCorner","change",()=>pickCorner(+$("selCorner").value)],["btnCsv","click",exportCsv]].forEach(a=>$(a[0]).addEventListener(a[1],a[2]));
$("img").addEventListener("load",()=>{S.imgReady=true;draw();});
$("img").addEventListener("error",()=>{S.imgReady=false;if(S.data&&S.imgSrc){const e=$("frameWhy");e.hidden=false;e.textContent="这一帧的原图读不出来（文件可能被移走了）";}draw();});
$("viewer").addEventListener("click",ev=>{
  const d=S.data;if(!d||!S.imgReady)return;
  const f=d.frames[S.frame];if(!f||!f.ok)return;
  const img=$("img"),r=img.getBoundingClientRect();
  if(ev.clientX<r.left||ev.clientX>r.right||ev.clientY<r.top||ev.clientY>r.bottom)return;
  const x=(ev.clientX-r.left)*img.naturalWidth/r.width,y=(ev.clientY-r.top)*img.naturalHeight/r.height;
  let best=-1,bd=Infinity;
  f.corners.forEach((p,k)=>{const dd=(p[0]-x)**2+(p[1]-y)**2;if(dd<bd){bd=dd;best=k;}});
  const tol=36*img.naturalWidth/r.width;
  if(best>=0&&bd<=tol*tol)pickCorner(best);
});
window.addEventListener("resize",()=>{if(S.data){draw();drawCharts();}});
init();
