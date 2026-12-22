'use strict';

/* 总览页（#overview）：三部分进度卡 + 数据接口链。数据来自 /api/bootstrap 的 course / flows / labs。 */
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

  $('#ov-parts').innerHTML = (c.parts && c.parts.length ? c.parts : PARTS.map(id => ({ id, name: PART_LABEL[id] })))
    .map(p => {
      const pr = partProgress(p.id);
      return `<div class="card"><div class="card-b">
        <div class="row">
          <span class="badge lg">${esc(p.id)}</span>
          <b style="font-size:var(--fs-15)">${esc(p.name)}</b>
          <span class="spacer"></span>
          <span class="mono tiny muted">${pr.done}/${pr.total} 步</span>
        </div>
        <div class="mt4"><div class="bar"><i style="width:${pr.pct}%"></i></div>
          <div class="row mt2">
            <span class="tiny muted">${pr.labs ? `${pr.labs} 条实验（完成 ${pr.labsDone}）` : '实验待添加'}</span>
            <span class="spacer"></span><span class="tiny mono">${pr.pct}%</span>
          </div></div>
      </div></div>`;
    }).join('');

  $('#ov-interfaces').innerHTML =
    `<thead><tr><th>接口</th><th>生产者</th><th>消费者</th><th>格式</th></tr></thead><tbody>` +
    (c.interfaces || []).map(i =>
      `<tr><td>${esc(i.name)}</td>
        <td><span class="badge">${esc(i.from)}</span></td>
        <td class="dim">${esc(i.to)}</td>
        <td class="mono small">${esc(i.fmt)}</td></tr>`).join('') + '</tbody>';
}
