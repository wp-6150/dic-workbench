'use strict';

/* ============================================================ 实验 */
/* 一张实验卡。抽出成具名函数是因为「我的实验」页要复用它 ——
   那一页是跨部分的聚合视图，卡片本身不该和「A 部分」的筛选逻辑绑在一起。 */
function labCard(l) {
  const steps = l.steps || [], data = l.data || [], results = l.results || [];
  const pass = results.filter(r => r.verdict === 'pass').length;
  return `<div class="card" style="margin-bottom:16px">
    <div class="card-h">
      <span class="badge ${STATUS_BADGE[l.status]}">${STATUS_LABEL[l.status]}</span>
      ${l.origin === 'teacher' ? `<span class="badge warn">老师发布</span>` : ''}
      ${STATE.mineView ? `<span class="badge">${esc(l.part || 'A')}</span>` : ''}
      <h2>${esc(l.name)}</h2>
      <span class="mono tiny muted">${esc(l.id)}</span>
      ${l.owner ? `<span class="badge">${esc(l.owner)}</span>` : ''}
      <span class="spacer"></span>
      <span class="tiny muted">${steps.length} 步 · ${data.length} 数据 · ${results.length} 结果</span>
      <button class="btn sm" data-edit="${esc(l.id)}">编辑</button>
    </div>
    <div class="card-b">
      ${l.goal ? `<p class="dim small"><b class="mono tiny muted">目的</b>　${esc(l.goal)}</p>` : ''}
      ${l.method ? `<p class="dim small mt2"><b class="mono tiny muted">方法</b>　${esc(l.method)}</p>` : ''}
      ${(l.tags || []).length
        ? `<div class="row tight mt3">${l.tags.map(t => `<span class="badge">${esc(t)}</span>`).join('')}</div>` : ''}

      ${steps.length ? `<div class="sec-t"><h2 style="font-size:var(--fs-13)">流程</h2></div>
        <div class="rep">${steps.map((s, i) => `<div class="rep-row" style="grid-template-columns:26px 200px 1fr">
          <span class="n">${s.no || i + 1}</span>
          <b class="small">${esc(s.title || '')}</b>
          <span class="dim small">${esc(s.detail || '')}</span></div>`).join('')}</div>` : ''}

      ${data.length ? `<div class="sec-t"><h2 style="font-size:var(--fs-13)">实验数据</h2></div>
        <div class="tbl-wrap"><table class="tbl"><thead><tr>
          <th>名称</th><th class="num">值</th><th>单位</th><th>备注</th></tr></thead><tbody>
          ${data.map(d => `<tr><td>${esc(d.name || '')}</td>
            <td class="num">${esc(d.value || '')}</td><td class="small">${esc(d.unit || '')}</td>
            <td class="dim small">${esc(d.note || '')}</td></tr>`).join('')}
        </tbody></table></div>` : ''}

      ${results.length ? `<div class="sec-t"><h2 style="font-size:var(--fs-13)">结果</h2>
          <span class="hint">${pass}/${results.length} 判定通过</span></div>
        <div class="tbl-wrap"><table class="tbl"><thead><tr>
          <th>指标</th><th class="num">值</th><th>判定</th><th>备注</th></tr></thead><tbody>
          ${results.map(r => {
            const cls = r.verdict === 'pass' ? 'ok' : r.verdict === 'fail' ? 'danger' : 'muted';
            const t = r.verdict === 'pass' ? '通过' : r.verdict === 'fail' ? '未通过' : '未判定';
            return `<tr><td>${esc(r.key || '')}</td>
              <td class="num">${esc(r.value || '')}</td>
              <td><span class="badge ${cls}">${t}</span></td>
              <td class="dim small">${esc(r.note || '')}</td></tr>`;
          }).join('')}
        </tbody></table></div>` : ''}

      ${(!steps.length && !data.length && !results.length)
        ? `<div class="dim small">还没填流程 / 数据 / 结果。点右上角「编辑」补上。</div>` : ''}
    </div>
  </div>`;
}

/* 「我的实验」总览 —— 跨 A/B/C 的聚合视图（用户 m00663：最好可以有个人板块
   我们自己上传实验，名称，流程，数据，结果）。单部分的实验页仍各自保留。 */
