/* 轨迹页 · 逐步位移 / 角点对照 / 夹角与分段分析。依赖 traj_page.js 的全局 S / $ / esc（运行时调用）。 */
function planInfo(){const d=S.data;return d&&d.plan&&d.plan.available?d.plan:null;}
/* 千分表真值：每一步的理论值 = 相邻两帧表读数之差（取绝对值） */
function gaugePlan(){const d=S.data,g=d&&d.gauge;if(!g||!g.available)return null;const rows=g.frames||[],by={};rows.forEach(r=>{if(r.pair!==null&&r.pair!==undefined)by[String(r.pair)]=r;});const vals=(d.frames||[]).map((f,i)=>{let r=by[String(f.pair)];if(!r&&rows[i]&&(rows[i].pair===null||rows[i].pair===undefined))r=rows[i];/* 单相机没有照片对，按帧序号对 */return r&&r.dial_mm!==null&&r.dial_mm!==undefined?r.dial_mm:null;});if(!vals.length||vals.some(v=>v===null))return null;return {kind:"gauge",available:true,sequence:vals.map((_,i)=>i),positions_mm:vals};}
function theoryPlan(){return gaugePlan()||planInfo();}
function mean2(a){let x=0,y=0;for(const p of a){x+=p[0];y+=p[1];}return [x/a.length,y/a.length];}
function medOf(arr){if(!arr.length)return null;const a=arr.slice().sort((x,y)=>x-y),m=a.length>>1;return a.length%2?a[m]:(a[m-1]+a[m])/2;}
function sgnStr(v,nd){if(v===null||v===undefined||isNaN(v))return "—";const s=Number(v).toFixed(nd);return (v>0?"+":"")+s;}
function fixed(v,nd){return (v===null||v===undefined||isNaN(v))?"—":Number(v).toFixed(nd);}

function buildSteps(){
  const d=S.data,plan=theoryPlan(),out=[];
  for(let i=1;i<d.frames.length;i++){
    const a=d.frames[i-1],b=d.frames[i],ok=a.ok&&b.ok;
    let th=null;
    if(plan&&ok){const seq=plan.sequence,pm=plan.positions_mm;if(i<seq.length)th=pm[seq[i]]-pm[seq[i-1]];}
    const thAbs=th===null?null:Math.abs(th);
    const rows=[];
    if(ok){
      for(let k=-1;k<d.n_corners;k++){
        let pxa,pxb,mma,mmb,duR=null,dvR=null,pxR=null;
        if(k<0){pxa=a.center_px;pxb=b.center_px;mma=a.center_mm;mmb=b.center_mm;}
        else{pxa=a.corners[k];pxb=b.corners[k];mma=a.coords_mm[k];mmb=b.coords_mm[k];}
        if(d.mode==="stereo"&&a.corners_r&&b.corners_r&&a.corners_r.length&&b.corners_r.length){
          const ra=k<0?mean2(a.corners_r):a.corners_r[k], rb=k<0?mean2(b.corners_r):b.corners_r[k];
          duR=rb[0]-ra[0];dvR=rb[1]-ra[1];pxR=Math.hypot(duR,dvR);
        }
        const du=pxb[0]-pxa[0],dv=pxb[1]-pxa[1],px=Math.hypot(du,dv);
        const dx=mmb[0]-mma[0],dy=mmb[1]-mma[1],dz=mmb[2]-mma[2],mm=Math.hypot(dx,dy,dz);
        rows.push({k,r:k<0?null:Math.floor(k/d.cols)+1,c:k<0?null:k%d.cols+1,
          du,dv,px,duR,dvR,pxR,dx,dy,dz,mm,diff:thAbs===null?null:mm-thAbs});
      }
    }
    const cs=rows.filter(r=>r.k>=0);
    const mean=arr=>arr.reduce((s,v)=>s+v,0)/arr.length;
    const stat=cs.length?{mean:mean(cs.map(r=>r.mm)),min:Math.min(...cs.map(r=>r.mm)),max:Math.max(...cs.map(r=>r.mm)),
      meanDiff:thAbs===null?null:mean(cs.map(r=>r.mm-thAbs)),
      rmsDiff:thAbs===null?null:Math.sqrt(mean(cs.map(r=>(r.mm-thAbs)**2))),
      maxAbsDiff:thAbs===null?null:Math.max(...cs.map(r=>Math.abs(r.mm-thAbs)))}:null;
    out.push({s:i-1,a:i-1,b:i,ok,why:ok?null:(a.ok?(b.why||"原因不明"):(a.why||"前一帧没用上")),
      theorySigned:th,theoryAbs:thAbs,rows,stat});
  }
  return out;
}

