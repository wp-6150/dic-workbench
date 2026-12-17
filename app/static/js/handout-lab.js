'use strict';
/* handout.js 拆分第 5/6 片：照片分组、方案附件的加载与绑定（页面渲染在 handout-exp.js）。
   外壳仍是一个 IIFE —— 这些名字经 window.HDINT 供后面的片取回。 */
(function () {
  'use strict';
  var I = window.HDINT;
  var $ = I.$, capturesHTML = I.capturesHTML, filesHTML = I.filesHTML;

  function loadCaptures(labId, lab, host) {
    var box = $('#cap-list-' + labId, host);
    if (!box) return;
    if (!lab) { box.innerHTML = '<div class="empty sm">先建记录，再建照片文件夹</div>'; return; }
    fetch('/api/labs/' + encodeURIComponent(lab.id) + '/captures')
      .then(function (r) { return r.json(); })
      .then(function (rows) { box.innerHTML = capturesHTML(rows || []); })
      .catch(function () { box.innerHTML = '<div class="empty sm">照片分组读不出来</div>'; });
  }

  /* 打开文件夹 / 删除组用事件委托：整个页面只挂一次，列表重画不必重绑。 */
  var CAP_DELEGATED = false;
  function wireCaptureDelegation() {
    if (CAP_DELEGATED) return;
    CAP_DELEGATED = true;
    document.addEventListener('click', function (ev) {
      var t = ev.target;
      if (!t || !t.closest) return;
      var op = t.closest('[data-copen]');
      if (op) {
        var side = op.getAttribute('data-side') || 'L';
        fetch('/api/labs/captures/' + encodeURIComponent(op.getAttribute('data-copen'))
              + '/open?side=' + side, { method: 'POST' })
          .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
          .then(function (r) {
            if (r.ok) window.toast && window.toast('已打开 ' + (r.d.opened || ''), 'ok');
            else window.toast && window.toast((r.d.detail && r.d.detail.error) || '打不开', 'err');
          })
          .catch(function () { window.toast && window.toast('打开请求没送到', 'err'); });
        return;
      }
      var del = t.closest('[data-cdel]');
      if (!del) return;
      if (!window.confirm('删掉这一组的记录？\n只删库里这一条，磁盘上的照片和文件夹一个都不动。')) return;
      var wrap = del.closest('.lab-wrap');
      fetch('/api/labs/captures/' + encodeURIComponent(del.getAttribute('data-cdel')), { method: 'DELETE' })
        .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
        .then(function (r) {
          if (r.ok) {
            window.toast && window.toast('已删除这一组记录，磁盘文件没动', 'ok');
            if (wrap && I.renderLab) I.renderLab(wrap.getAttribute('data-lab'));
          } else {
            window.toast && window.toast((r.d.detail && r.d.detail.error) || '删不掉', 'err');
          }
        })
        .catch(function () { window.toast && window.toast('删除请求没送到', 'err'); });
    });
  }

  function wireCaptures(labId, lab, host) {
    loadCaptures(labId, lab, host);
    wireCaptureDelegation();
    var b = $('#cap-new-' + labId, host);
    if (!b || !lab) return;
    var msg = $('#cap-new-msg-' + labId, host);
    var val = function (id) { var e = $('#' + id + '-' + labId, host); return e ? e.value.trim() : ''; };
    b.addEventListener('click', function () {
      var bc = val('cap-bc'), br = val('cap-br'), sq = val('cap-sq');
      if (!bc || !br || !sq) {
        if (msg) msg.textContent = '三样都要填：列方向内角点 / 行方向内角点 / 方格边长 mm';
        window.toast && window.toast('棋盘格规格没填全，一张照片都还没建', 'err');
        return;
      }
      b.disabled = true;
      fetch('/api/labs/' + encodeURIComponent(lab.id) + '/captures', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ board_cols: bc, board_rows: br, square_mm: sq })
      }).then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
        .then(function (r) {
          b.disabled = false;
          if (r.ok) {
            window.toast && window.toast('已建好 ' + r.d.session + '_L / _R，两边各写了一份 board.json', 'ok');
            loadCaptures(labId, lab, host);
          } else {
            var e = (r.d.detail && r.d.detail.error) || '没建成';
            if (msg) msg.textContent = e;
            window.toast && window.toast(e, 'err');
          }
        }).catch(function (e) {
          b.disabled = false;
          window.toast && window.toast(String(e), 'err');
        });
    });
  }

  function loadFiles(lab, host, labId) {
    var box = $('#lab-file-list-' + labId, host);
    if (!box) return;
    if (!lab) { box.innerHTML = '<div class="empty sm">先建记录，再传方案</div>'; return; }
    fetch('/api/labs/' + encodeURIComponent(lab.id) + '/files')
      .then(function (r) { return r.json(); })
      .then(function (rows) { box.innerHTML = filesHTML(rows || []); })
      .catch(function () { box.innerHTML = '<div class="empty sm">方案列表读不出来</div>'; });
  }

  /* 删除方案同样只挂一次 document 委托，避免每个实验页各挂一份。 */
  var FILE_DELEGATED = false;
  function wireFileDelegation() {
    if (FILE_DELEGATED) return;
    FILE_DELEGATED = true;
    document.addEventListener('click', function (ev) {
      var del = ev.target.closest ? ev.target.closest('[data-fdel]') : null;
      if (!del) return;
      var wrap = del.closest('.lab-wrap');
      fetch('/api/lab-files/' + encodeURIComponent(del.getAttribute('data-fdel')), { method: 'DELETE' })
        .then(function (r) { return r.json(); })
        .then(function () { if (wrap && I.renderLab) I.renderLab(wrap.getAttribute('data-lab')); })
        .catch(function (e) { window.toast && window.toast(String(e), 'err'); });
    });
  }

  function wireFiles(labId, lab, host) {
    loadFiles(lab, host, labId);
    wireFileDelegation();
    var inp = $('#lab-file-in-' + labId, host);
    if (!inp || !lab) return;
    var busy = false;
    inp.addEventListener('change', function () {
      if (busy) return;
      var files = Array.prototype.slice.call(inp.files || []);
      if (!files.length) return;
      busy = true;
      inp.disabled = true;
      var msg = $('#lab-file-msg-' + labId, host);
      var i = 0;
      var next = function () {
        if (i >= files.length) {
          busy = false;
          inp.disabled = false;
          inp.value = '';
          loadFiles(lab, host, labId);
          return;
        }
        var one = files[i++];
        var body = new FormData();
        body.append('file', one);
        if (msg) msg.textContent = '上传 ' + one.name + '（' + i + '/' + files.length + '）…';
        fetch('/api/labs/' + encodeURIComponent(lab.id) + '/files', { method: 'POST', body: body })
          .then(function (r) { return r.json(); })
          .then(function (d) {
            if (msg) {
              msg.textContent = d.ok ? ('已上传 ' + d.name)
                : ((d.detail && d.detail.error) || '上传失败');
            }
            next();
          })
          .catch(function (e) {
            if (msg) msg.textContent = '上传失败：' + e;
            next();
          });
      };
      next();
    });
  }

  Object.assign(I, {
    loadCaptures: loadCaptures, wireCaptures: wireCaptures, wireCaptureDelegation: wireCaptureDelegation,
    loadFiles: loadFiles, wireFiles: wireFiles, wireFileDelegation: wireFileDelegation
  });
})();