function renderLabs(part) {
  const host = $(`#v-${part.toLowerCase()}-labs .lab-host`);
  if (!host) return;
  const all = STATE.labs.filter(l => (l.part || 'A') === part);
  const q = (STATE.labQuery[part] || '').trim().toLowerCase();
  const f = STATE.labFilter[part] || 'all';

  const counts = {};
  all.forEach(l => { counts[l.status] = (counts[l.status] || 0) + 1; });
  const chips = [['all', `全部 ${all.length}`]]
    .concat(Object.keys(STATUS_LABEL).filter(k => counts[k])
      .map(k => [k, `${STATUS_LABEL[k]} ${counts[k]}`]));

  const list = all.filter(l => {
    if (f !== 'all' && l.status !== f) return false;
    if (!q) return true;
    const hay = [l.name, l.goal, l.method, (l.tags || []).join(' ')].join(' ').toLowerCase();
    return hay.indexOf(q) >= 0;
  });

  let body;
  if (!all.length) {
    body = `<div class="empty">
      <div class="big">${part} 部分的实验板块是空的</div>
      <div class="sm">${part === 'A'
        ? '内容由你自己添加，工作台只提供结构和归档。点右上角「+ 新建实验」开始。'
        : '内容后续开发 —— 现在也可以先建占位条目，点右上角「+ 新建实验」。'}</div>
      <div class="box">每个实验要填四样东西：<br>
        ① 项目名称　② 流程（分步）<br>
        ③ 实验数据（量 / 值 / 单位）　④ 结果（指标 / 判定）<br><br>
        填完可导出 labs.json 进 Git，换台电脑 import 就能接着用。</div>
    </div>`;
  } else if (!list.length) {
    body = `<div class="empty"><div class="big">没有匹配的实验</div>
      <div class="sm">换个筛选条件或清空搜索</div></div>`;
  } else {
    body = list.map(labCard).join('');
  }

  host.innerHTML = `
    ${part !== 'A' ? `<div class="callout mt2"><span class="ic"></span><div>
        ${esc(PART_LABEL[part])}的实验内容<b>后续开发</b> —— 结构现在就有，可以先建占位条目。
      </div></div>` : ''}
    <div class="row mt2">
      <div class="field" style="flex:1;min-width:220px">
        <input class="input" data-lab-q="1" placeholder="搜索实验名称 / 标签…" value="${esc(STATE.labQuery[part] || '')}">
      </div>
      <div class="row tight">${chips.map(([k, t]) =>
        `<span class="chip ${f === k ? 'on' : ''}" data-lf="${k}">${esc(t)}</span>`).join('')}</div>
      <span class="spacer"></span>
      <button class="btn primary" data-new="1">+ 新建实验</button>
    </div>
    <div class="mt4">${body}</div>`;
}

/* ---------------------------------------------- 实验编辑弹层 */
let editingId = null;
let editingPart = 'A';

function firstOf(obj, keys) {
  for (const k of keys) {
    const v = obj ? obj[k] : undefined;
    if (v !== undefined && v !== null && v !== '') return v;
  }
  return '';
}
function repRow(kind, item, i) {
  item = item || {};
  if (kind === 'step') {
    const title = firstOf(item, ['title', '做什么', 'what']);
    const detail = firstOf(item, ['detail', '怎么做', 'how']);
    return `<div class="rep-row" data-kind="step" style="grid-template-columns:26px 1fr 2fr 32px">
      <span class="n">${i + 1}</span>
      <input class="input" data-k="title" placeholder="这一步做什么" value="${esc(title)}">
      <input class="input" data-k="detail" placeholder="怎么做 / 关键调用" value="${esc(detail)}">
      <button class="btn sm ghost del" data-del="1" title="删除">✕</button></div>`;
  }
  if (kind === 'data') {
    const name = firstOf(item, ['name', '量名']);
    const value = firstOf(item, ['value', '值']);
    const unit = firstOf(item, ['unit', '单位']);
    const note = firstOf(item, ['note', '备注']);
    return `<div class="rep-row" data-kind="data" style="grid-template-columns:1.2fr 1fr 90px 1.6fr 32px">
      <input class="input" data-k="name" placeholder="量名 fx" value="${esc(name)}">
      <input class="input mono" data-k="value" placeholder="1250.31" value="${esc(value)}">
      <input class="input" data-k="unit" placeholder="px" value="${esc(unit)}">
      <input class="input" data-k="note" placeholder="备注" value="${esc(note)}">
      <button class="btn sm ghost del" data-del="1" title="删除">✕</button></div>`;
  }
  const key = firstOf(item, ['key', '指标', 'name']);
  const value = firstOf(item, ['value', '值']);
  const note = firstOf(item, ['note', '备注']);
  let verdict = firstOf(item, ['verdict', '判定']);
  if (verdict === '通过') verdict = 'pass';
  if (verdict === '未通过') verdict = 'fail';
  return `<div class="rep-row" data-kind="result" style="grid-template-columns:1.3fr 1fr 130px 1.6fr 32px">
    <input class="input" data-k="key" placeholder="指标 rms_px" value="${esc(key)}">
    <input class="input mono" data-k="value" placeholder="0.24" value="${esc(value)}">
    <select class="select" data-k="verdict">
      <option value="">未判定</option>
      <option value="pass"${verdict === 'pass' ? ' selected' : ''}>通过</option>
      <option value="fail"${verdict === 'fail' ? ' selected' : ''}>未通过</option>
    </select>
    <input class="input" data-k="note" placeholder="备注" value="${esc(note)}">
    <button class="btn sm ghost del" data-del="1" title="删除">✕</button></div>`;
}

