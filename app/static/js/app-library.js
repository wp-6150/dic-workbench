/* app-library.js —— 资料库：讲义｜线代｜A｜B｜C 切换；A/B/C 下是文件夹树 + 文件列表 */
'use strict';
(function () {
  var $ = function (s) { return document.querySelector(s); };
  function esc(s) { return String(s == null ? '' : s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;'); }
  var loaded = false, data = null;
  var state = { tab: 'handout', cur: '', curRel: '' };
  var FIXED = ['handout', 'algebra', 'A', 'B', 'C'];
  function fmtSize(n) { n = Number(n || 0); if (n >= 1048576) return (n / 1048576).toFixed(1) + ' MB'; if (n >= 1024) return (n / 1024).toFixed(0) + ' KB'; return n + ' B'; }
  function badge(kind) { var map = { pdf: 'PDF', image: '图片', file: '文件' }; return '<span class="badge">' + (map[kind] || '文件') + '</span>'; }
  function setStatus(t, kind) { var el = $('#lib-status'); if (el) { el.textContent = t || ''; el.className = 'hint ' + (kind || ''); } }
  function cats() { return (data && data.categories) || []; }
  function catByTab(tab) {
    var list = cats();
    for (var i = 0; i < list.length; i++) if (list[i].name === tab) return list[i];
    return list.filter(function (c) { return c.name.charAt(0) === tab; })[0] || null;
  }
  function primaryOf(letter) {
    return cats().filter(function (c) { return c.name.charAt(0) === letter; })[0] || null;
  }
  function tabOfCat(cat) {
    if (!cat) return '';
    var ch = cat.name.charAt(0);
    if ('ABC'.indexOf(ch) >= 0 && primaryOf(ch) === cat) return ch;
    return cat.name;
  }
  function allTabs() {
    var t = FIXED.slice();
    cats().forEach(function (c) { if (tabOfCat(c) === c.name && t.indexOf(c.name) < 0) t.push(c.name); });
    return t;
  }
  function renderTabs() {
    var bar = $('.lib-tabs'); if (!bar) return;
    Array.prototype.slice.call(bar.querySelectorAll('.lib-tab')).forEach(function (b) { b.remove(); });
    var sp = bar.querySelector('.spacer'); if (!sp) return;
    var html = allTabs().map(function (tab) {
      var cat = (tab === 'handout' || tab === 'algebra') ? null : catByTab(tab);
      var label = tab === 'handout' ? '讲义' : (tab === 'algebra' ? '线代' : tab);
      if (cat && tab.length <= 1) label = tab + ' ' + cat.name.replace(/^[A-Za-z][-_\s]*/, '');
      else if (cat) label = cat.name;
      return '<button type="button" class="lib-tab' + (state.tab === tab ? ' on' : '') + '" data-lib-tab="' + esc(tab) + '" role="tab" title="' + esc(cat ? cat.name : label) + '">' + esc(label) + '</button>';
    }).join('');
    sp.insertAdjacentHTML('beforebegin', html);
  }
  function applyPane() {
    Array.prototype.slice.call(document.querySelectorAll('.lib-pane')).forEach(function (p) {
      var name = p.getAttribute('data-lib-pane');
      var on = (state.tab === 'handout') ? name === 'handout' : (state.tab === 'algebra' ? name === 'algebra' : name === 'files');
      p.classList.toggle('on', on);
    });
  }
  function renderTree(cat) {
    var box = $('#lib-tree'); if (!box) return;
    var dirs = (cat.dirs || []).slice().sort();
    box.innerHTML = dirs.map(function (d) {
      var rel = d.indexOf(cat.name + '/') === 0 ? d.slice(cat.name.length + 1) : '';
      var depth = rel ? rel.split('/').length : 0;
      var label = rel ? rel.split('/').pop() : cat.name;
      return '<button type="button" class="lib-node' + (d === state.cur ? ' on' : '') + '" data-dir="' + esc(d) + '" style="padding-left:' + (8 + depth * 14) + 'px" title="' + esc(d) + '">' + esc(label) + '</button>';
    }).join('');
  }
  function fileRow(it) {
    var open = it.url + '&inline=1';
    return '<tr><td><div class="lib-name" title="' + esc(it.name) + '">' + esc(it.name) + '</div></td><td>' + badge(it.kind) + '</td><td class="mono tiny">' + fmtSize(it.size) + '</td><td class="tiny muted">' + esc(it.date || '') + '</td>'
      + '<td><div class="row tight"><a class="btn sm" href="' + open + '" target="_blank" rel="noopener">打开</a>'
      + '<a class="btn sm ghost" href="' + it.url + '">下载</a>'
      + '<button type="button" class="btn sm ghost" data-del="' + esc(it.rel) + '">删除</button></div></td></tr>';
  }
  function syncHash(cat) {
    if (!cat) return;
    var rel = state.cur.indexOf(cat.name + '/') === 0 ? state.cur.slice(cat.name.length + 1) : '';
    var key = tabOfCat(cat) || cat.name.charAt(0);
    var h = '#library!' + key + (rel ? '/' + rel : '');
    if (location.hash !== h) { try { history.replaceState(null, '', h); } catch (e) { } }
  }
  function renderFiles() {
    var box = $('#lib-content'); if (!box) return;
    if (state.tab === 'handout' || state.tab === 'algebra') return;
    var cat = catByTab(state.tab);
    var q = ($('#lib-search') && $('#lib-search').value || '').trim().toLowerCase();
    if (!loaded) { box.innerHTML = '<div class="empty sm">读取中…</div>'; return; }
    if (!cat) { if ($('#lib-tree')) $('#lib-tree').innerHTML = ''; if ($('#lib-crumb')) $('#lib-crumb').innerHTML = ''; box.innerHTML = '<div class="empty sm">资料库下没有这个分类文件夹</div>'; return; }
    if (state.curRel) {
      var cand = cat.name + '/' + state.curRel;
      if ((cat.dirs || []).indexOf(cand) >= 0) state.cur = cand;
      state.curRel = '';
    }
    if (!state.cur || (cat.dirs || []).indexOf(state.cur) < 0 || state.cur.indexOf(cat.name) !== 0) state.cur = cat.name;
    syncHash(cat);
    renderTree(cat);
    var relCur = state.cur.indexOf(cat.name + '/') === 0 ? state.cur.slice(cat.name.length + 1) : '';
    var parts = relCur ? relCur.split('/') : [], acc = cat.name;
    var crumb = '<button type="button" data-dir="' + esc(cat.name) + '">' + esc(cat.name) + '</button>';
    parts.forEach(function (p) { acc += '/' + p; crumb += '<span class="sep">/</span><button type="button" data-dir="' + esc(acc) + '">' + esc(p) + '</button>'; });
    if ($('#lib-crumb')) $('#lib-crumb').innerHTML = crumb;
    var items = cat.items || [], html = '';
    if (q) {
      var hit = items.filter(function (it) { return (it.name + ' ' + it.rel).toLowerCase().indexOf(q) >= 0; });
      html = hit.length
        ? '<div class="tbl-wrap"><table class="tbl"><thead><tr><th>文件</th><th>类型</th><th>大小</th><th>时间</th><th></th></tr></thead><tbody>' + hit.map(fileRow).join('') + '</tbody></table></div>'
        : '<div class="empty sm">没有匹配的文件</div>';
      box.innerHTML = html; return;
    }
    var dirs = (cat.dirs || []).slice().sort(), childDirs = [], files = [];
    dirs.forEach(function (d) { var i = d.lastIndexOf('/'); if (i >= 0 && d.slice(0, i) === state.cur) childDirs.push(d); });
    items.forEach(function (it) { var fullDir = cat.name + (it.dir ? '/' + it.dir : ''); if (fullDir === state.cur) files.push(it); });
    var rows = childDirs.map(function (d) {
      var n = items.filter(function (it) { var fd = cat.name + (it.dir ? '/' + it.dir : ''); return fd === d || fd.indexOf(d + '/') === 0; }).length;
      return '<tr><td><button type="button" class="btn sm ghost lib-folder-btn" data-dir="' + esc(d) + '" title="' + esc(d.split('/').pop()) + '">📁 ' + esc(d.split('/').pop()) + '</button></td><td class="tiny muted">文件夹</td><td class="num">' + n + ' 项</td><td></td><td><button type="button" class="btn sm ghost" data-rmdir="' + esc(d) + '">删除</button></td></tr>';
    }).join('');
    if (childDirs.length || files.length) {
      html = '<div class="tbl-wrap"><table class="tbl"><thead><tr><th>名称</th><th>类型</th><th>大小</th><th>时间</th><th></th></tr></thead><tbody>' + rows + files.map(function (it) {
        return '<tr><td><div class="lib-name" title="' + esc(it.name) + '">' + esc(it.name) + '</div></td><td>' + badge(it.kind) + '</td><td class="mono tiny">' + fmtSize(it.size) + '</td><td class="tiny muted">' + esc(it.date || '') + '</td>'
          + '<td><div class="row tight"><a class="btn sm" href="' + it.url + '&inline=1" target="_blank" rel="noopener">打开</a>'
          + '<a class="btn sm ghost" href="' + it.url + '">下载</a>'
          + '<button type="button" class="btn sm ghost" data-del="' + esc(it.rel) + '">删除</button></div></td></tr>';
      }).join('') + '</tbody></table></div>';
    } else { html = '<div class="empty sm">空文件夹 · 可点上方「上传到当前文件夹」</div>'; }
    box.innerHTML = html;
  }
  async function load() {
    try {
      var r = await fetch('/api/library', { cache: 'no-store' });
      data = await r.json(); loaded = true;
      if (!data || data.ok === false) throw new Error((data && data.error) || '读取失败');
    } catch (e) {
      data = { categories: [] }; loaded = true;
      var box = $('#lib-content'); if (box) box.innerHTML = '<div class="error sm">资料库读取失败：' + esc(e.message) + '</div>';
      return;
    }
    renderTabs(); renderFiles();
  }
  function applyTab(tab) { state.tab = tab; renderTabs(); applyPane(); if (tab !== 'handout' && tab !== 'algebra') { if (!loaded) load(); else renderFiles(); } }
  async function upload(files) {
    var cat = catByTab(state.tab); if (!cat) { setStatus('先切到 A / B / C 再上传', 'error'); return; }
    var sub = (state.cur && state.cur.indexOf(cat.name + '/') === 0) ? state.cur.slice(cat.name.length + 1) : '';
    for (var i = 0; i < files.length; i++) {
      var f = files[i], fd = new FormData();
      fd.append('file', f); fd.append('category', cat.name); fd.append('dir', sub);
      setStatus('正在上传 ' + f.name + '…', 'muted');
      try {
        var r = await fetch('/api/library/upload', { method: 'POST', body: fd });
        var d = await r.json().catch(function () { return {}; });
        if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
      } catch (e) { setStatus('上传失败：' + e.message, 'error'); return; }
    }
    setStatus('上传完成', 'ok'); await load();
  }
  async function del(rel) {
    if (!confirm('确定删除资料：' + rel + ' ？')) return;
    try {
      var r = await fetch('/api/library/file?path=' + encodeURIComponent(rel), { method: 'DELETE' });
      var d = await r.json().catch(function () { return {}; });
      if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
      setStatus('已删除：' + rel, 'ok'); await load();
    } catch (e) { setStatus('删除失败：' + e.message, 'error'); }
  }
  async function rmdir(path) {
    if (!confirm('确定删除文件夹：' + path + ' ？（只能删空文件夹）')) return;
    try {
      var r = await fetch('/api/library/dir?path=' + encodeURIComponent(path), { method: 'DELETE' });
      var d = await r.json().catch(function () { return {}; });
      if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
      setStatus('已删除文件夹', 'ok'); await load();
    } catch (e) { setStatus('删除失败：' + e.message, 'error'); }
  }
  async function mkdir() {
    var cat = catByTab(state.tab); if (!cat) return;
    var name = prompt('新文件夹名称（建在当前文件夹里）'); if (!name) return;
    name = name.trim().replace(/[\\/]/g, ''); if (!name) return;
    var path = state.cur + '/' + name;
    try {
      var r = await fetch('/api/library/mkdir', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path: path }) });
      var d = await r.json().catch(function () { return {}; });
      if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
      setStatus('已新建：' + name, 'ok'); await load();
    } catch (e) { setStatus('新建失败：' + e.message, 'error'); }
  }
  /* 同步位置弹层：资料库 / 提交区 指到 OneDrive 同步文件夹 */
  async function openSync() {
    var m = $('#sync-mask'); if (!m) return;
    m.hidden = false; m.classList.add('on');
    try {
      var d = await fetch('/api/settings', { cache: 'no-store' }).then(function (r) { return r.json(); });
      $('#sync-lib').value = d.library_root || '';
      $('#sync-msg').textContent = '';
    } catch (e) { $('#sync-msg').textContent = '读取设置失败：' + e.message; }
  }
  function closeSync() { var m = $('#sync-mask'); if (m) { m.classList.remove('on'); m.hidden = true; } }
  async function saveSync(reset) {
    var body = reset ? { library_root: '' } : { library_root: $('#sync-lib').value.trim() };
    try {
      var r = await fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      var d = await r.json().catch(function () { return {}; });
      if (!r.ok || !d.ok) throw new Error((d.detail && (d.detail.error || d.detail)) || d.error || ('HTTP ' + r.status));
      $('#sync-lib').value = d.library_root || '';
      $('#sync-msg').textContent = '已保存';
      await load();
      if (window.toast) window.toast('同步位置已保存', 'ok');
    } catch (e) { $('#sync-msg').textContent = '保存失败：' + e.message; }
  }
  window.LIBVIEW = {
    show: function (viewName, anchor) {
      var tab = state.tab;
      if (viewName === 'handout' || viewName === 'algebra') tab = viewName;
      else if (viewName === 'library') {
        var a = String(anchor || '');
        try { a = decodeURIComponent(a); } catch (e) { /* 保持原样 */ }
        if (!a) { tab = 'handout'; }
        else {
          var m = /^([ABC])(?:\/(.*))?$/.exec(a);
          if (m) { tab = m[1]; state.cur = ''; state.curRel = m[2] || ''; }
          else {
            var hit = cats().filter(function (c) { return c.name === a || a.indexOf(c.name + '/') === 0; })[0];
            if (hit) { tab = tabOfCat(hit); state.cur = a.indexOf(hit.name + '/') === 0 ? a : hit.name; state.curRel = ''; }
          }
        }
      }
      applyTab(tab);
    },
    activeTab: function () { return state.tab; },
    refresh: load
  };
  function init() {
    var bar = $('.lib-tabs');
    if (bar) bar.addEventListener('click', function (e) {
      var b = e.target.closest('[data-lib-tab]'); if (!b) return;
      var tab = b.getAttribute('data-lib-tab');
      var h = tab === 'handout' ? '#handout' : (tab === 'algebra' ? '#algebra' : '#library!' + tab);
      if (location.hash === h) applyTab(tab); else location.hash = h;
    });
    var s = $('#lib-search'); if (s) s.addEventListener('input', renderFiles);
    var btn = $('#lib-upload'), inp = $('#lib-file');
    if (btn && inp) { btn.addEventListener('click', function () { inp.click(); }); inp.addEventListener('change', function () { upload(inp.files); inp.value = ''; }); }
    var mk = $('#lib-mkdir'); if (mk) mk.addEventListener('click', mkdir);
    var nav = function (e) { var b = e.target.closest('[data-dir]'); if (!b) return; state.cur = b.getAttribute('data-dir'); renderFiles(); };
    var box = $('#lib-content'); if (box) box.addEventListener('click', function (e) {
      var d = e.target.closest('[data-del]'); if (d) { del(d.getAttribute('data-del')); return; }
      var rm = e.target.closest('[data-rmdir]'); if (rm) { rmdir(rm.getAttribute('data-rmdir')); return; }
      nav(e);
    });
    var tree = $('#lib-tree'); if (tree) tree.addEventListener('click', nav);
    var crumb = $('#lib-crumb'); if (crumb) crumb.addEventListener('click', nav);
    var sb = $('#lib-sync-btn'); if (sb) sb.addEventListener('click', openSync);
    var sc = $('#sync-close'); if (sc) sc.addEventListener('click', closeSync);
    var sx = $('#sync-cancel'); if (sx) sx.addEventListener('click', closeSync);
    var ss = $('#sync-save'); if (ss) ss.addEventListener('click', function () { saveSync(false); });
    var sr = $('#sync-reset'); if (sr) sr.addEventListener('click', function () { saveSync(true); });
    var sm = $('#sync-mask'); if (sm) sm.addEventListener('click', function (e) { if (e.target === sm) closeSync(); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
