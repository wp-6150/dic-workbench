/* 轨迹页的绘图与导出（画布坐标图 / 空间三视图 / CSV）；全局 S、$、fmt、mk 由 traj_page.js 提供 */
function drawChart(id,lines){
  const cv=$(id),d=S.data,W=Math.max(320,Math.round(cv.parentElement.clientWidth-20)),H=132,q=window.devicePixelRatio||1;
  cv.width=W*q;cv.height=H*q;cv.style.width=W+"px";cv.style.height=H+"px";
  const g=cv.getContext("2d");g.setTransform(q,0,0,q,0,0);g.fillStyle="#fcfcfd";g.fillRect(0,0,W,H);
  const L=58,R=10,T=8,B=20,pw=W-L-R,ph=H-T-B;let mn=0,mx=0;
  lines.forEach(l=>l.pts.forEach(p=>{mn=Math.min(mn,p.y);mx=Math.max(mx,p.y);}));
  if(mx-mn<1e-9){mx+=1;mn-=1;}
  const pd=(mx-mn)*.12;mx+=pd;mn-=pd;
  const n=Math.max(1,d.n_frames-1),X=i=>L+i/n*pw,Y=v=>T+ph-(v-mn)/(mx-mn)*ph;
  g.font="12px -apple-system,Segoe UI,sans-serif";g.lineWidth=1;g.strokeStyle="#e3e6ea";g.fillStyle="#6a737d";g.textAlign="right";g.textBaseline="middle";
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
  const k=S.corner,ok=d.frames.filter(f=>f.ok),g=(f,mm)=>k<0?(mm?f.center_disp_mm:f.center_disp_px):(mm?f.disp_mm[k]:f.disp_px[k]);
  const nm=k<0?"整板中心":`角点 ${k+1}`;
  $("lblPx").textContent=`${nm} 的像素位移 Δu / Δv（px，左相机）`;
  $("lblMm").textContent=`${nm} 的毫米位移 ΔX / ΔY / ΔZ（mm，相机系）`;
  drawChart("cvPx",[{color:"#2f6feb",pts:ok.map(f=>({x:f.index,y:g(f)[0]}))},{color:"#d1242f",pts:ok.map(f=>({x:f.index,y:g(f)[1]}))}]);
  drawChart("cvMm",[{color:"#2f6feb",pts:ok.map(f=>({x:f.index,y:g(f,1)[0]}))},{color:"#d1242f",pts:ok.map(f=>({x:f.index,y:g(f,1)[1]}))},{color:"#12a150",pts:ok.map(f=>({x:f.index,y:g(f,1)[2]}))}]);
}