function fillRep(kind, items) {
  const box = $(kind === 'step' ? '#rep-steps' : kind === 'data' ? '#rep-data' : '#rep-results');
  box.innerHTML = (items && items.length ? items : [{}]).map((it, i) => repRow(kind, it, i)).join('');
}

function openLab(lab, part) {
  const pre = lab && lab.prefill ? lab.prefill : null;   // 「就这一步开实验」带上流程步骤
  if (pre) lab = null;
  editingId = lab ? lab.id : null;
  editingPart = lab ? (lab.part || 'A') : (part || (pre && pre.part) || 'A');
  $('#lab-modal-t').textContent = lab ? '编辑实验'
    : (pre ? `按流程步骤开实验（${PART_SHORT[editingPart]}）` : `新建实验（${PART_SHORT[editingPart]}）`);
  $('#f-part').value = editingPart;
  $('#f-status').value = lab ? lab.status : 'planned';
  $('#f-owner').value = lab ? (lab.owner || '') : '';
  $('#f-tags').value = lab ? (lab.tags || []).join(', ') : '';
  $('#f-name').value = lab ? lab.name : (pre ? `${pre.id.toUpperCase()} ${pre.name}` : '');
  $('#f-goal').value = lab ? (lab.goal || '') : (pre ? (pre.accept || '') : '');
  $('#f-method').value = lab ? (lab.method || '') : (pre ? (pre.call || '') : '');
  fillRep('step', lab ? lab.steps : []);
  fillRep('data', lab ? lab.data : []);
  fillRep('result', lab ? lab.results : []);
  $('#lab-del').classList.toggle('hide', !lab);
  $('#lab-modal-hint').textContent = lab ? `正在编辑 ${lab.id}`
    : (pre ? `名字与验收线已按 ${pre.id.toUpperCase()} 填好 —— 还要补实验数据与结果`
           : '保存后可在列表里继续编辑');
  $('#lab-mask').classList.add('on');
  setTimeout(() => $('#f-name').focus(), 60);
}

/* 实验页（handout.js）跨文件调用它。2026-12-0X 前这里是死链：定义在 IIFE 里没导出，
   handout.js 的 if (window.openLab) 静默跳过 —— 页面上的「编辑」「＋ 新建实验」点了没反应。
   导出格式与上面 window.toast 一致：紧跟定义、单独一行。 */
window.openLab = openLab;

function closeLab() { $('#lab-mask').classList.remove('on'); editingId = null; }

function collectRep(kind) {
  const box = $(kind === 'step' ? '#rep-steps' : kind === 'data' ? '#rep-data' : '#rep-results');
  return $$('.rep-row', box).map((row, i) => {
    const o = {};
    $$('[data-k]', row).forEach(inp => { o[inp.dataset.k] = inp.value.trim(); });
    if (kind === 'step') o.no = i + 1;
    return o;
  }).filter(o => Object.values(o).some(v => v !== '' && v !== undefined));
}

function labPayload() {
  const name = $('#f-name').value.trim();
  if (!name) { toast('项目名称必填', 'err'); $('#f-name').focus(); return null; }
  return {
    part: $('#f-part').value,
    name,
    status: $('#f-status').value,
    owner: $('#f-owner').value,
    tags: $('#f-tags').value.split(/[,，]/).map(s => s.trim()).filter(Boolean),
    goal: $('#f-goal').value.trim(),
    method: $('#f-method').value.trim(),
    steps: collectRep('step'),
    data: collectRep('data'),
    results: collectRep('result'),
  };
}

async function refreshLabs() {
  STATE.labs = await API.labs.list();
  $('#db-stat').textContent = `${STATE.labs.length} 项实验`;
  PARTS.forEach(renderLabs);

  renderOverview();
}

async function saveLab() {
  const p = labPayload();
  if (!p) return;
  try {
    if (editingId) { await API.labs.update(editingId, p); toast('已保存'); }
    else { await API.labs.create(p); toast('已新建实验'); }
    closeLab();
    await refreshLabs();
    /* 实验页由 handout.js 渲染，保存后要主动重画一次，
       否则页面还停在旧内容上（用户看不到刚改的东西）。 */
    const v = window.currentView ? window.currentView() : '';
    if (/^lab[123]$/.test(v) && window.HDVIEW && window.HDVIEW.show) window.HDVIEW.show(v);
  } catch (e) { toast('保存失败：' + e.message, 'err'); }
}
