/* 数据处理页 · 左右分别标过 → 合成双目（流程页拆出：单文件 20 KB 上限）。函数在页面脚本之前加载，运行时才取值。 */
'use strict';
/* ---------------- 会话用哪套内外参（分配到的双目会话 / 拍照时选的） ---------------- */
function calShortName(n){ return String(n||'').replace(/^20\d{6}T/,'') || String(n||''); }
function sessCalTag(s){
  if(s.calibrated) return '<span class="tag ok">已标定</span> ' + esc(s.mode || '');
  if(s.stereo_assigned) return '<span class="tag ok">用 ' + esc(calShortName(s.stereo_assigned)) + ' 的标定</span>';
  return '<span class="tag">未标定</span>';
}
function sessCalLine(s){
  if(s.calibrated || !s.stereo_assigned) return '';
  const info = s.stereo_source_info || {};
  return '　内参 左 ' + esc(s.effective_intr_l || '—') + ' / 右 ' + esc(s.effective_intr_r || '—')
    + '；外参来自 ' + esc(s.stereo_assigned)
    + (typeof info.baseline_mm === 'number' ? '（基线 ' + Number(info.baseline_mm).toFixed(2) + ' mm、转角 ' + Number(info.rel_rotation_deg || 0).toFixed(2) + '°）' : '');
}
function sessCalRowTag(s){
  if(s.calibrated) return '<span class="st ok">已标定</span>';
  if(s.stereo_assigned) return '<span class="st ok" title="内外参用 ' + esc(s.stereo_assigned) + '">用 ' + esc(calShortName(s.stereo_assigned)) + '</span>';
  return '<span class="st no">未标定</span>';
}
function sessBorrowPhase(s){
  if(!s || s.calibrated || !s.stereo_assigned) return '';
  const info = s.stereo_source_info || {};
  return '这个会话不在这里单独标定：用 ' + s.stereo_assigned + ' 的内外参'
    + (typeof info.baseline_mm === 'number' ? '（基线 ' + Number(info.baseline_mm).toFixed(2) + ' mm、转角 ' + Number(info.rel_rotation_deg || 0).toFixed(2) + '°）' : '');
}

/* ---------------- 左右分别标过 → 合成双目 ---------------- */
function fillMergeSelects(){
  const ss = state.sessions || [];
  const lefts = ss.filter(function(s){ return s.rms && s.rms.L != null; });
  const rights = ss.filter(function(s){ return s.rms && s.rms.R != null; });
  const pairs = ss.filter(function(s){ return (s.left || 0) > 0 && (s.right || 0) > 0; });
  const opt = function(s){ return '<option value="' + esc(s.name) + '">' + esc(s.name) + '</option>'; };
  $('mgLeft').innerHTML = lefts.map(opt).join('') || '<option value="">（没有标过左目的会话）</option>';
  $('mgRight').innerHTML = rights.map(opt).join('') || '<option value="">（没有标过右目的会话）</option>';
  $('mgPair').innerHTML = pairs.map(opt).join('') || '<option value="">（没有两侧照片都齐的会话）</option>';
  if(rights.length && pairs.some(function(s){ return s.name === rights[0].name; })) $('mgPair').value = rights[0].name;
  const curS = ss.filter(function(s){ return s.name === ($('sess') && $('sess').value); })[0] || state.cur;
  if(curS && (curS.left || 0) > 0 && (curS.right || 0) > 0 && pairs.some(function(s){ return s.name === curS.name; })) $('mgPair').value = curS.name;
  const ch = (curS && curS.calib_choice) || {};
  const setv = function(id, v){ const e = $(id); if(v && e && Array.prototype.some.call(e.options, function(o){ return o.value === v; })) e.value = v; };
  setv('mgLeft', ch.left_intr || '20261216Tzuo'); setv('mgRight', ch.right_intr || '20261216Tyou');
  syncMergeBinding();
}

/* 选了配对照片会话 → 左目/右目内参来源：优先这个会话拍照时选的，没有就固定 Tzuo/Tyou；绑定会话再按绑定配方兜底 */
async function syncMergeBinding(){
  const pair = $('mgPair').value; if(!pair) return;
  const sp = (state.sessions || []).filter(function(s){ return s.name === pair; })[0] || {};
  const ch = sp.calib_choice || {};
  const set = function(id, v){ const e = $(id); if(v && e && Array.prototype.some.call(e.options, function(o){ return o.value === v; })) e.value = v; };
  set('mgLeft', ch.left_intr || '20261216Tzuo'); set('mgRight', ch.right_intr || '20261216Tyou');
  if(ch.left_intr || ch.right_intr) return;
  try{
    const d = await api('/api/traj/gauge/calib?session=' + encodeURIComponent(pair));
    if(d && d.available && d.recipe){ set('mgLeft', d.recipe.left_session); set('mgRight', d.recipe.right_session); }
  }catch(e){}
}