function prepCv(id,H){
  const cv=$(id),W=Math.max(180,Math.round(cv.parentElement.clientWidth-20)),q=window.devicePixelRatio||1;
  cv.width=W*q;cv.height=H*q;cv.style.width=W+"px";cv.style.height=H+"px";
  const g=cv.getContext("2d");g.setTransform(q,0,0,q,0,0);g.fillStyle="#fcfcfd";g.fillRect(0,0,W,H);
  return {g,W,H};
}
/* 一张空间投影视图：等比例（同一毫米在横竖方向一样长），点旁标帧号；竖轴是 Y（画面下方为正）时向下画，是 Z（深度）时向上画 */
function drawPath(id,pts,nx,ny,cur){
  const {g,W,H}=prepCv(id,190);g.font="12px -apple-system,Segoe UI,sans-serif";
  if(!pts.length){g.fillStyle="#6a737d";g.fillText("没有可用帧",10,20);return;}
  let x0=0,x1=0,y0=0,y1=0;
  pts.forEach(p=>{x0=Math.min(x0,p.x);x1=Math.max(x1,p.x);y0=Math.min(y0,p.y);y1=Math.max(y1,p.y);});
  if(x1-x0<1e-6){x0-=1;x1+=1;}if(y1-y0<1e-6){y0-=1;y1+=1;}
  const L=8,R=8,T=20,B=22,pw=W-L-R,ph=H-T-B,px=(x1-x0)*.12,py=(y1-y0)*.12;
  x0-=px;x1+=px;y0-=py;y1+=py;
  const sc=Math.min(pw/(x1-x0),ph/(y1-y0)),cx=(x0+x1)/2,cy=(y0+y1)/2,flip=ny==="Y";
  const X=v=>L+pw/2+(v-cx)*sc,Y=v=>T+ph/2+(flip?1:-1)*(v-cy)*sc;
  g.strokeStyle="#e3e6ea";g.lineWidth=1;
  if(y0<=0&&y1>=0){g.beginPath();g.moveTo(L,Y(0));g.lineTo(L+pw,Y(0));g.stroke();}
  if(x0<=0&&x1>=0){g.beginPath();g.moveTo(X(0),T);g.lineTo(X(0),T+ph);g.stroke();}
  g.fillStyle="#6a737d";g.textBaseline="top";
  g.fillText(`${nx} ${fmt(x0,1)} ~ ${fmt(x1,1)} mm`,L+2,H-16);
  g.textAlign="right";g.fillText(`${ny} ${fmt(y0,1)} ~ ${fmt(y1,1)} mm`,W-4,4);g.textAlign="left";
  /* 轨迹线按时间从浅蓝到深蓝；帧号标签太挤就跳过，避免来回两趟的点堆成一片 */
  for(let j=1;j<pts.length;j++){
    if(pts[j].i!==pts[j-1].i+1)continue;
    const t=(j-1)/Math.max(1,pts.length-1);
    g.strokeStyle=`rgb(${Math.round(140-100*t)},${Math.round(180-100*t)},${Math.round(255-80*t)})`;g.lineWidth=1.8;
    g.beginPath();g.moveTo(X(pts[j-1].x),Y(pts[j-1].y));g.lineTo(X(pts[j].x),Y(pts[j].y));g.stroke();
  }
  const step=pts.length>32?2:1,placed=[];
  pts.forEach((p,j)=>{
    const on=p.i===cur;
    g.fillStyle=on?"#d1242f":"#2f6feb";g.beginPath();g.arc(X(p.x),Y(p.y),on?4:2.4,0,6.2832);g.fill();
    if(on||j===0||j===pts.length-1||j%step===0){
      const lx=X(p.x)+4,ly=Y(p.y)-3;
      if(on||!placed.some(q=>Math.abs(q[0]-lx)<26&&Math.abs(q[1]-ly)<13)){
        placed.push([lx,ly]);g.fillStyle=on?"#d1242f":"#57606a";g.fillText(String(p.i+1),lx,ly);
      }
    }
  });
}
function drawTrajectory(){
  const d=S.data;if(!d)return;
  const k=S.corner,ok=d.frames.filter(f=>f.ok);if(!ok.length)return;
  const p=f=>k<0?f.center_disp_mm:f.disp_mm[k],pts=ok.map(f=>({x:p(f),i:f.index}));
  drawPath("cvXY",pts.map(q=>({x:q.x[0],y:q.x[1],i:q.i})),"X","Y",S.frame);
  drawPath("cvXZ",pts.map(q=>({x:q.x[0],y:q.x[2],i:q.i})),"X","Z",S.frame);
  drawPath("cvYZ",pts.map(q=>({x:q.x[1],y:q.x[2],i:q.i})),"Y","Z",S.frame);
  let path=0;
  for(let j=1;j<pts.length;j++)if(pts[j].i===pts[j-1].i+1){const a=pts[j-1].x,b=pts[j].x;path+=Math.hypot(b[0]-a[0],b[1]-a[1],b[2]-a[2]);}
  const a=pts[0].x,b=pts[pts.length-1].x,net=Math.hypot(b[0]-a[0],b[1]-a[1],b[2]-a[2]);
  const rg=[0,1,2].map(j=>{let lo=pts[0].x[j],hi=lo;pts.forEach(q=>{lo=Math.min(lo,q.x[j]);hi=Math.max(hi,q.x[j]);});return [lo,hi];});
  const nm=k<0?"整板中心":`角点 ${k+1}`;
  $("trackMeta").textContent=`追踪点：${nm} · 共 ${pts.length} ${d.mode==="stereo"?"对":"帧"}`;
  $("trackSummary").textContent=`轨迹总长 ${fmt(path,2)} mm，起点→终点 ${fmt(net,2)} mm；位移范围 X ${fmt(rg[0][0],2)}~${fmt(rg[0][1],2)} mm、Y ${fmt(rg[1][0],2)}~${fmt(rg[1][1],2)} mm、Z(深度) ${fmt(rg[2][0],2)}~${fmt(rg[2][1],2)} mm。`;
}


