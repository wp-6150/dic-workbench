'use strict';

function bindPanels() {
  /* 实验编辑弹层 */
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

  /* data-close 是各弹层通用关闭按钮 */
  $$('[data-close]').forEach(b => b.onclick = () => $('#' + b.dataset.close).classList.remove('on'));

  /* 交付包：实验记录 + 上传台账 + 已归档文件 + 自动交付说明 */
  const dbtn = $('#dossier-btn');
  if (dbtn) dbtn.onclick = () => {
    window.location.href = '/api/export/dossier';
    toast('正在打包交付包……浏览器会自动下载 zip');
  };

  /* 侧栏：启动拍照程序（采集台）→ 起来后新开标签页进拍照页。
     侧栏「数据处理 / 轨迹追踪」两个独立入口也走这里：先确保 8321 在跑，再打开对应那一页。 */
  function openCapturePage(path, say) {
    const target = window.CAPTURE_ORIGIN + (path || '/');
    /* 弹窗必须在点击的同一拍里开：等 fetch 回来再 window.open 会被浏览器当弹窗拦掉（按钮就像没反应）。 */
    let win = null;
    try { win = window.open('about:blank', '_blank'); } catch (e) { win = null; }
    const go = (url) => {
      if (win && !win.closed) { try { win.location.href = url; return; } catch (e) { /* 退回再开一次 */ } }
      const w2 = window.open(url, '_blank');
      if (!w2) say('浏览器拦住了新窗口：请允许本站弹出窗口，或直接打开 ' + url, 'warn');
    };
    say('正在启动拍照程序…', 'muted');
    return fetch('/api/capture/start', { method: 'POST' })
      .then(r => r.json().catch(() => ({})).then(d => ({ d, status: r.status })))
      .then(({ d, status }) => {
        if (d.ok || d.port_busy) {
          say(d.port_busy && !d.ok ? '拍照程序已经在运行，已打开页面' : (d.already ? '已在运行，已打开页面' : '已启动，已打开页面'), 'ok');
          go(target);
        } else {
          if (win && !win.closed) { try { win.close(); } catch (e) { } }
          say(d.error || ('启动失败（HTTP ' + status + '）'), 'danger');
        }
      })
      .catch(e => {
        if (win && !win.closed) { try { win.close(); } catch (e2) { } }
        say('启动失败：' + (e && e.message ? e.message : e), 'danger');
      });
  }
  window.openCapturePage = function (path) {
    return openCapturePage(path, (t, k) => toast(t, k === 'danger' ? 'err' : ''));
  };
  const capBtn = $('#nav-capture-btn'), capMsg = $('#nav-capture-msg');
  if (capBtn) capBtn.onclick = () => {
    if (capBtn.disabled) return;
    const say = (t, k) => { if (capMsg) { capMsg.textContent = t || ''; capMsg.className = 'tiny ' + (k || 'muted'); } };
    capBtn.disabled = true;
    openCapturePage('/', say).finally(() => { capBtn.disabled = false; });
  };

  /* 键盘 */
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { closeLab(); $$('.mask').forEach(m => m.classList.remove('on')); }
    if ((e.ctrlKey || e.metaKey) && e.key === 's' && $('#lab-mask').classList.contains('on')) {
      e.preventDefault(); saveLab();
    }
  });
}