function stepIndexForFrame(f){
  const n=S.steps?S.steps.length:0;
  if(!n)return -1;
  return Math.min(Math.max(f-1,0),n-1);
}

function initSteps(){
  const d=S.data;if(!d)return;
  S.steps=buildSteps();S.step=-1;
  renderStepTabs();fillStepStats();renderAnalysis();
  if(!S.steps.length)$("cardSteps").hidden=true;
}

function initStepEvents(){
  const tabs=$("stepTabs");
  if(tabs)tabs.addEventListener("click",ev=>{
    const b=ev.target.closest(".tab");if(!b||!S.steps)return;
    const i=+b.dataset.s;if(S.steps[i])showFrame(S.steps[i].b);
  });
  const tb=$("tblStepBody");
  if(tb)tb.addEventListener("click",ev=>{
    const tr=ev.target.closest("tr[data-k]");if(tr&&S.data&&S.steps)pickCorner(+tr.dataset.k);
  });
  const csv=$("btnStepCsv");
  if(csv)csv.addEventListener("click",()=>{if(typeof exportStepCsv==="function")exportStepCsv();});
  const cv=$("cvStep");
  if(cv)cv.addEventListener("click",ev=>{
    if(!S.steps||!S.stepChartLayout)return;
    const L=S.stepChartLayout,rect=cv.getBoundingClientRect();
    const x=(ev.clientX-rect.left)*(L.W/Math.max(1,rect.width));
    const i=Math.floor((x-L.L)/(L.pw/L.n));
    if(i>=0&&i<L.n&&S.steps[i])showFrame(S.steps[i].b);
  });
}

function renderStepTabs(){
  const box=$("stepTabs");if(!box)return;box.innerHTML="";
  (S.steps||[]).forEach((st,i)=>{
    const b=document.createElement("button");
    b.className="tab"+(st.ok?"":" off");b.dataset.s=String(i);
    b.title=`第 ${i+1} 步：帧 ${st.a+1} → 帧 ${st.b+1}`+(st.ok?"":"（这一帧没用上）");
    b.innerHTML=`第 ${i+1} 步 <span class="hint">· ${st.a+1}→${st.b+1}</span>`;
    box.appendChild(b);
  });
}

function fillStepStats(){
  const box=$("stepStats");if(!box)return;box.innerHTML="";
  const d=S.data,steps=S.steps||[];
  const corners=[];steps.forEach(st=>{if(st.ok)st.rows.forEach(r=>{if(r.k>=0)corners.push(r);});});
  const withTh=corners.filter(r=>r.diff!==null);
  const stat=(k,v,sub)=>`<div class="stat"><div class="k">${k}</div><div class="v">${v}${sub?`<small>${sub}</small>`:""}</div></div>`;
  let h="";
  if(withTh.length){
    const diffs=withTh.map(r=>r.diff);
    const mad=diffs.reduce((s,v)=>s+Math.abs(v),0)/diffs.length;
    const rms=Math.sqrt(diffs.reduce((s,v)=>s+v*v,0)/diffs.length);
    const mx=Math.max(...diffs.map(Math.abs));
    h+=stat("平均绝对差异",mad.toFixed(3)+" mm","角点 × 步");
    h+=stat("差异 RMS",rms.toFixed(3)+" mm");
    h+=stat("最大 |差异|",mx.toFixed(3)+" mm");
    const csum=steps.filter(st=>st.ok&&st.theoryAbs!==null).map(st=>{const r=st.rows.find(x=>x.k<0);return r&&r.diff!==null?r.diff:null;}).filter(v=>v!==null);
    if(csum.length)h+=stat("各步差异之和",sgnStr(csum.reduce((s,v)=>s+v,0),3)+" mm","整板中心 · 路程差");
  }else if(corners.length){
    const a=corners.map(r=>r.mm);
    h+=stat("角点平均步长",(a.reduce((s,v)=>s+v,0)/a.length).toFixed(3)+" mm");
    h+=stat("步长范围",Math.min(...a).toFixed(2)+" ~ "+Math.max(...a).toFixed(2),"mm");
  }
  const f0=d.frames[0],f1=d.frames[d.frames.length-1];
  if(f0&&f1&&f0.ok&&f1.ok){
    const cl=Math.hypot(f1.center_mm[0]-f0.center_mm[0],f1.center_mm[1]-f0.center_mm[1],f1.center_mm[2]-f0.center_mm[2]);
    const tp=theoryPlan(),loop=!!(tp&&tp.closed_loop);      /* 只有闭环轨迹，"末帧−首帧"才是误差；单向走/千分表只是净位移 */
    if(loop)h+=stat("闭环误差",cl.toFixed(3)+" mm","末帧−首帧 · 中心");
    else h+=stat("首末净位移",cl.toFixed(3)+" mm","末帧−首帧 · 中心 · 非闭环");
  }
  box.innerHTML=h;
}

