'use strict';

/* 总览页（#overview）：课程总进度 + 三部分进度卡 + 数据接口链。数据来自 /api/bootstrap 的 course / flows / labs。 */
function partProgress(pid) {
  const steps = (STATE.flows[pid] || []);
  const done = steps.filter(s => s.state === 'done').length;
  const labs = STATE.labs.filter(l => (l.part || 'A') === pid);
  const labsDone = labs.filter(l => l.status === 'done').length;
  const pct = steps.length ? Math.round(done / steps.length * 100) : 0;
  return { steps, done, total: steps.length, pct, labs: labs.length, labsDone };
}

function renderOverview() {
  const c = STATE.course || { title: '', final: '', parts: [], interfaces: [] };
  const parts = c.parts && c.parts.length ? c.parts : PARTS.map(id => ({ id, name: PART_LABEL[id] }));
  const stats = parts.map(p => ({ p, pr: partProgress(p.id) }));
  const totalSteps = stats.reduce((a, x) => a + x.pr.total, 0);
  const doneSteps = stats.reduce((a, x) => a + x.pr.done, 0);
  const pct = totalSteps ? Math.round(doneSteps / totalSteps * 100) : 0;
  const labsDone = STATE.labs.filter(l => l.status === 'done').length;
  const nIface = (c.interfaces || []).length;

  const sum = $('#ov-summary');
  if (sum) {
    sum.innerHTML = `<div class="card ov-summary"><div class="card-b">
      <div class="ov-sum-main">
        <div class="ov-sum-kicker">课程总进度</div>
        <div class="ov-sum-line"><b class="ov-sum-pct">${pct}<small>%</small></b>
          <span>已完成 <b>${doneSteps}</b> / ${totalSteps} 步</span></div>
        <div class="bar"><i style="width:${pct}%"></i></div>
      </div>
      <div class="ov-sum-side">
        <div class="ov-kpi"><span class="k">实验记录</span><span class="v">${STATE.labs.length}<small>条</small></span><span class="s">已完成 ${labsDone} 条</span></div>
        <div class="ov-kpi"><span class="k">数据接口</span><span class="v">${nIface}<small>条</small></span><span class="s">A / B / C 交接</span></div>
        <div class="ov-kpi"><span class="k">部分</span><span class="v">${parts.length}<small>个</small></span><span class="s">${parts.map(x => esc(x.id)).join(' / ')}</span></div>
      </div>
    </div></div>`;
  }
  const meta = $('#ov-parts-meta');
  if (meta) meta.textContent = `${parts.length} 个部分 · ${totalSteps} 步中已完成 ${doneSteps} 步`;

  $('#ov-parts').innerHTML = stats.map(({ p, pr }) => `<div class="card ov-part"><div class="card-b">
      <div class="ov-part-head">
        <span class="ov-part-id">${esc(p.id)}</span>
        <div class="ov-part-ttl"><b>${esc(p.name)}</b>
          <span>${pr.labs ? `${pr.labs} 条实验 · 完成 ${pr.labsDone}` : '实验待添加'}</span></div>
        <span class="ov-part-pct">${pr.pct}<small>%</small></span>
      </div>
      <div class="bar"><i style="width:${pr.pct}%"></i></div>
      <div class="ov-part-foot"><span>流程步骤</span><span class="mono">${pr.done} / ${pr.total} 步</span></div>
    </div></div>`).join('');

  $('#ov-interfaces').innerHTML =
    `<thead><tr><th>接口</th><th>生产者</th><th>消费者</th><th>格式</th></tr></thead><tbody>` +
    (c.interfaces || []).map(i =>
      `<tr><td><b>${esc(i.name)}</b></td>
        <td><span class="badge ov-badge">${esc(i.from)}</span></td>
        <td class="dim">${esc(i.to)}</td>
        <td class="mono small">${esc(i.fmt)}</td></tr>`).join('') + '</tbody>';
}
