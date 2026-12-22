/* app-corner.js —— 实验一：棋盘格角点识别（工具页）—— 只检出内角点 + 亚像素坐标 + 检出率 */
'use strict';
(function () {
  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function fmt(v, nd) {
    if (v === null || v === undefined || v === '') return '—';
    var n = Number(v);
    return isFinite(n) ? n.toFixed(nd == null ? 3 : nd) : String(v);
  }
  var state = { files: [], result: null, busy: false, exts: [] };

  function html() {
    return '<div class="card"><div class="card-h"><h2>棋盘格角点识别</h2>'
      + '<span class="spacer"></span></div>'
      + '<div class="card-b">'
      + '<div class="row" style="flex-wrap:wrap;align-items:center;gap:10px">'
      + '<input type="file" id="cv-files" multiple accept="">'
      + '<label class="btn sm" style="margin:0">选择文件夹<input type="file" id="cv-folder" webkitdirectory multiple style="display:none"></label>'
      + '<span class="tiny muted" id="cv-file-msg"></span></div>'
      + '<div class="grid g2 mt3">'
      + '<div class="field"><label>内角点列数 cols *</label><input class="input mono" id="cv-cols" type="number" min="2" max="40" step="1" value="4"></div>'
      + '<div class="field"><label>内角点行数 rows *</label><input class="input mono" id="cv-rows" type="number" min="2" max="40" step="1" value="3"></div>'
      + '<div class="field"><label>检测器</label><select class="select" id="cv-detector">'
      + '<option value="auto">auto</option><option value="classic">classic</option><option value="sb">sb</option></select></div>'
      + '</div>'
      + '<label class="tiny" style="display:flex;align-items:center;gap:6px;margin:8px 0">'
      + '<input type="checkbox" id="cv-clahe"> CLAHE 增强</label>'
      + '<div class="row" style="align-items:center;gap:10px;flex-wrap:wrap">'
      + '<button class="btn primary" type="button" id="cv-run">开始分析</button>'
      + '<button class="btn sm" type="button" id="cv-csv" disabled>下载 CSV</button>'
      + '<button class="btn sm" type="button" id="cv-save" disabled>保存到实验记录</button>'
      + '<span class="tiny muted" id="cv-status"></span></div>'
      + '<div id="cv-result" class="mt3"></div>'
      + '</div></div>';
  }

  function showFiles(root) {
    var msg = root.querySelector('#cv-file-msg');
    if (!msg) return;
    var n = state.files.length;
    if (!n) { msg.textContent = ''; return; }
    msg.textContent = '已选 ' + n + ' 张';
  }

  function pickFiles(root, files) {
    var list = [];
    for (var i = 0; i < files.length; i++) {
      var name = files[i].name || '';
      var ext = (name.match(/\.[^.]+$/) || [''])[0].toLowerCase();
      if (!state.exts.length || state.exts.indexOf(ext) >= 0) list.push(files[i]);
    }
    state.files = list;
    showFiles(root);
  }

  function coordsHTML(im) {
    var pts = im.corners || [];
    if (!pts.length) return '—';
    var txt = pts.map(function (p, i) { return '#' + i + ' (' + fmt(p[0], 2) + ', ' + fmt(p[1], 2) + ')'; }).join('\n');
    return '<details><summary>' + pts.length + ' 个角点</summary><pre class="mono tiny" style="white-space:pre-wrap;margin:6px 0 0">' + esc(txt) + '</pre></details>';
  }

  function renderResult(root, data) {
    var box = root.querySelector('#cv-result');
    if (!box) return;
    var imgs = data.images || [];
    var rows = imgs.map(function (im) {
      return '<tr><td>' + im.seq + '</td><td class="small">' + esc(im.name) + '</td>'
        + '<td>' + (im.ok ? '<span class="badge ok">检出</span>' : '<span class="badge danger" title="' + esc(im.error) + '">未检出</span>') + '</td>'
        + '<td>' + esc(im.method || '—') + '</td><td class="num">' + (im.corner_count || 0) + '</td>'
        + '<td class="mono tiny">' + (im.width ? (im.width + '×' + im.height) : '—') + '</td>'
        + '<td>' + coordsHTML(im) + '</td></tr>';
    }).join('');
    var ann = (data.annotated || []).map(function (a) {
      return '<figure style="margin:0"><img src="' + a.data_url + '" alt="标注图 ' + a.seq + '" style="max-width:100%;border-radius:8px">'
        + '<figcaption class="tiny muted">第 ' + a.seq + ' 张 · ' + esc(a.name) + '</figcaption></figure>';
    }).join('');
    var notes = (data.notes || []).map(function (n) { return '<p class="tiny muted">' + esc(n) + '</p>'; }).join('');
    var rate = Math.round((data.detection_rate || 0) * 1000) / 10;
    box.innerHTML = '<div class="callout"><span class="ic"></span><div><b>检出 '
      + data.detected_count + ' / ' + data.image_count + ' 张（检出率 ' + rate + '%）</b></div></div>'
      + notes
      + '<div class="tbl-wrap mt3"><table class="tbl"><thead><tr><th>#</th><th>图片</th><th>检出</th><th>检测器</th>'
      + '<th class="num">角点数</th><th>尺寸</th><th>角点像素坐标</th></tr></thead><tbody>' + rows + '</tbody></table></div>'
      + (ann ? '<div class="sec-t"><h2>标注图</h2></div><div class="grid g2">' + ann + '</div>' : '');
  }

  function downloadCsv(result) {
    var blob = new Blob(['\ufeff' + (result.csv || '')], { type: 'text/csv;charset=utf-8' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = result.csv_filename || '角点检测.csv';
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
  }

  function mergeRows(oldList, newList, key) {
    var out = (oldList || []).slice();
    (newList || []).forEach(function (row) {
      var i = -1;
      for (var j = 0; j < out.length; j++) {
        if ((out[j] && out[j][key]) === (row && row[key])) { i = j; break; }
      }
      if (i >= 0) out[i] = row; else out.push(row);
    });
    return out;
  }

  async function saveToLab(root, data) {
    var status = root.querySelector('#cv-status');
    var cols = data.params.cols, rows = data.params.rows;
    var rate = Math.round((data.detection_rate || 0) * 1000) / 10;
    var dataNew = [
      { name: '参与图片', value: String(data.image_count), unit: '张', note: '' },
      { name: '检出图片', value: String(data.detected_count), unit: '张', note: '未检出 ' + data.failed_count + ' 张' },
      { name: '内角点', value: cols + '×' + rows, unit: '个', note: '内角点，不是方格数' },
      { name: '检出率', value: rate + '%', unit: '', note: data.detected_count + '/' + data.image_count }
    ];
    var resultsNew = [
      { key: '角点检出率', value: data.detected_count + '/' + data.image_count, unit: '', verdict: data.detected_count === data.image_count ? 'pass' : 'fail', note: '全部图片检出为通过' },
      { key: '内角点数', value: String(cols * rows), unit: '个', verdict: '', note: cols + '×' + rows }
    ];
    try {
      var labs = await fetch('/api/labs', { cache: 'no-store' }).then(function (r) { return r.json(); });
      var lab = (window.HDINT && HDINT.findLab) ? HDINT.findLab(labs, 'lab1') : null;
      if (!lab) {
        var meta = { part: 'A', name: '实验一：角点识别',
          goal: '用一组棋盘格照片检出内角点（亚像素），得到每张的检出情况与角点像素坐标。',
          method: '经典 findChessboardCorners + cornerSubPix 亚像素，失败回退 SB 检测器。',
          steps: [], data: [], results: [], status: 'planned', owner: '', tags: ['lab1', '角点识别'] };
        var cr = await fetch('/api/labs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(meta) });
        if (!cr.ok) throw new Error('先建实验记录失败');
        labs = await fetch('/api/labs', { cache: 'no-store' }).then(function (r) { return r.json(); });
        lab = (window.HDINT && HDINT.findLab) ? HDINT.findLab(labs, 'lab1') : null;
      }
      if (!lab) throw new Error('找不到实验一记录');
      var payload = { part: lab.part || 'A', name: lab.name, goal: lab.goal || '', method: lab.method || '',
        steps: lab.steps || [], data: mergeRows(lab.data || [], dataNew, 'name'),
        results: mergeRows(lab.results || [], resultsNew, 'key'), status: lab.status || 'planned',
        owner: lab.owner || '', tags: lab.tags || [] };
      var res = await fetch('/api/labs/' + encodeURIComponent(lab.id), {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
      });
      if (!res.ok) throw new Error('保存失败（HTTP ' + res.status + '）');
      if (status) status.textContent = '已保存到实验一记录';
      if (window.toast) window.toast('已保存到实验一记录', 'ok');
      if (window.HDVIEW && window.HDVIEW.refresh) window.HDVIEW.refresh();
      if (window.HDVIEW && window.HDVIEW.show) {
        await window.HDVIEW.show('lab1');
        var tab = document.getElementById('lab-tab-data-lab1');
        if (tab) tab.click();
      }
    } catch (e) {
      if (status) status.textContent = '保存失败：' + (e && e.message ? e.message : e);
      if (window.toast) window.toast('保存到实验记录失败：' + (e && e.message ? e.message : e), 'err');
    }
  }

  function bind(root) {
    var fileIn = root.querySelector('#cv-files'), folderIn = root.querySelector('#cv-folder');
    if (fileIn) fileIn.addEventListener('change', function () { pickFiles(root, fileIn.files || []); });
    if (folderIn) folderIn.addEventListener('change', function () { pickFiles(root, folderIn.files || []); });
    var run = root.querySelector('#cv-run');
    if (run) run.addEventListener('click', async function () {
      if (state.busy) return;
      if (!state.files.length) { if (window.toast) window.toast('先选择棋盘格照片', 'err'); return; }
      var cols = root.querySelector('#cv-cols').value.trim();
      var rows = root.querySelector('#cv-rows').value.trim();
      if (!cols || !rows) { if (window.toast) window.toast('内角点列数和行数都要填', 'err'); return; }
      var fd = new FormData();
      state.files.forEach(function (f) { fd.append('images', f, f.name); });
      fd.append('cols', cols); fd.append('rows', rows);
      fd.append('detector', root.querySelector('#cv-detector').value);
      fd.append('use_clahe', root.querySelector('#cv-clahe').checked ? 'true' : 'false');
      state.busy = true; run.disabled = true;
      var st = root.querySelector('#cv-status'); if (st) st.textContent = '正在分析 ' + state.files.length + ' 张图片…';
      try {
        var res = await fetch('/api/corner/run', { method: 'POST', body: fd });
        var d = await res.json();
        if (!res.ok) {
          var msg = d.detail && (d.detail.error || d.detail) || ('分析失败（HTTP ' + res.status + '）');
          throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
        }
        state.result = d;
        renderResult(root, d);
        root.querySelector('#cv-csv').disabled = false;
        root.querySelector('#cv-save').disabled = false;
        if (st) st.textContent = '分析完成：检出 ' + d.detected_count + ' / ' + d.image_count + ' 张';
      } catch (e) {
        if (st) st.textContent = '分析失败：' + (e && e.message ? e.message : e);
        if (window.toast) window.toast('角点分析失败：' + (e && e.message ? e.message : e), 'err');
      } finally { state.busy = false; run.disabled = false; }
    });
    var csvBtn = root.querySelector('#cv-csv');
    if (csvBtn) csvBtn.addEventListener('click', function () { if (state.result) downloadCsv(state.result); });
    var saveBtn = root.querySelector('#cv-save');
    if (saveBtn) saveBtn.addEventListener('click', function () {
      if (!state.result) return;
      saveBtn.disabled = true;
      saveToLab(root, state.result).finally(function () { saveBtn.disabled = false; });
    });
  }

  function mount(host, expId) {
    var root = host.querySelector('#corner-box-' + expId);
    if (!root) return;
    state = { files: [], result: null, busy: false, exts: [] };
    root.innerHTML = html();
    bind(root);
    /* 支持哪些图片格式只认后端一处（corner_core.IMAGE_EXTS，经 /api/corner/health 给出） */
    fetch('/api/corner/health').then(function (r) { return r.json(); }).then(function (d) {
      state.exts = (d && d.exts) || [];
      var inp = root.querySelector('#cv-files');
      if (inp && state.exts.length) inp.setAttribute('accept', state.exts.join(','));
    }).catch(function () { });
  }

  window.CORNERVIEW = { mount: mount };
})();