function syncStepUI(){
  const d=S.data;if(!d||!S.steps||!S.steps.length)return;
  const n=S.steps.length,s=stepIndexForFrame(S.frame);S.step=s;
  const st=S.steps[s],realPlan=planInfo();
  document.querySelectorAll("#stepTabs .tab").forEach((b,i)=>b.classList.toggle("on",i===s));
  $("roStep").textContent=`第 ${s+1} 步 · 帧 ${st.a+1}→${st.b+1}`;
  $("roPos").textContent=realPlan?`位置 ${realPlan.sequence[st.a]+1} → ${realPlan.sequence[st.b]+1}`:"";
  const row=st.ok?st.rows.find(r=>r.k===S.corner):null;
  if(!st.ok||!row){
    ["roPx","roMm","roTheory","roDiff"].forEach(id=>{$(id).textContent="—";});
    $("roPxSub").textContent="";$("roMmSub").textContent="";$("roFocus").textContent="";
    $("stepChartHint").textContent=`第 ${s+1} 步（帧 ${st.a+1}→${st.b+1}）没用上：${st.why||""}`;
  }else{
    const useR=(d.mode==="stereo"&&S.viewSide==="R"&&row.pxR!==null&&row.pxR!==undefined);
    const px=useR?row.pxR:row.px,du=useR?row.duR:row.du,dv=useR?row.dvR:row.dv;
    $("roPx").textContent=px.toFixed(1);
    $("roPxSub").textContent=`Δu ${sgnStr(du,1)} · Δv ${sgnStr(dv,1)} px · ${useR?"右目":"左目"}`;
    $("roMm").textContent=row.mm.toFixed(3);
    $("roMmSub").textContent=px>0.01?`三维距离 · 折算 ${(row.mm/px).toFixed(4)} mm/px`:"三维距离";
    $("roTheory").textContent=row.diff===null?"理论 —（无 plan.json）":`理论 ${st.theoryAbs.toFixed(3)} mm`;
    $("roDiff").innerHTML=row.diff===null?"差异 —":`差异 <b class="${Math.abs(row.diff)>=0.5?"v":""}">${sgnStr(row.diff,3)} mm</b>（${sgnStr(100*row.diff/st.theoryAbs,2)}%）`;
    $("roFocus").textContent=S.corner<0?"关注点：整板中心":`关注点：角点 ${S.corner+1}`;
    $("stepChartHint").textContent=`当前第 ${s+1} 步 · 帧 ${st.a+1}→${st.b+1} · 实测 ${row.mm.toFixed(3)} / 理论 ${st.theoryAbs===null?"—":st.theoryAbs.toFixed(3)} mm`;
  }
  fillStepTable();
  const gn=$("stepNote");
  if(gn)gn.textContent=gaugePlan()
    ?"实际距离 = 相邻两帧同一角点三维坐标的直线距离（相机实测）；理论值（真值）= 千分表相邻两帧读数变化（本帧读数 − 上一帧读数，取绝对值）；差异 = 实际 − 理论。千分表是单点读数，板面有转动时各角点实际距离会略有不同。"
    :"实际距离 = 相邻两帧同一角点三维坐标的直线距离；理论值 = plan.json 中该步两位置之差（纯平移，所有角点相同）；差异 = 实际 − 理论。点上方步号或切换左侧照片，本表与右图同步到该步。";
  if(typeof drawStepChart==="function")drawStepChart();
}