async function runMerge(){
  const body = {left_session: $('mgLeft').value, right_session: $('mgRight').value,
                pair_session: $('mgPair').value};
  if(!body.left_session || !body.right_session || !body.pair_session){
    $('mgMsg').innerHTML = '<span class="err">三个框都要选</span>'; return;
  }
  $('btnMerge').disabled = true;
  $('mgMsg').textContent = '算双眼中…（要现场给配对会话另一侧检测角点）';
  $('mgLog').style.display = 'block'; $('mgLog').textContent = '';
  state.busy = '合成双目标定中…';
  startProgress(0);
  renderStage();
  try{
    const d = await api('/api/process/stereo-from-mono', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    state.busy = '';
    $('mgLog').textContent = d.log || d.error || '';
    if(!d.ok){
      finishProgress(false);
      state.failNote = d.error || '合成双目没通过';
      $('mgMsg').innerHTML = '<span class="err">' + esc(d.error || '失败') + '</span>';
      renderStage(); return;
    }
    finishProgress(true, (d.result.frames || []).length);
    state.mode = 'merged'; state.mergedFrom = {L: body.left_session, R: body.right_session};
    state.pairSession = d.pair_session || '';
    state.productId = 'product:' + String(d.out || '').split(/[\\/]/).pop();
    state.cal = d.result; state.stats = null;
    state.pairs = (d.pair_view && d.pair_view.pairs) || [];
    state.pairStats = (d.pair_view && d.pair_view.stats) || null;
    state.grade = (d.result && d.result.grade) || null;
    state.frames = (d.result.frames || []).slice();
    state.resultPath = d.result_path; state.excluded = new Set(); state.sel = null;
    $('cmpCard').hidden = true;
    // 合并结果自己算一份误差统计（后端只给 frames 与 stereo）
    state.stats = statsOfFrames(state.frames);
    renderGate();
    fillBoard(d.result.board);
    state.boardOpen = false;
    renderStats(d.result); renderFrames(); renderCharts(); syncBoardPanel(); renderStage();
    /* 合成双目 = 这次配对会话的双目标定完成：把结果记成会话自己的标定（会话还没标定时），
       处理页的「已标定」、刷新后重看、轨迹按钮和轨迹页才认它。失败了不影响这次合成结果本身。 */
    let prom = null;
    try{
      prom = await api('/api/process/promote-synth', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({session: d.pair_session || body.pair_session, out: d.out || ''})});
    }catch(e){ prom = {ok: false, error: String(e.message || e)}; }
    const pnote = (prom && prom.ok)
      ? (prom.wrote ? '；已记为这个会话自己的标定（会话列表显示已标定，可直接点「轨迹」）'
                    : '；' + (prom.reason || '会话已有自己的标定，没有覆盖'))
      : '；但没记成会话标定：' + esc((prom && prom.error) || '原因不明');
    $('mgMsg').innerHTML = '<span style="color:var(--ok)">完成：基线 ' + d.baseline_mm.toFixed(2)
      + ' mm，双目 RMS ' + d.rms_px.toFixed(3) + ' px，配对 ' + d.pairs + ' 对；结果存到 ' + esc(d.out) + esc(pnote) + '</span>';
    loadDiagnostics();
  }catch(e){
    state.busy = '';
    finishProgress(false);
    const old = String(e.message || '').indexOf('JSON') >= 0;
    $('mgMsg').innerHTML = '<span class="err">'
      + (old ? '采集台还是旧版本（没重启），重启后这一步才可用' : '请求失败：' + esc(e.message))
      + '</span>';
    renderStage();
  }finally{ $('btnMerge').disabled = false; }
}

// 合并结果没有后端的 stats，就地算一份同样口径的（均/中位/最大/P90/σ/超阈值数）
function statsOfFrames(fr){
  const vals = fr.map(function(f){ return f.reproj_err_px; }).filter(function(v){ return typeof v === 'number'; });
  if(!vals.length) return null;
  const sorted = vals.slice().sort(function(a, b){ return a - b; });
  const sum = vals.reduce(function(a, b){ return a + b; }, 0);
  const mean = sum / vals.length;
  const sd = vals.length > 1
    ? Math.sqrt(vals.reduce(function(a, b){ return a + (b - mean) * (b - mean); }, 0) / (vals.length - 1)) : 0;
  const per = {};
  ['L', 'R'].forEach(function(s){
    const v = fr.filter(function(f){ return f.side === s; })
                .map(function(f){ return f.reproj_err_px; })
                .filter(function(x){ return typeof x === 'number'; })
                .sort(function(a, b){ return a - b; });
    if(!v.length) return;
    per[s] = {n: v.length, mean: v.reduce(function(a, b){ return a + b; }, 0) / v.length,
              median: v[Math.floor(v.length / 2)], max: v[v.length - 1],
              p90: v[Math.min(v.length - 1, Math.floor(v.length * 0.9))], std: 0};
  });
  return {n: vals.length, mean: mean, median: sorted[Math.floor(sorted.length / 2)],
          max: sorted[sorted.length - 1], p90: sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.9))],
          std: sd, over_px: OP(),
          over_count: OP() === null ? 0 : vals.filter(function(v){ return v > OP(); }).length,
          per_side: per};
}
