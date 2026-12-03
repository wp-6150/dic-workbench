'use strict';

/* ============================================================ ② 上传 */
async function loadParamRefs() {
  try {
    const r = await API.get('/api/params-refs');
    const refs = r.refs || [];
    $('#params-list').innerHTML = refs.map(v => `<option value="${esc(v)}"></option>`).join('');
    $('#u-params-hint').innerHTML = refs.length
      ? `指向这次结果所用的那一版标定参数文件 —— 已有 <b>${refs.length}</b> 个候选，点输入框可选，也可手填`
      : esc(r.hint || '');
  } catch (e) { /* 拿不到候选不影响手填 */ }
}

function formPayload() {
  return {
    lab_type: $('#u-type').value, member: $('#u-member').value,
    date: $('#u-date').value.trim(), version: $('#u-version').value.trim(),
    params_ref: $('#u-params').value.trim(),
    lab_id: ($('#u-lab') && $('#u-lab').value) || '',
  };
}

let previewTimer = null;
let uTouched = false; // 没动过表单前不显示校验红错，别一打开就吓人
function updatePreview() {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(async () => {
    const p = formPayload();
    try {
      const r = await API.uploads.preview(p);
      $('#u-preview').textContent = r.ok ? r.archive_path : '（参数不全，无法拼接）';
      $('#u-errors').innerHTML = (uTouched && !r.ok)
        ? r.errors.map(e => `<div class="inline-err">· ${esc(e)}</div>`).join('')
        : (r.ok ? '' : '<div class="tiny muted">填写中 —— 日期、版本、参数引用齐了路径就能拼出来</div>');
      const bad = !p.params_ref.trim();
      $('#u-submit').disabled = bad || !r.ok;
      $('#u-submit').title = bad ? '参数引用必填' : (r.ok ? '' : '请先修正上面的问题');
      $('#u-params').classList.toggle('err', bad && uTouched);
    } catch (e) { /* 忽略预演失败 */ }
  }, 180);
}

/* ============================================================ ③ 同步 */
/* ==================================================== 总览 · 老师布置 */

function renderReciteRecords() {
  const t = $('#rc-list');
  if (!t) return;
  const rows = Object.values(STATE.reciteMastery || {}).sort((a, b) => (a.term_id > b.term_id ? 1 : -1));
  if (!rows.length) {
    t.innerHTML = `<tbody><tr><td class="dim small" style="padding:20px 12px">
      还没有复述记录。学生在名词解释页每张卡下面点「提交复述」后，这里会显示
      <b>每张卡最新一次</b>的结果 —— 四项全过才记「已掌握」，没过的写着缺什么。</td></tr></tbody>`;
    return;
  }
  t.innerHTML = `<thead><tr><th>名词卡</th><th>部分</th><th>人</th><th>结论</th>
      <th class="num">第几次</th><th>最关键缺口</th><th>时间</th></tr></thead><tbody>` +
    rows.map(r => `<tr>
      <td><b>${esc(r.term)}</b><div class="tiny muted mono">${esc(r.term_id)}</div></td>
      <td><span class="badge">${esc(r.part)}</span></td>
      <td>${esc(r.member || '未署名')}</td>
      <td><span class="badge ${r.mastered ? 'ok' : 'warn'}">${esc(r.verdict)}</span></td>
      <td class="num">${r.attempt}</td>
      <td class="dim small">${esc(r.gap || '—')}</td>
      <td class="mono small muted">${esc(r.created_at)}</td></tr>`).join('') + '</tbody>';
}

/* 任务可以挂到某个实验上（可选）—— 下拉跟着实验列表走，保留已选值 */

function resetHandoutForm() {
  editingHandout = null;
  dFiles = [];
  $('#h-title').value = '';
  $('#h-body').value = '';
  $('#h-file').value = '';
  $('#h-analysis').textContent = '';
  $('#h-cancel').classList.add('hide');
  $('#h-save').textContent = '保存讲义';
}

async function saveHandout() {
  const title = $('#h-title').value.trim();
  const body = $('#h-body').value;
  if (!title) { toast('讲义标题必填', 'err'); $('#h-title').focus(); return; }
  if (!body.trim()) { toast('讲义正文不能为空', 'err'); $('#h-body').focus(); return; }
  const btn = $('#h-save');
  btn.disabled = true;
  try {
    let files = editingHandout
      ? ((STATE.handouts.find(h => h.id === editingHandout) || {}).files || []) : dFiles;
    const inp = $('#h-file');
    if (inp.files && inp.files.length) {
      files = files.concat(await API.teacher.uploadHandoutFiles(inp.files));
    }
    const r = await API.teacher.saveHandout({
      id: editingHandout || '', title, part: $('#h-part').value, body, files,
    });
    toast('讲义已保存');
    const g = await API.teacher.generate(r.id);
    if (g.created) toast(`自动生成 ${g.created} 张名词卡草稿，去 ② 里审阅`);
    else toast(g.hint || '这份讲义没有新的可抽取术语', g.hint ? 'err' : '');
    resetHandoutForm();
    draftFilter = 'draft';
    await load();
    if (g.created) location.hash = '#teacher';
  } catch (e) {
    toast('保存失败：' + e.message, 'err');
  } finally {
    btn.disabled = false;
  }
}

async function publishDraft(id, mode) {
  try {
    const r = await API.teacher.publish(id, { mode });
    if (r.merged && r.merged.length) {
      const f = r.merged[0].filled || [];
      if (f.length) toast(`已并入 ${r.merged[0].tid}，补了 ${f.map(x => SEG_NAME[x] || x).join('、')}`);
      else toast(r.hint || '那张卡没有可补的段落', 'err');
    } else if (r.published && r.published.length) {
      toast(`已发布「${r.published[0].term}」→ ${r.published[0].tid}（学生刷新即可见）`);
    } else if (r.skipped && r.skipped.length) {
      toast(`同名，已跳过「${r.skipped[0]}」`);
    }
    editingDraft = null;
    await load();
  } catch (e) {
    toast('发布失败：' + e.message, 'err');
  }
}

