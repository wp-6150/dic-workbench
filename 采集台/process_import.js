/* 数据处理页 · 导入任意文件夹（流程页拆出：单文件 20 KB 上限）。函数在页面脚本之前加载，运行时才取值。 */
'use strict';
/* ---------------- 导入任意文件夹 ---------------- */
function toggleImport(force){
  state.importOpen = (force == null) ? !state.importOpen : !!force;
  $('impCard').hidden = !state.importOpen;
  $('btnImport').textContent = state.importOpen ? '收起导入' : '导入文件夹';
  $('btnImport').classList.toggle('on', state.importOpen);
}

async function browse(path){
  const d = await api('/api/process/browse?path=' + encodeURIComponent(path || ''));
  if(!d.ok){ $('impList').innerHTML = '<span class="err">' + esc(d.error) + '</span>'; return; }
  $('impPath').value = d.path || '';
  const row = function(p, label){
    return '<div class="frame" data-p="' + esc(p) + '"><span class="nm">' + label + '</span></div>';
  };
  let h = '';
  if(d.parent !== null) h += row(d.parent, '↑ 上级（' + esc(d.parent || '盘符') + '）');
  if(d.path){
    const sample = (d.sample && d.sample.length)
      ? '　例：' + d.sample.slice(0, 3).map(esc).join('、') + (d.sample.length > 3 ? ' …' : '') : '';
    h += '<div style="padding:2px 6px;color:var(--fg)">本目录 <b>' + (d.image_count || 0) + '</b> 张图片' + sample + '</div>';
  } else {
    h += '<div style="padding:2px 6px;color:var(--dim)">选一个盘：</div>';
  }
  (d.dirs || []).forEach(function(x){
    h += row(x.path, '📁 ' + esc(x.name) + (x.images ? ' <span class="hint">(' + x.images + ' 张)</span>' : ''));
  });
  $('impList').innerHTML = h;
  Array.prototype.forEach.call($('impList').querySelectorAll('.frame'), function(el){
    el.onclick = function(){ browse(el.dataset.p); };
  });
}

async function runImport(){
  const dir = $('impPath').value.trim();
  if(!dir){ $('impMsg').innerHTML = '<span class="err">先选一个文件夹</span>'; return; }
  $('impRun').disabled = true;
  $('impMsg').textContent = '标定中…';
  $('impLog').style.display = 'block'; $('impLog').textContent = '';
  state.busy = '标定中…（导入 ' + dir + '）';
  startProgress(0);                       // 事前不知道几张，只报已用时间
  renderStage();
  try{
    const d = await api('/api/process/import', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({dir: dir, cols: +$('impCols').value, rows: +$('impRows').value,
                            square: +$('impSquare').value})});
    $('impLog').textContent = d.log || d.error || '';
    state.busy = '';
    finishProgress(!!(d.ok && d.result), d.result ? (d.result.frames || []).length : 0);
    if(d.ok && d.result){
      state.mode = 'import'; state.importDir = d.dir; state.cal = d.result;
      state.stats = d.stats || null;
      state.pairs = d.pairs || []; state.pairStats = d.pair_stats || null;
      state.grade = (d.result && d.result.grade) || null;
      state.frames = (d.result.frames || []).slice();
      state.excluded = new Set(); state.sel = null;
      state.resultPath = d.result_path || (d.out + '/calibration.json');
      $('cmpCard').hidden = true;
      renderGate();
      $('impMsg').innerHTML = '<span style="color:var(--ok)">完成：' + state.frames.length + ' 张，结果存到 ' + esc(d.out) + '</span>';
      fillBoard(d.result.board);
      state.boardOpen = false;
      renderStats(d.result); renderFrames(); renderCharts(); syncBoardPanel(); renderStage();
      loadDiagnostics();
    } else {
      state.failNote = d.error || '导入标定没通过';
      $('impMsg').innerHTML = '<span class="err">' + esc(d.error || '失败') + '</span>';
      renderStage();
    }
  }catch(e){
    state.busy = '';
    finishProgress(false);
    $('impMsg').innerHTML = '<span class="err">请求失败：' + esc(e.message) + '</span>';
    renderStage();
  }finally{ $('impRun').disabled = false; }
}
