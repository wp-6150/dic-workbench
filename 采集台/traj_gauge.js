/* 轨迹追踪页 · 千分表真值卡片 + 按会话类型自动切换页面图表（与平板追踪 truth.json 分开）。 */
(function(){
  let lastG=null;
  const gid=i=>document.getElementById(i);
  const fmtV=(v,n)=>(v===null||v===undefined||isNaN(v))?'—':Number(v).toFixed(n);
  function stat(k,v,unit){return '<div class="stat"><div class="k">'+k+'</div><div class="v">'+v+(unit?'<small>'+unit+'</small>':'')+'</div></div>';}
  window.gaugeReset=function(){if(typeof S!=='undefined'){S.gaugeInfo=null;S.calibHint=null;}const c=gid('cardGauge');if(c)c.hidden=true;if(typeof renumberSections==='function')renumberSections();};
  window.gaugeFetchInfo=async function(name,jget){const gr=await jget('/api/traj/gauge?session='+encodeURIComponent(name));return (gr&&gr.ok)?gr:null;};
  window.gaugeFillBoard=function(gi,ch){const b=gi&&gi.binding?gi.binding:null;if(b){gid('inCols').value=b.cols;gid('inRows').value=b.rows;gid('inSq').value=b.square_mm;return;}const bd=ch&&ch.board;if(bd&&bd.cols&&bd.rows&&bd.square_mm){gid('inCols').value=bd.cols;gid('inRows').value=bd.rows;gid('inSq').value=bd.square_mm;}};
  window.gaugePickStereo=function(sel,list,cur){const has=id=>!!id&&list.some(c=>c.id===id);const ws=(typeof S!=='undefined'&&S.wantStereo&&S.wantStereo.session===cur)?S.wantStereo.id:null;const cs=(typeof S!=='undefined'&&S.calibHint&&S.calibHint.available)?S.calibHint.product_id:null;if(has(ws))sel.value=ws;else if(has(cs))sel.value=cs;};
  window.gaugeCalibNote=function(el,id){const c=(typeof S!=='undefined'&&S.calibHint)||null;if(!c||!c.available||id!==c.product_id)return;const r=c.recipe||{};el.textContent='已自动选中合成双目结果（左 '+r.left_session+' / 右 '+r.right_session+' / 配对 '+r.pair_session+'）';};
  window.gaugeStereoNote=function(gi){const c=(gi&&gi.calib)||{},r=c.recipe||{};return c.available?('已自动选中合成双目结果（左内参 '+r.left_session+' / 右内参 '+r.right_session+' / 配对照片 '+r.pair_session+'）'):'标定来源：追踪时自动解析';};
  window.gaugeModeNote=function(gi){const b=(gi&&gi.binding)||{};return '千分表会话 · '+(b.label||'')+' · '+b.n_pairs+' 帧';};
  /* 按会话类型自动切换：千分表会话不显示平板追踪的三视图/位移曲线/夹角分析/棋盘格清单 */
  window.arrangeCards=function(d){
    const g=!!(d&&d.gauge&&d.gauge.available);
    const show=(id,on)=>{const e=gid(id);if(e)e.hidden=!on;};
    show('cardAnalysis',!g); show('cardTrack',!g); show('cardChart',!g); show('cardTable',true); show('cardBoards',false); show('cardHow',false);
    ['stepNote','syncNote','planHint'].forEach(id=>{const e=gid(id);if(e)e.hidden=true;});
    show('cardGauge',g);
    if(g)renderGauge(d.gauge);
    if(typeof syncPickGrid==='function')syncPickGrid();
    if(typeof renumberSections==='function')renumberSections();
  };
  function drawGaugeChart(g){
    const cv=gid('cvGauge');if(!cv||!g||!g.available)return;
    const wrap=cv.parentElement,W=Math.max(360,Math.round(wrap.clientWidth)),H=236,q=window.devicePixelRatio||1;
    cv.width=W*q;cv.height=H*q;cv.style.width=W+'px';cv.style.height=H+'px';
    const c=cv.getContext('2d');c.setTransform(q,0,0,q,0,0);
    c.fillStyle='#fcfcfd';c.fillRect(0,0,W,H);
    const fr=(g.frames||[]).filter(f=>f.ok&&f.cam_disp_up_mm!==null&&f.cam_disp_up_mm!==undefined&&f.dial_disp_mm!==null&&f.dial_disp_mm!==undefined);
    if(!fr.length){c.fillStyle='#667085';c.font='12px sans-serif';c.fillText('没有可画的数据',20,30);return;}
    const L=68,R=18,T=16,B=32,pw=W-L-R,ph=H-T-B;
    /* 量程跟着两条线的实际取值走（不再强制包含 0）；刻度取整步长，标签按千分表精度至少三位小数 */
    let mn=Infinity,mx=-Infinity;
    fr.forEach(f=>{mn=Math.min(mn,f.dial_disp_mm,f.cam_disp_up_mm);mx=Math.max(mx,f.dial_disp_mm,f.cam_disp_up_mm);});
    if(!(mx-mn>1e-9)){mn-=0.5;mx+=0.5;}                  /* 所有值相同：给一段固定高度，免得纵轴跨度为 0 */
    const pad=(mx-mn)*0.10;mn-=pad;mx+=pad;
    const span=mx-mn,raw=span/5,mag=Math.pow(10,Math.floor(Math.log10(raw))),norm=raw/mag;
    const stp=mag*(norm<=1?1:norm<=2?2:norm<=2.5?2.5:norm<=5?5:10);        /* 整步长 1/2/2.5/5/10 × 10^n */
    const nd=Math.max(3,Math.ceil(-Math.log10(stp)-1e-9));                 /* 千分表读数 0.001 mm：至少三位小数 */
    const X=i=>L+(fr.length===1?pw/2:i*pw/(fr.length-1)),Y=v=>T+ph-(v-mn)/span*ph;
    c.font='12px -apple-system,"Segoe UI","Microsoft YaHei",sans-serif';
    c.textAlign='right';c.textBaseline='middle';
    for(let k=0;k<12;k++){const t=Math.ceil(mn/stp-1e-9)*stp+k*stp;if(t>mx+1e-9)break;const y=Y(t);c.strokeStyle=Math.abs(t)<1e-9?'#d7dde5':'#eef1f4';c.lineWidth=1;c.beginPath();c.moveTo(L,y);c.lineTo(L+pw,y);c.stroke();c.fillStyle='#667085';c.fillText((Math.abs(t)<0.5*Math.pow(10,-nd)?0:t).toFixed(nd),L-7,y);}
    c.textAlign='center';c.textBaseline='top';
    fr.forEach((f,i)=>{c.fillStyle='#667085';c.fillText(String(f.no||i+1),X(i),T+ph+8);});
    const line=(key,color,lw,r)=>{c.strokeStyle=color;c.lineWidth=lw;c.lineJoin='round';c.beginPath();fr.forEach((f,i)=>{const x=X(i),y=Y(f[key]);i?c.lineTo(x,y):c.moveTo(x,y);});c.stroke();fr.forEach((f,i)=>{c.fillStyle=color;c.beginPath();c.arc(X(i),Y(f[key]),r,0,6.2832);c.fill();});};
    line('dial_disp_mm','#12a150',4,3.6);line('cam_disp_up_mm','#2563eb',2,2.6);
  }
  window.renderGauge=function(g){
    const card=gid('cardGauge');if(!card)return;
    if(!g||!g.available){card.hidden=true;if(typeof renumberSections==='function')renumberSections();return;}
    lastG=g;card.hidden=false;if(typeof renumberSections==='function')renumberSections();
    const s=g.summary||{};
    gid('gaugeMeta').textContent=(g.label||'')+' · 内角点 '+g.cols+'×'+g.rows+'（'+g.n_corners+' 个）· 方格 '+g.square_mm+' mm'+(g.cam_axis?' · 千分表方向：'+g.cam_axis.label:'');
    const hc=gid('thGaugeCam');if(hc)hc.innerHTML='相机实测：位移均值 mm<br>'+(g.cam_axis?g.cam_axis.label:'向上为正');
    gid('gaugeStats').innerHTML=
      stat('对比帧数',(s.n_compared||0)+' / '+(s.n_frames||0),'帧')+
      stat('最大 |差值|',fmtV(s.max_abs_diff_mm,4),'mm')+
      stat('平均 |差值|',fmtV(s.mean_abs_diff_mm,4),'mm')+
      stat('平均相对误差',fmtV(s.mean_rel_pct,2),'%');
    const tb=gid('tblGaugeBody');tb.innerHTML='';
    (g.frames||[]).forEach(function(r){
      const tr=document.createElement('tr');let cls='';
      if(r.ok&&r.rel_pct!==null&&r.rel_pct!==undefined&&r.rel_pct>10)cls='bigdiff';
      const base=f=>(f||'').split('/').pop().replace(/\.png$/i,'');
      const photo=r.file_r?base(r.file)+' / '+base(r.file_r):base(r.file);
      const cells=[r.no,photo,fmtV(r.dial_mm,3),r.ok?fmtV(r.dial_disp_mm,3):'—',r.ok?fmtV(r.cam_disp_up_mm,4):'—',r.ok?fmtV(r.diff_mm,4):'—',r.ok?fmtV(r.rel_pct,2):'—',r.ok?(r.pair===g.reference.pair?'参考帧':''):String(r.why||'没用上')];
      tr.innerHTML=cells.map(function(v,i){return '<td'+((i===5||i===6)&&cls?' class="'+cls+'"':'')+'>'+String(v===null||v===undefined?'—':v)+'</td>';}).join('');
      tb.appendChild(tr);
    });
    const cm=g.calib_meta||{},q=g.quality||{};
    let cl;
    if(g.mode==='mono'||cm.mode==='mono'){
      cl='标定：'+(cm.side==='R'?'右相机':'左相机')+' '+(cm.source||'—')+'（单相机）· 重投影中位数 '+fmtV(q.rms_median_px,3)+' px';
    }else if(cm.kind==='product'){
      cl='标定：合成双目结果（左 '+(cm.left_session||'—')+' / 右 '+(cm.right_session||'—')+' / 配对 '+(cm.pair_session||'—')+'）· 重投影中位数 '+fmtV(q.rms_median_px,3)+' px';
    }else{
      cl='标定：'+(cm.kind==='borrowed'?'借用 ':'')+'双目（左 '+(cm.left_session||cm.resolved_from||'—')+' / 右 '+(cm.right_session||'—')+' / 配对 '+(cm.pair_session||cm.resolved_from||'—')+'）· 重投影中位数 '+fmtV(q.rms_median_px,3)+' px';
    }
    gid('gaugeCalib').textContent=cl;
    drawGaugeChart(g);
  };
  window.addEventListener('resize',function(){if(typeof S!=='undefined'&&S.data&&S.data.gauge&&S.data.gauge.available)drawGaugeChart(S.data.gauge);});
})();
