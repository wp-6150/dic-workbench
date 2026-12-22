'use strict';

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
  $('#db-stat').textContent = `${STATE.labs.length} 实验`;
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
    if (/^lab[1-4]$/.test(v) && window.HDVIEW && window.HDVIEW.show) window.HDVIEW.show(v);
  } catch (e) { toast('保存失败：' + e.message, 'err'); }
}
