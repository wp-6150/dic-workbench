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
  head.push("du_px","dv_px","X_mm","Y_mm","Z_mm","dX_mm","dY_mm","dZ_mm","重投影RMS_px","说明");
  const rows=[head];
  d.frames.forEach(f=>{
    const name=(f.file||"").split("/").pop();
    if(!f.ok){const r=[f.index+1,name,"失败"];while(r.length<head.length-1)r.push("");r.push(f.why||"");rows.push(r);return;}
    for(let k=-1;k<d.n_corners;k++){
      const ctr=k<0,cpx=ctr?f.center_px:f.corners[k],dp=ctr?f.center_disp_px:f.disp_px[k];
      const co=ctr?f.center_mm:f.coords_mm[k],dm=ctr?f.center_disp_mm:f.disp_mm[k];
      const r=[f.index+1,name,"成功",ctr?"中心":k+1,ctr?"整板中心":"角点",ctr?"":Math.floor(k/d.cols)+1,ctr?"":k%d.cols+1,cpx[0],cpx[1]];
      if(st){let cr;if(ctr){let sx=0,sy=0;f.corners_r.forEach(q=>{sx+=q[0];sy+=q[1];});cr=[sx/f.corners_r.length,sy/f.corners_r.length];}else cr=f.corners_r[k];r.push(cr[0],cr[1]);}
      r.push(dp[0],dp[1],co[0],co[1],co[2],dm[0],dm[1],dm[2],f.reproj_rms_px,"");
      rows.push(r);
    }
  });
  const text="\ufeff"+rows.map(r=>r.map(csvCell).join(",")).join("\r\n")+"\r\n";
  const a=mk("a");a.href=URL.createObjectURL(new Blob([text],{type:"text/csv;charset=utf-8"}));
  a.download=`轨迹_${d.session}_${d.mode==="stereo"?"双目":"单目"}_全部点.csv`;
  document.body.appendChild(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href),3000);
}