function fillStepTable(){
  const tb=$("tblStepBody");if(!tb)return;
  const st=S.steps&&S.steps[S.step];tb.innerHTML="";
  const right=(S.data&&S.data.mode==="stereo"&&S.viewSide==="R");
  $("thStepPx").textContent=right?"Δu px（右目）":"Δu px（左目）";
  $("thStepPxB").textContent=right?"Δv px（右目）":"Δv px（左目）";
  $("thStepPxM").textContent=right?"|Δp| px（右目）":"|Δp| px（左目）";
  if(!st)return;
  $("stepTableMeta").textContent=`第 ${S.step+1} / ${S.steps.length} 步 · 帧 ${st.a+1}→${st.b+1}`;
  if(!st.ok){
    tb.innerHTML=`<tr><td colspan="9" class="why">这一帧没用上：${esc(st.why||"原因不明")}</td></tr>`;
    $("stepSummary").textContent="";return;
  }
  st.rows.forEach(r=>{
    const useR=right&&r.pxR!==null&&r.pxR!==undefined;
    const du=useR?r.duR:r.du,dv=useR?r.dvR:r.dv,px=useR?r.pxR:r.px;
    const big=r.diff!==null&&Math.abs(r.diff)>=0.5;
    const tr=document.createElement("tr");
    tr.className=(r.k<0?"centerrow":"")+(big?" over":"");
    tr.dataset.k=String(r.k);
    tr.title=r.k<0?"整板中心（28 个内角点均值）":"点这一行切到该角点";
    tr.innerHTML=`<td>${r.k<0?"整板中心":"角点 "+(r.k+1)}</td><td>${r.k<0?"—":r.r+", "+r.c}</td>`+
      `<td>${sgnStr(du,2)}</td><td>${sgnStr(dv,2)}</td><td>${fixed(px,2)}</td><td><b>${fixed(r.mm,3)}</b></td>`+
      `<td class="thy">${r.diff===null?"—":fixed(st.theoryAbs,3)}</td>`+
      `<td class="${big?"bigdiff":""}">${r.diff===null?"—":sgnStr(r.diff,3)}</td>`+
      `<td class="muted">${r.diff===null?"—":sgnStr(100*r.diff/st.theoryAbs,2)+"%"}</td>`;
    tb.appendChild(tr);
  });
  const c=st.stat,sum=[];
  if(c){
    sum.push(`本步 ${st.rows.length-1} 个角点：实际均值 ${c.mean.toFixed(3)} mm（${c.min.toFixed(3)}~${c.max.toFixed(3)}）`);
    if(c.meanDiff!==null)sum.push(`差异均值 ${sgnStr(c.meanDiff,3)}、RMS ${c.rmsDiff.toFixed(3)}、最大 |差异| ${c.maxAbsDiff.toFixed(3)} mm`);
    else sum.push(gaugePlan()?"千分表读数不完整，未算理论值与差异":"本会话没有 plan.json，未算理论值与差异");
  }
  $("stepSummary").textContent=sum.join("；");
}