function csvCell(v){const s=(v===null||v===undefined)?"":String(v);return /[",\r\n]/.test(s)?"\""+s.replace(/"/g,"\"\"")+"\"":s;}
function exportCsv(){
  const d=S.data;if(!d)return;
  const st=d.mode==="stereo",head=["帧号","文件","帧状态","点编号","点类型","行","列","u_px","v_px"];
  if(st)head.push("u右_px","v右_px");
  head.push("du_px","dv_px","X_mm","Y_mm","Z_mm","dX_mm","dY_mm","dZ_mm","重投影RMS_px","同步差ms","说明");
  const rows=[head];
  d.frames.forEach(f=>{
    const name=(f.file||"").split("/").pop();
    if(!f.ok){const r=[f.index+1,name,"失败"];while(r.length<head.length-1)r.push("");r.push(f.why||"");rows.push(r);return;}
    for(let k=-1;k<d.n_corners;k++){
      const ctr=k<0,cpx=ctr?f.center_px:f.corners[k],dp=ctr?f.center_disp_px:f.disp_px[k];
      const co=ctr?f.center_mm:f.coords_mm[k],dm=ctr?f.center_disp_mm:f.disp_mm[k];
      const r=[f.index+1,name,"成功",ctr?"中心":k+1,ctr?"整板中心":"角点",ctr?"":Math.floor(k/d.cols)+1,ctr?"":k%d.cols+1,cpx[0],cpx[1]];
      if(st){let cr;if(ctr){let sx=0,sy=0;f.corners_r.forEach(q=>{sx+=q[0];sy+=q[1];});cr=[sx/f.corners_r.length,sy/f.corners_r.length];}else cr=f.corners_r[k];r.push(cr[0],cr[1]);}
      r.push(dp[0],dp[1],co[0],co[1],co[2],dm[0],dm[1],dm[2],f.reproj_rms_px,f.sync_delta_ms==null?"":f.sync_delta_ms,"");
      rows.push(r);
    }
  });
  const text="\ufeff"+rows.map(r=>r.map(csvCell).join(",")).join("\r\n")+"\r\n";
  const a=mk("a");a.href=URL.createObjectURL(new Blob([text],{type:"text/csv;charset=utf-8"}));
  a.download=`轨迹_${d.session}_${d.mode==="stereo"?"双目":"单目"}_全部点.csv`;
  document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href),3000);
}
/* ---------- 步进位移图（左照片、右图联动：cur = S.step） ---------- */
function drawStepChart(){
  const cv=$("cvStep");if(!cv||!S.data||!S.steps||!S.steps.length)return;
  const wrap=cv.parentElement,W=Math.max(360,Math.round(wrap.clientWidth)),H=310,q=window.devicePixelRatio||1;
  cv.width=W*q;cv.height=H*q;cv.style.width=W+"px";cv.style.height=H+"px";
  const g=cv.getContext("2d");g.setTransform(q,0,0,q,0,0);
  g.fillStyle="#fcfcfd";g.fillRect(0,0,W,H);
  const steps=S.steps,n=steps.length,cur=Math.max(0,Math.min(n-1,S.step)),k=S.corner;
  const font="12px -apple-system,\"Segoe UI\",\"Microsoft YaHei\",sans-serif",fontB="600 12px -apple-system,\"Segoe UI\",\"Microsoft YaHei\",sans-serif";
  g.font=font;
  const L=54,R=16,T=18,pw=W-L-R,slot=pw/n;
  S.stepChartLayout={L,pw,n,W};
  const vals=steps.map(st=>st.ok?(st.rows.find(x=>x.k===k)||null):null);
  const hasTh=steps.some(st=>st.theoryAbs!==null);
  const mainH=hasTh?172:226,errTop=T+mainH+36,errH=48;
  let mn=Infinity,mx=-Infinity;
  vals.forEach((r,i)=>{if(!r)return;mn=Math.min(mn,r.mm);mx=Math.max(mx,r.mm);
    if(steps[i].theoryAbs!==null){mn=Math.min(mn,steps[i].theoryAbs);mx=Math.max(mx,steps[i].theoryAbs);}});
  if(!isFinite(mn)){g.fillStyle="#667085";g.fillText("没有可用的步进数据",L,T+30);return;}
  const pad=Math.max(0.8,(mx-mn)*0.35);let y0=mn-pad,y1=mx+pad;if(y1-y0<2)y1=y0+2;
  const Y=v=>T+mainH-(v-y0)/(y1-y0)*mainH,xi=i=>L+(i+0.5)*slot;
  /* 当前步底纹 */
  const bandTop=T-6,bandBot=(hasTh?errTop+errH:T+mainH)+6;
  g.fillStyle="rgba(37,99,235,.07)";g.fillRect(xi(cur)-slot/2,bandTop,slot,bandBot-bandTop);
  /* y 刻度（nice step） */
  const raw=(y1-y0)/4,mag=Math.pow(10,Math.floor(Math.log10(raw))),norm=raw/mag;
  const stp=mag*(norm<=1?1:norm<=2?2:norm<=2.5?2.5:norm<=5?5:10);
  g.strokeStyle="#e8ecf1";g.lineWidth=1;g.fillStyle="#667085";g.textAlign="right";g.textBaseline="middle";
  for(let t=Math.ceil(y0/stp-1e-9)*stp;t<=y1+1e-9;t+=stp){
    const y=Y(t);if(y<T-0.5||y>T+mainH+0.5)continue;
    g.beginPath();g.moveTo(L,y);g.lineTo(L+pw,y);g.stroke();
    g.fillText(t.toFixed(stp<0.5?2:1),L-7,y);
  }
  g.strokeStyle="#cfd6de";g.beginPath();g.moveTo(L,T+mainH);g.lineTo(L+pw,T+mainH);g.stroke();
  /* 理论步长：每步一段短横线 */
  if(hasTh){
    g.strokeStyle="#12a150";g.lineWidth=2.5;g.lineCap="round";
    steps.forEach((st,i)=>{if(st.theoryAbs===null)return;const y=Y(st.theoryAbs);g.beginPath();g.moveTo(xi(i)-slot*0.34,y);g.lineTo(xi(i)+slot*0.34,y);g.stroke();});
  }
  /* 实测折线 + 点 */
  g.strokeStyle="#2563eb";g.lineWidth=2;g.lineJoin="round";g.lineCap="round";
  let started=false;
  vals.forEach((r,i)=>{if(!r){started=false;return;}const x=xi(i),y=Y(r.mm);if(!started){g.beginPath();g.moveTo(x,y);started=true;}else g.lineTo(x,y);});
  g.stroke();
  vals.forEach((r,i)=>{
    if(!r)return;const x=xi(i),y=Y(r.mm);
    g.fillStyle="#2563eb";g.beginPath();g.arc(x,y,3.2,0,6.2832);g.fill();
    if(i===cur){g.strokeStyle="#c2410c";g.lineWidth=2;g.beginPath();g.arc(x,y,6,0,6.2832);g.stroke();}
  });
  const cr=vals[cur];
  if(cr){
    const x=Math.max(L+24,Math.min(W-R-24,xi(cur))),y=Y(cr.mm);
    const txt=cr.mm.toFixed(2),tw=g.measureText(txt).width;
    let ty=y-12;if(ty<T+14)ty=y+19;
    g.fillStyle="rgba(255,255,255,.92)";g.fillRect(x-tw/2-3,ty-8,tw+6,15);
    g.fillStyle="#1c2128";g.textAlign="center";g.textBaseline="middle";g.font=fontB;
    g.fillText(txt,x,ty-1);g.font=font;
  }
  /* 差异条带 */
  if(hasTh){
    const eMid=errTop+errH/2,half=errH/2-3;
    let maxAbs=0;steps.forEach((st,i)=>{const r=vals[i];if(st.theoryAbs===null||!r||r.diff===null)return;maxAbs=Math.max(maxAbs,Math.abs(r.diff));});
    const dmax=Math.max(0.15,maxAbs*1.15);
    g.strokeStyle="#d7dde5";g.lineWidth=1;g.beginPath();g.moveTo(L,eMid);g.lineTo(L+pw,eMid);g.stroke();
    g.fillStyle="#667085";g.textAlign="right";g.textBaseline="middle";
    g.fillText("差异",L-7,errTop+6);g.fillText("±"+dmax.toFixed(2),L-7,errTop+20);
    steps.forEach((st,i)=>{
      const r=vals[i];if(st.theoryAbs===null||!r||r.diff===null)return;
      const x=xi(i),w=slot*0.5,h=Math.max(1,Math.abs(r.diff)/dmax*half);
      g.fillStyle=r.diff>=0?"#c2410c":"#0e7490";
      g.fillRect(x-w/2,r.diff>=0?eMid-h:eMid,w,h);
      if(i===cur){g.strokeStyle="#1c2128";g.lineWidth=1.5;g.strokeRect(x-w/2,r.diff>=0?eMid-h:eMid,w,h);}
    });
  }
  /* 横轴：帧对 */
  g.textAlign="center";g.textBaseline="middle";
  steps.forEach((st,i)=>{
    g.font=(i===cur)?fontB:font;
    g.fillStyle=(i===cur)?"#2563eb":"#475467";
    g.fillText(`${st.a+1}→${st.b+1}`,xi(i),H-10);
  });
}

