/* 轨迹追踪页 · 手动输入真值（千分表读数）：会话没绑定真值时，按照片顺序逐帧填读数对照。
   依赖 traj_page.js 的全局 S / $ / jget / jpost / req（运行时调用）；脚本在 traj_page.js 之前加载。 */
(function(){
  const gid=id=>document.getElementById(id);
  function parseManualText(text){
    const s=String(text||"").trim();if(!s)return [];
    const out=[];const parts=s.split(/[\s,，;；、]+/);
    for(const p of parts){
      if(!p)continue;
      if(!/^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/.test(p))return null;
      const v=Number(p);if(!isFinite(v))return null;out.push(v);
    }
    return out;
  }
  function manualVisible(){return !!(typeof S!=="undefined"&&S.manualCardOn);}
  function manualNeed(){
    const m=(typeof S!=="undefined"&&S.manual&&S.manual.frames)||null;if(!m)return null;
    const mode=(gid("selMode")||{}).value||"stereo";
    if(mode==="mono"){const side=(gid("selSide")||{}).value||"L";return m[side];}
    return m.stereo;
  }
  function manualStatus(msg,bad){
    const st=gid("manualStatus");if(!st)return;
    st.className=bad?"hint err":"hint";st.textContent=msg||"";
  }
  function manualRefreshStatus(){
    if(!manualVisible())return;
    const ta=gid("inManualTruth"),st=gid("manualStatus");if(!ta||!st)return;
    const need=manualNeed(),fr=(typeof S!=="undefined"&&S.manual&&S.manual.frames)||null;
    const needEl=gid("manualNeed");
    if(needEl)needEl.textContent=fr?("本会话：双目 "+fr.stereo+" 对 · 左 "+fr.L+" 张 · 右 "+fr.R+" 张"):"";
    const raw=ta.value.trim();
    const have=!!(typeof S!=="undefined"&&S.manual&&S.manual.available&&S.manual.values&&S.manual.values.length);
    if(!raw){st.className="hint";st.textContent=have?("已保存 "+S.manual.values.length+" 帧手动真值；点「开始追踪」按这组真值对照"):"";return;}
    const vals=parseManualText(raw);
    if(vals===null){st.className="hint err";st.textContent="读数里有不是数字的内容（只填数字，一行一个，或用逗号/空格隔开）";return;}
    const saved=have&&vals.length===S.manual.values.length&&vals.every((v,i)=>Math.abs(v-S.manual.values[i])<1e-9);
    if(saved){st.className="hint";st.textContent="已保存手动真值 "+vals.length+" 帧（"+String(S.manual.saved_at||"").slice(0,16)+"）；点「开始追踪」按这组真值对照";return;}
    const bad=need!==null&&need!==undefined&&vals.length!==need;
    st.className=bad?"hint err":"hint";
    st.textContent="已填 "+vals.length+" 条"+((need!==null&&need!==undefined)?("，按当前追踪方式需要 "+need+" 条"):"")+"（还没保存）";
  }
  function manualRelabel(){
    const sel=gid("selSession");if(!sel||sel.selectedIndex<0)return;
    const o=sel.options[sel.selectedIndex];if(!o)return;
    if(o.dataset.base===undefined)o.dataset.base=o.textContent.replace(/，手动真值/,"").replace(/）$/,"");
    o.textContent=o.dataset.base+((typeof S!=="undefined"&&S.manual&&S.manual.available)?"，手动真值":"")+"）";
  }
  async function manualFetch(name){
    try{const r=await jget("/api/traj/gauge/manual?session="+encodeURIComponent(name));return (r&&r.ok)?r:null;}catch(e){return null;}
  }
  /* 会话切换时调用：没有绑定千分表真值、也没有已知真值/理论轨迹的会话 → 显示手动真值卡；存过手动真值就自动带出来 */
  function manualApply(mr,opt,gi){
    const card=gid("cardManual");
    const hasPlan=!!(opt&&opt.plan&&opt.plan.available),hasTruth=!!(opt&&opt.truth);
    const saved=!!(mr&&mr.available);
    S.manualCardOn=!gi&&(saved||(!hasTruth&&!hasPlan));
    S.manual=saved?{available:true,values:(mr.values||[]).map(Number),board:mr.board||null,
                    saved_at:mr.saved_at||"",frames:mr.frames||null}
                  :{available:false,values:[],board:null,saved_at:"",frames:(mr&&mr.frames)||null};
    if(card)card.hidden=!S.manualCardOn;
    if(S.manualCardOn){
      if(saved&&S.manual.board){const b=S.manual.board;
        if(b.cols)gid("inCols").value=b.cols;if(b.rows)gid("inRows").value=b.rows;if(b.square_mm)gid("inSq").value=b.square_mm;}
      const ta=gid("inManualTruth");if(ta)ta.value=saved?S.manual.values.join("\n"):"";
      const needEl=gid("manualNeed"),fr=S.manual.frames;
      if(needEl)needEl.textContent=fr?("本会话：双目 "+fr.stereo+" 对 · 左 "+fr.L+" 张 · 右 "+fr.R+" 张"):"";
      manualStatus(saved?("已保存手动真值 "+S.manual.values.length+" 帧（"+String(S.manual.saved_at||"").slice(0,16)+"）；点「开始追踪」按这组真值对照"):"",false);
      manualRefreshStatus();
    }
    manualRelabel();
    if(typeof renumberSections==="function")renumberSections();
  }
  async function manualSave(){
    if(!manualVisible())return true;
    const ta=gid("inManualTruth"),text=ta?ta.value:"";
    const vals=parseManualText(text);
    if(vals===null){manualStatus("读数里有不是数字的内容（只填数字，一行一个，或用逗号/空格隔开）",true);return false;}
    if(!vals.length){manualStatus("还没填读数：按帧填千分表读数（mm），一行一个",true);return false;}
    const mode=gid("selMode").value==="mono"?"mono":"stereo";
    const body={session:gid("selSession").value,text,mode,side:gid("selSide").value,
      board:{cols:parseInt(gid("inCols").value,10),rows:parseInt(gid("inRows").value,10),square_mm:parseFloat(gid("inSq").value)}};
    const r=await req("/api/traj/gauge/manual",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    if(!r||!r.ok){manualStatus((r&&r.error)||"真值没存上",true);return false;}
    S.manual=Object.assign({available:true},{values:(r.values||vals).map(Number),board:r.board||body.board,
      saved_at:r.saved_at||"",frames:r.frames||(S.manual&&S.manual.frames)});
    manualStatus("已保存手动真值 "+S.manual.values.length+" 帧（"+String(S.manual.saved_at||"").slice(0,16)+"）；点「开始追踪」按这组真值对照",false);
    manualRelabel();
    return true;
  }
  async function manualClear(silent){
    const sel=gid("selSession"),sid=sel?sel.value:"";if(!sid)return false;
    const r=await req("/api/traj/gauge/manual?session="+encodeURIComponent(sid),{method:"DELETE"});
    if(!r||!r.ok){manualStatus((r&&r.error)||"清除失败",true);return false;}
    const fr=S.manual&&S.manual.frames;
    S.manual={available:false,values:[],board:null,saved_at:"",frames:fr||null};
    const ta=gid("inManualTruth");if(ta)ta.value="";
    if(silent)manualRefreshStatus();else manualStatus("已清除手动真值；点「开始追踪」按普通轨迹算",false);
    manualRelabel();
    return true;
  }
  /* 开始追踪前调用：文本框改了就先存盘；清空了就删掉已存的手动真值（返回 false = 别开跑） */
  async function manualSync(){
    if(!manualVisible())return true;
    const ta=gid("inManualTruth");if(!ta)return true;
    const raw=ta.value.trim();
    const have=!!(S.manual&&S.manual.available&&S.manual.values&&S.manual.values.length);
    if(!raw){ if(have)return await manualClear(true); return true; }
    const vals=parseManualText(raw);
    if(vals===null){manualStatus("读数里有不是数字的内容（只填数字，一行一个，或用逗号/空格隔开）",true);return false;}
    const bd={cols:parseInt(gid("inCols").value,10),rows:parseInt(gid("inRows").value,10),square_mm:parseFloat(gid("inSq").value)};
    const sb=S.manual&&S.manual.board;
    const bdSame=!!(sb&&sb.cols===bd.cols&&sb.rows===bd.rows&&Number(sb.square_mm)===Number(bd.square_mm));
    if(have&&bdSame&&vals.length===S.manual.values.length&&vals.every((v,i)=>Math.abs(v-S.manual.values[i])<1e-9))return true;
    return await manualSave();
  }
  window.parseManualText=parseManualText;
  window.manualVisible=manualVisible;
  window.manualFetch=manualFetch;
  window.manualApply=manualApply;
  window.manualSave=manualSave;
  window.manualClear=manualClear;
  window.manualSync=manualSync;
  window.manualRefreshStatus=manualRefreshStatus;
  window.manualNeed=manualNeed;
  (function(){
    const ta=gid("inManualTruth");if(ta)ta.addEventListener("input",manualRefreshStatus);
    const bs=gid("btnManualSave");if(bs)bs.addEventListener("click",function(){manualSave();});
    const bc=gid("btnManualClear");if(bc)bc.addEventListener("click",function(){manualClear(false);});
    ["selMode","selSide"].forEach(function(id){const e=gid(id);if(e)e.addEventListener("change",manualRefreshStatus);});
  })();
})();