function renderAnalysis(){
  const d=S.data;if(!d)return;
  const trig=$("trigBox"),piece=$("pieceBox");
  const bp=d.board_pose&&d.board_pose.summary,plan=planInfo();
  const ratios=[];
  (S.steps||[]).forEach(st=>{if(!st.ok)return;const r=st.rows.find(x=>x.k<0);if(r&&r.mm>1e-6)ratios.push(Math.abs(r.dx)/r.mm);});
  const medR=ratios.length?medOf(ratios):null;
  let h="";
  if(bp){
    const ca=Math.cos(bp.alpha_x_deg*Math.PI/180);
    h+=`<p><b>板面姿态</b>（${bp.n} 帧刚体配准均值）：板面 X 轴 ↔ 相机 X 轴夹角 <b>α = ${bp.alpha_x_deg.toFixed(2)}°</b>（${bp.alpha_x_min.toFixed(2)}°~${bp.alpha_x_max.toFixed(2)}°）；板面法向 ↔ 相机 Z 轴 = ${bp.normal_tilt_deg.toFixed(2)}°；板面形状残差 ${bp.shape_rms_mm.toFixed(3)} mm。</p>`;
    h+=`<div class="formula">板面内沿 X 平移 s（板面 X 与相机 X 夹角 α）：\n  ΔX_cam = s·cos α      ΔZ_cam = s·sin α\n只读相机 X 分量 → ΔX_cam / s = cos α ≈ ${ca.toFixed(4)}，偏小 ${(100*(1-ca)).toFixed(2)}%</div>`;
    if(ratios.length){
      const diff=medR-ca;
      h+=`<p><b>实测核对</b>：${ratios.length} 步的 |ΔX_cam| / 三维步长 中位数 = <b>${medR.toFixed(4)}</b>（${Math.min(...ratios).toFixed(4)}~${Math.max(...ratios).toFixed(4)}）；cos α = ${ca.toFixed(4)}，两者差 ${sgnStr(diff,4)}。</p>`;
      h+=`<div class="verdict"><b>结论：存在三角函数（余弦投影）关系。</b>夹角让相机单轴分量乘上 cos α 或 sin α；位移必须取三维距离（或投影到板面方向、按 cos α 还原），不能直接拿相机 X 分量当位移。</div>`;
    }
  }else if(ratios.length){
    h+=`<p>没有板面姿态（board_pose）数据；${ratios.length} 步的 |ΔX| / 三维步长中位数 = ${medR.toFixed(4)}。若板面 X 与相机 X 轴夹角为 α，该比值应约等于 cos α。</p>`;
  }else h=`<p>没有足够的步进数据做夹角分析。</p>`;
  if(trig)trig.innerHTML=h;

  let hp="";
  if(!plan){
    hp=`<p>这个会话没有 plan.json（理论轨迹），无法判断上行/回程方向与折点；右图只画实测步长。</p>`;
    if(piece)piece.innerHTML=hp;return;
  }
  const seq=plan.sequence,pos=plan.positions_mm,steps=S.steps||[],nf=d.frames.length;
  const y=[0];
  for(let i=0;i<steps.length;i++){
    const st=steps[i],prev=y[i];
    if(!st.ok||prev===null){y.push(null);continue;}
    const r=st.rows.find(x=>x.k<0);
    const sign=st.theorySigned>=0?1:-1;
    y.push(prev+sign*r.mm);
  }
  let bpIdx=0;for(let i=1;i<Math.min(seq.length,nf);i++){if(pos[seq[i]]>pos[seq[bpIdx]])bpIdx=i;}
  function fitSeg(i0,i1){
    const xs=[],ys=[];
    for(let i=i0;i<=i1;i++){if(y[i]!==null){xs.push(i);ys.push(y[i]);}}
    const n=xs.length;if(n<2)return null;
    const mx=xs.reduce((a,b)=>a+b,0)/n,my=ys.reduce((a,b)=>a+b,0)/n;
    let sxx=0,sxy=0;for(let j=0;j<n;j++){sxx+=(xs[j]-mx)**2;sxy+=(xs[j]-mx)*(ys[j]-my);}
    const b=sxx?sxy/sxx:0,a=my-b*mx;
    let sse=0,sst=0,mxr=0;
    for(let j=0;j<n;j++){const p=a+b*xs[j];sse+=(ys[j]-p)**2;sst+=(ys[j]-my)**2;mxr=Math.max(mxr,Math.abs(ys[j]-p));}
    return {b,r2:sst>1e-12?1-sse/sst:1,maxres:mxr,n,i0:i0+1,i1:i1+1};
  }
  const segs=[];
  if(bpIdx>0)segs.push(Object.assign({name:"上行段（去程）",th:(pos[seq[bpIdx]]-pos[seq[0]])/bpIdx},fitSeg(0,bpIdx)||{}));
  if(bpIdx<nf-1)segs.push(Object.assign({name:"下行段（回程）",th:(pos[seq[nf-1]]-pos[seq[bpIdx]])/(nf-1-bpIdx)},fitSeg(bpIdx,nf-1)||{}));
  hp+=`<p>按 plan.json 的方向（+上行 / −回程）把每步实测距离累加，得到「累计位移–帧号」序列；折点在<b>帧 ${bpIdx+1}</b>（位置 ${seq[bpIdx]+1}）。</p>`;
  if(segs.length){
    hp+=`<table><thead><tr><th>段</th><th>帧范围</th><th>实测斜率</th><th>理论斜率</th><th>R²</th><th>最大残差</th></tr></thead><tbody>`;
    segs.forEach(s=>{
      hp+=`<tr><td>${s.name}</td><td>${s.i0}→${s.i1}${s.i1===s.i0?"":""}</td><td>${sgnStr(s.b,3)} mm/步</td><td>${sgnStr(s.th,3)} mm/步</td><td>${fixed(s.r2,5)}</td><td>${fixed(s.maxres,3)} mm</td></tr>`;
    });
    hp+=`</tbody></table>`;
    const good=segs.every(s=>s.r2>=0.98&&s.maxres<=0.8);
    const f0=d.frames[0],f1=d.frames[nf-1];
    let cl=null,clmax=null;
    if(f0&&f1&&f0.ok&&f1.ok){
      cl=Math.hypot(f1.center_mm[0]-f0.center_mm[0],f1.center_mm[1]-f0.center_mm[1],f1.center_mm[2]-f0.center_mm[2]);
      clmax=0;for(let k=0;k<d.n_corners;k++){const p=f0.coords_mm[k],q=f1.coords_mm[k];if(p&&q)clmax=Math.max(clmax,Math.hypot(q[0]-p[0],q[1]-p[1],q[2]-p[2]));}
    }
    const sl=segs.map(s=>sgnStr(s.b,3)).join(" / "),th=segs.map(s=>sgnStr(s.th,3)).join(" / ");
    if(good) hp+=`<div class="verdict"><b>结论：可视为一次分段函数（分段线性）。</b>${segs.length===2?"上行段、回程段各自贴近一条直线":"各段贴近一条直线"}：实测斜率 ${sl} mm/步，理论 ${th} mm/步；单步位移是分段常数平台。全程是折线（折点在位置 ${seq[bpIdx]+1}），不能当成单一直线。</div>`;
    else hp+=`<div class="warnbox"><b>结论：大体是分段线性，但含异常步。</b>各段 R² 为 ${segs.map(s=>fixed(s.r2,4)).join(" / ")}，最大残差 ${fixed(Math.max(...segs.map(s=>s.maxres)),3)} mm；剔除差异过大的步之后可按一次分段函数处理（首帧异常的会话会出现这种情况）。</div>`;
    if(cl!==null){
      const csum=steps.filter(st=>st.ok&&st.theoryAbs!==null).map(st=>{const r=st.rows.find(x=>x.k<0);return r&&r.diff!==null?r.diff:null;}).filter(v=>v!==null).reduce((s,v)=>s+v,0);
      if(plan.closed_loop)hp+=`<p>闭环核对（末帧 − 首帧）：整板中心 <b>${cl.toFixed(3)} mm</b>，角点最大 ${clmax.toFixed(3)} mm；累计净位移 ${sgnStr(y[nf-1],3)} mm。闭环误差是首末两帧的直线距离（回到起点应≈0）；各步差异之和 ${sgnStr(csum,3)} mm 是路程差，两者不是同一个数。</p>`;
      else hp+=`<p>首末核对（末帧 − 首帧）：整板中心 <b>${cl.toFixed(3)} mm</b>，角点最大 ${clmax.toFixed(3)} mm；累计净位移 ${sgnStr(y[nf-1],3)} mm。本会话不是闭环轨迹（末帧不回起点），这个距离是净位移、不是误差；各步差异之和 ${sgnStr(csum,3)} mm 是路程差。</p>`;
    }
  }else hp+=`<p>步数不足，无法拟合分段直线。</p>`;
  if(piece)piece.innerHTML=hp;
}
function signedNullable(v,nd){return (v===null||v===undefined||isNaN(v))?"—":sgnStr(v,nd);}
