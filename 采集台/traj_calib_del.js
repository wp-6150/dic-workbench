/* 删除选中的这份双目标定（基线数据）：先问接口拿详情与牵连，再弹框确认；删完重新读会话与标定列表 */
var DEL_ID="";
function closeDel(){ $("delMask").hidden=true; DEL_ID=""; }
async function openDelStereo(){
  const id=$("selStereo").value;
  if(!id){ say("先在上面「双目标定来源」里选一份要删除的标定",true); return; }
  let p=null;
  try{ p=await jget("/api/traj/calib/delete/preview?id="+encodeURIComponent(id)); }catch(e){ p={ok:false,error:"请求没发出去："+e}; }
  if(!p||!p.ok){ say((p&&p.error)||"读不出这份标定的信息",true); return; }
  DEL_ID=id;
  const i=p.info||{};
  let h='<div class="kv"><b>'+esc(i.name)+'</b></div>';
  h+='<div class="kv">基线 <b>'+fmt(i.baseline_mm,2)+' mm</b> · 双目 RMS '+fmt(i.rms_px,3)+' px'+(i.created_at?' · 建于 '+esc(i.created_at):'')+'</div>';
  h+='<div class="kv">'+(i.kind==="product"
      ? '删的是 产物 里这份合成双目结果（整个文件夹）。'
      : '删的是这个会话自己的标定结果（照片一张不动，会话会变回「未标定」）。')+'</div>';
  const refs=p.refs||[];
  if(refs.length){
    h+='<div class="warn">';
    refs.forEach(function(r){ h+='<div>· '+esc(r.what)+'：'+esc(r.detail)+'</div>'; });
    h+='</div>';
  }
  h+='<div class="kv muted">删除后先放进 数据/标定回收站/（并写一份删除记录），想还原把文件夹挪回原处即可。</div>';
  $("delBody").innerHTML=h;
  $("delMask").hidden=false;
  $("delOk").focus();
}
async function doDelStereo(){
  if(!DEL_ID) return;
  const btn=$("delOk"); btn.disabled=true;
  try{
    const r=await jpost("/api/traj/calib/delete",{id:DEL_ID});
    if(!r||!r.ok){
      $("delBody").insertAdjacentHTML("beforeend",'<div class="warn">'+esc((r&&r.error)||"删除失败")+'</div>');
      return;
    }
    const nm=(r.deleted||{}).name||DEL_ID;
    $("delMask").hidden=true; DEL_ID="";
    await init();
    say("已删除「"+nm+"」的这份双目标定，备份在 数据/标定回收站/。",false);
  }catch(e){
    $("delBody").insertAdjacentHTML("beforeend",'<div class="warn">删除失败：'+esc(e)+'</div>');
  }finally{ btn.disabled=false; }
}

[["btnDelStereo","click",openDelStereo],["delCancel","click",closeDel],["delOk","click",doDelStereo],
 ["delMask","click",e=>{if(e.target===$("delMask"))closeDel();}]].forEach(a=>$(a[0]).addEventListener(a[1],a[2]));
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!$("delMask").hidden)closeDel();});
