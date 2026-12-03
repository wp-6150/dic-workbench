'use strict';

function bindPanels() {
  /* 弹层内交互 */
  _el('#lab-close').onclick = closeLab;
  _el('#lab-cancel').onclick = closeLab;
  _el('#lab-mask').addEventListener('click', e => { if (e.target.id === 'lab-mask') closeLab(); });
  _el('#lab-save').onclick = saveLab;
  _el('#lab-del').onclick = async () => {
    if (!editingId) return;
    if (!confirm('删除这个实验？此操作不可撤销（记录在 dic.db 里，不进 Git 备份）。')) return;
    try {
      await API.labs.remove(editingId);
      closeLab(); await refreshLabs();
      toast('已删除');
    } catch (e) { toast('删除失败：' + e.message, 'err'); }
  };
  $$('[data-add]').forEach(b => b.onclick = () => {
    const kind = b.dataset.add;
    const box = $(kind === 'step' ? '#rep-steps' : kind === 'data' ? '#rep-data' : '#rep-results');
    const n = $$('.rep-row', box).length;
    box.insertAdjacentHTML('beforeend', repRow(kind, {}, n));
  });
  ['#rep-steps', '#rep-data', '#rep-results'].forEach(sel => {
    $(sel).addEventListener('click', e => {
      const d = e.target.closest('[data-del]'); if (!d) return;
      const row = d.closest('.rep-row'); const box = row.parentElement;
      row.remove();
      if (!$$('.rep-row', box).length) {
        const kind = box.id === 'rep-steps' ? 'step' : box.id === 'rep-data' ? 'data' : 'result';
        box.insertAdjacentHTML('beforeend', repRow(kind, {}, 0));
      }
      $$('.rep-row', box).forEach((r, i) => { const n = $('.n', r); if (n) n.textContent = i + 1; });
    });
  });

  /* 流程页：点一下就把子步骤状态改掉 */
  PARTS.forEach(part => {
    const box = $(`#flow-steps-${part}`);
    if (box) box.addEventListener('click', async e => {
      const c = e.target.closest('[data-step]'); if (!c) return;
      const sid = c.dataset.step, st = c.dataset.st;
      try {
        await API.steps.set(sid, { status: st });
        const s = (STATE.flows[part] || []).find(x => x.id === sid);
        if (s) s.state = st;
        renderFlow(part); renderOverview();
        toast(`${sid.toUpperCase()} → ${(STEP_STATE[st] || [''])[0]}`);
      } catch (err) { toast('状态更新失败：' + err.message, 'err'); }
    });
  });

  /* 上传表单 */
  ['#u-type', '#u-member', '#u-date', '#u-version', '#u-params'].forEach(sel => {
    const mark = () => { uTouched = true; };
    _el(sel).addEventListener('input', mark);
    _el(sel).addEventListener('input', updatePreview);
    _el(sel).addEventListener('change', updatePreview);
  });
  _el('#u-submit').onclick = async () => {
    const p = formPayload();
    const btn = $('#u-submit');
    btn.disabled = true; btn.textContent = '提交中…';
    try {
      const files = $('#u-file').files;
      let list = [];
      if (files && files.length) list = await API.uploadFiles(files, p);
      const r = await API.uploads.create(Object.assign({}, p, {
        files: list,
        summary: $('#u-summary').value.trim(),
        metrics: $('#u-metrics').value.trim(),
      }));
      toast('已上传 → ' + r.archive_path);
      STATE.uploads = await API.uploads.list();
      renderOverview();
      $('#u-summary').value = ''; $('#u-metrics').value = ''; $('#u-file').value = '';
      $('#db-stat').textContent = `${STATE.labs.length} 项实验`;
    } catch (e) { toast('提交失败：' + e.message, 'err'); }
    finally { btn.disabled = false; btn.textContent = '提交'; updatePreview(); }
  };

  /* 采集登记死链路已整体移除（迭代05 冗余审查 R2）；data-close 是各弹层通用关闭按钮 */
  $$('[data-close]').forEach(b => b.onclick = () => $('#' + b.dataset.close).classList.remove('on'));

  /* 同步登记 */
  _el('#sync-add').onclick = () => {
    const ch = $('#y-channel').value;
    $('#y-endpoint').value = ch === 'smb' ? '\\\\10.20.30.40\\dic-course\\'
                                          : 'http://10.20.30.41/git/dic-course.git';
    $('#sync-mask').classList.add('on');
  };
  _el('#sync-mask').addEventListener('click', e => { if (e.target.id === 'sync-mask') e.target.classList.remove('on'); });
  _el('#y-channel').addEventListener('change', () => {
    $('#y-endpoint').value = $('#y-channel').value === 'smb'
      ? '\\\\10.20.30.40\\dic-course\\' : 'http://10.20.30.41/git/dic-course.git';
  });
  _el('#y-save').onclick = async () => {
    try {
      await API.sync.create({
        channel: $('#y-channel').value, action: $('#y-action').value,
        endpoint: $('#y-endpoint').value.trim(),
        file_count: parseInt($('#y-count').value || '0', 10),
        result: $('#y-result').value, message: $('#y-message').value.trim(),
      });
      $('#sync-mask').classList.remove('on');
      STATE.syncs = await API.sync.list();

      toast('已记录同步');
    } catch (e) { toast('记录失败：' + e.message, 'err'); }
  };

  /* 冲突处理 */
  _el('#cf-list').addEventListener('click', async e => {
    const b = e.target.closest('[data-cf]'); if (!b) return;
    try {
      await API.conflicts.resolve(b.dataset.cf, { resolution: b.dataset.res, decided_by: 'ui' });
      STATE.conflicts = await API.get('/api/conflicts');

      toast('已登记处理方式');
    } catch (err) { toast('操作失败：' + err.message, 'err'); }
  });

  /* 交付包：实验记录 + 上传台账 + 已归档文件 + 自动交付说明 */
  const dbtn = $('#dossier-btn');
  if (dbtn) dbtn.onclick = () => {
    window.location.href = '/api/export/dossier';
    toast('正在打包交付包……浏览器会自动下载 zip');
  };


  /* ---------------- 讲课台（老师） ---------------- */
  const gotoLab = p => { location.hash = '#' + String(p).toLowerCase() + '-labs'; };

  const ovT = $('#ov-teacher');
  if (ovT) ovT.addEventListener('click', async e => {
    const g = e.target.closest('[data-golab]');
    if (g) { gotoLab(g.dataset.golab); return; }
    const tk = e.target.closest('[data-tk]');
    if (tk) {
      try {
        await API.teacher.taskStatus(tk.dataset.tk, { status: tk.dataset.ts });
        STATE.tasks = await API.teacher.tasks();
        renderOverviewTeacher(); renderTasks();
        toast('任务状态已更新');
      } catch (err) { toast('更新失败：' + err.message, 'err'); }
    }
  });

  _el('#h-save').onclick = saveHandout;
  _el('#h-cancel').onclick = resetHandoutForm;

  /* 讲义 Word 导入（迭代12）：.docx → Markdown，公式由 OMML 转成 $LaTeX$。
     三件事一起做：① 转正文填进左框（老师过一遍再保存）② 原始 .docx 作为附件落盘留档
     ③ 把统计念出来（转了多少公式 / 多少插图），**不替老师判断内容对不对**。 */
  const hoBtn = $('#h-docx'), hoFile = $('#h-docx-file');
  if (hoBtn && hoFile) {
    hoBtn.onclick = () => hoFile.click();
    hoFile.onchange = async () => {
      const f = hoFile.files && hoFile.files[0];
      hoFile.value = '';
      if (!f) return;
      const old = hoBtn.textContent;
      hoBtn.disabled = true;
      hoBtn.textContent = '解析中…';
      try {
        const r = await API.teacher.importDocx(f);
        $('#h-title').value = ($('#h-title').value || '').trim()
          || f.name.replace(/\.[^.]+$/, '');
        $('#h-body').value = r.markdown || '';
        const s = r.stats || {};
        $('#h-analysis').textContent =
          `已导入：${s.math || 0} 个公式转成 $LaTeX$ · ${s.images || 0} 处插图 · ${s.headings || 0} 个小节`;
        try {
          dFiles = dFiles.concat(await API.teacher.uploadHandoutFiles([f]));
          toast(`已导入 ${f.name}：公式 ${s.math || 0} 个已转为 LaTeX，原文件已留档 —— 请核对后保存`);
        } catch (e2) {
          toast(`正文已导入，但原文件留档失败：${e2.message}`, 'err');
        }
      } catch (e) {
        toast(e.message, 'err');
      } finally {
        hoBtn.disabled = false;
        hoBtn.textContent = old;
      }
    };
  }

  _el('#h-analyze').onclick = async () => {
    const body = $('#h-body').value;
    if (!body.trim()) { toast('先把讲义正文粘进来', 'err'); return; }
    try {
      const a = await API.teacher.analyze({ body });
      $('#h-analysis').innerHTML = a.count
        ? `看上去能抽出 <b>${a.count}</b> 条术语（高 ${a.high} · 中 ${a.mid} · 低 ${a.low}）：`
          + a.candidates.slice(0, 10).map(c => esc(c.term)).join('、') + (a.count > 10 ? ' …' : '')
        : '没抽到可定义的术语 —— 试试给小节加标题，或写成「X 是 …」的完整句子';
    } catch (e) { toast('解析失败：' + e.message, 'err'); }
  };

  _el('#h-list').addEventListener('click', async e => {
    const gen = e.target.closest('[data-hgen]');
    if (gen) {
      try {
        const g = await API.teacher.generate(gen.dataset.hgen);
        if (g.created) {
          toast(`生成 ${g.created} 张草稿`
            + ((g.dups || []).length ? `，其中 ${g.dups.length} 条与已有卡同名` : ''));
        } else {
          toast(g.hint || '没有新的可抽取术语', g.hint ? 'err' : '');
        }
        draftFilter = 'draft';
        await load();
      } catch (err) { toast('生成失败：' + err.message, 'err'); }
      return;
    }
    const ed = e.target.closest('[data-hedit]');
    if (ed) {
      const h = STATE.handouts.find(x => x.id === ed.dataset.hedit);
      if (!h) return;
      editingHandout = h.id;
      $('#h-title').value = h.title;
      $('#h-part').value = h.part;
      $('#h-body').value = h.body;
      $('#h-analysis').textContent = '';
      $('#h-cancel').classList.remove('hide');
      $('#h-save').textContent = '保存修改';
      window.scrollTo(0, 0);
      toast('已载入讲义，改完点「保存修改」');
      return;
    }
    const del = e.target.closest('[data-hdel]');
    if (del) {
      if (!confirm('删除这份讲义？已发布的名词卡会保留，未发布的草稿一并删除。')) return;
      try {
        await API.teacher.deleteHandout(del.dataset.hdel);
        if (editingHandout === del.dataset.hdel) resetHandoutForm();
        await load();
        toast('已删除');
      } catch (err) { toast('删除失败：' + err.message, 'err'); }
    }
  });

  _el('#d-chips').addEventListener('click', e => {
    const c = e.target.closest('[data-df]'); if (!c) return;
    draftFilter = c.dataset.df; renderDrafts();
  });

  _el('#d-batch').onclick = async () => {
    const ids = STATE.drafts
      .filter(d => d.status === 'draft' && d.confidence === 'high').map(d => d.id);
    if (!ids.length) { toast('没有高置信的待审草稿', 'err'); return; }
    if (!confirm(`发布这 ${ids.length} 张高置信草稿？发布后学生在「名词解释」页立刻能看到。`)) return;
    try {
      const r = await API.teacher.publishBatch({ ids });
      toast(`已发布 ${(r.published || []).length} 张`
        + ((r.merged || []).length ? `，并入 ${r.merged.length} 张` : '')
        + ((r.skipped || []).length ? `，跳过 ${r.skipped.length} 张同名` : '')
        + ((r.renamed || []).length ? `，${r.renamed.length} 张同名已改名另存` : ''));
      await load();
    } catch (err) { toast('批量发布失败：' + err.message, 'err'); }
  };

  _el('#d-list').addEventListener('click', async e => {
    const ed = e.target.closest('[data-dedit]');
    if (ed) {
      editingDraft = editingDraft === ed.dataset.dedit ? null : ed.dataset.dedit;

      return;
    }
    const sv = e.target.closest('[data-dsave]');
    if (sv) {
      const id = sv.dataset.dsave;
      const card = sv.closest('.term');
      const p = {};
      $$('[data-dk]', card).forEach(t => { p[t.dataset.dk] = t.value.trim(); });
      const d = STATE.drafts.find(x => x.id === id) || {};
      try {
        const r = await API.teacher.saveDraft(id, {
          term: d.term, part: d.part, grp: d.grp, en: d.en, prereq: d.prereq, ...p,
        });
        toast(`已保存（覆盖 ${r.coverage}/5）`
          + (r.needs.length ? `，还缺 ${r.needs.map(x => SEG_NAME[x] || x).join('、')}` : ''));
        editingDraft = null;
        await load();
      } catch (err) { toast('保存失败：' + err.message, 'err'); }
      return;
    }
    const pub = e.target.closest('[data-dpub]');
    if (pub) { await publishDraft(pub.dataset.dpub, pub.dataset.mode || 'rename'); return; }
    const dl = e.target.closest('[data-ddel]');
    if (dl) {
      if (!confirm('删除这张草稿？已发布的卡在 data/terms.json 里，不会被删。')) return;
      try { await API.teacher.deleteDraft(dl.dataset.ddel); await load(); toast('草稿已删除'); }
      catch (err) { toast('删除失败：' + err.message, 'err'); }
    }
  });

  _el('#t-add').onclick = async () => {
    const title = $('#t-title').value.trim();
    if (!title) { toast('任务标题必填', 'err'); return; }
    try {
      await API.teacher.addTask({
        title, part: $('#t-part').value, due: $('#t-due').value.trim(),
        brief: $('#t-brief').value.trim(),
        lab_id: ($('#t-lab') && $('#t-lab').value) || '',
      });
      $('#t-title').value = ''; $('#t-brief').value = ''; $('#t-due').value = '';
      toast('任务已发布 —— 学生在总览页「老师布置」里能看到');
      await load();
    } catch (e) { toast('发布失败：' + e.message, 'err'); }
  };

  _el('#t-list').addEventListener('click', async e => {
    const st = e.target.closest('[data-tst]');
    if (st) {
      try {
        await API.teacher.taskStatus(st.dataset.tst, { status: st.dataset.to });
        STATE.tasks = await API.teacher.tasks();
        renderTasks(); renderOverviewTeacher();
        toast('已更新');
      } catch (err) { toast('更新失败：' + err.message, 'err'); }
      return;
    }
    const dl = e.target.closest('[data-tdel]');
    if (dl) {
      if (!confirm('删除这条任务？')) return;
      try { await API.teacher.delTask(dl.dataset.tdel); await load(); toast('已删除'); }
      catch (err) { toast('删除失败：' + err.message, 'err'); }
    }
  });

  _el('#l-add').onclick = async () => {
    const name = $('#l-name').value.trim();
    if (!name) { toast('实验名称必填', 'err'); return; }
    const steps = $('#l-steps').value.split('\n').map(s => s.trim()).filter(Boolean)
      .map((s, i) => {
        const parts = s.split('|');
        return { no: i + 1, title: (parts[0] || '').trim(), detail: (parts[1] || '').trim() };
      });
    try {
      await API.labs.create({
        name, part: $('#l-part').value, origin: 'teacher', status: 'planned',
        goal: $('#l-goal').value.trim(), method: $('#l-method').value.trim(),
        steps, tags: ['老师发布'],
      });
      $('#l-name').value = ''; $('#l-goal').value = '';
      $('#l-method').value = ''; $('#l-steps').value = '';
      toast('实验已发布 —— 学生在该部分的「实验」页能看到');
      await load();
    } catch (e) { toast('发布失败：' + e.message, 'err'); }
  };

  _el('#l-list').addEventListener('click', e => {
    const g = e.target.closest('[data-golab]');
    if (g) gotoLab(g.dataset.golab);
  });

  /* 键盘 */
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { closeLab(); $$('.mask').forEach(m => m.classList.remove('on')); }
    if ((e.ctrlKey || e.metaKey) && e.key === 's' && $('#lab-mask').classList.contains('on')) {
      e.preventDefault(); saveLab();
    }
  });
}