function exportStepCsv(){
  const d=S.data;if(!d||!S.steps)return;
  const head=["步号","从帧","到帧","点位","点类型","行","列","Δu_px(左)","Δv_px(左)","|Δp|_px(左)","Δu_px(右)","Δv_px(右)","|Δp|_px(右)","ΔX_mm","ΔY_mm","ΔZ_mm","实际距离_mm","理论有符号_mm","理论值_mm","差异_mm","差异/理论_pct","备注"];
  const num=(v,nd)=>(v===null||v===undefined)?"":Number(v).toFixed(nd);
  const rows=[head];
  S.steps.forEach((st,i)=>{
    if(!st.ok){const r=[i+1,st.a+1,st.b+1];while(r.length<head.length-1)r.push("");r.push(st.why||"这一帧没用上");rows.push(r);return;}
    st.rows.forEach(x=>{
      rows.push([i+1,st.a+1,st.b+1,x.k<0?"中心":String(x.k+1),x.k<0?"整板中心":"角点",
        x.k<0?"":String(x.r),x.k<0?"":String(x.c),
        num(x.du,4),num(x.dv,4),num(x.px,4),num(x.duR,4),num(x.dvR,4),num(x.pxR,4),
        num(x.dx,4),num(x.dy,4),num(x.dz,4),num(x.mm,4),
        st.theorySigned===null?"":num(st.theorySigned,4),st.theoryAbs===null?"":num(st.theoryAbs,4),
        x.diff===null?"":num(x.diff,4),
        x.diff===null?"":num(100*x.diff/st.theoryAbs,3),
        (x.diff!==null&&Math.abs(x.diff)>=0.5)?"差异≥0.5mm":""]);
    });
  });
  const text="\ufeff"+rows.map(r=>r.map(csvCell).join(",")).join("\r\n")+"\r\n";
  const a=mk("a");a.href=URL.createObjectURL(new Blob([text],{type:"text/csv;charset=utf-8"}));
  a.download=`逐步角点误差_${d.session}_${d.mode==="stereo"?"双目":"单目"}.csv`;
  document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href),3000);
}

/* 追踪用棋盘格清单（原在 traj_page.js，挪到这里给第 8 张卡用） */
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
