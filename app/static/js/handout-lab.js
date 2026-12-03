'use strict';
/* handout.js 拆分第 5/6 片（原文件第 882–1163 行，逐字节搬过来）：实验页渲染与事件绑定。
   外壳仍是一个 IIFE —— 拆前这些名字都在同一个闭包里，拆后经 window.HDINT 一片递一片。 */
(function () {
  'use strict';
  /* 从 I 取回前面几片定义的名字（拆前它们就在同一个闭包里）。 */
  var I = window.HDINT;
  var $ = I.$, esc = I.esc, LAB_TAGS = I.LAB_TAGS, LAB_NAMES = I.LAB_NAMES,
      labRecordHTML = I.labRecordHTML, wireLabTabs = I.wireLabTabs, loadCalib = I.loadCalib, capturePanelHTML = I.capturePanelHTML,
      wireCaptureService = I.wireCaptureService, capturesHTML = I.capturesHTML, filesHTML = I.filesHTML, adminHTML = I.adminHTML;
  function renderLab(labId) {
    var host = document.querySelector('.lab-wrap[data-lab="' + labId + '"]');
    if (!host) return Promise.resolve();
    host.innerHTML = '<div class="empty sm">读取中…</div>';
    var gone = fetch('/api/labs/deleted').then(function (r) { return r.json(); })
      .catch(function () { return []; });
    return Promise.all([window.API.labs.list(), gone]).then(function (res) {
      var labs = res[0] || [];
      if (window.STATE) window.STATE.labs = labs;
      /* 在册与归档一起按优先级挑：归档那条更优先时（刚把 lab1 归档、库里还留着 lab2），
         就显示「已归档 + 恢复」，而不是让 lab2 悄悄顶上来、让用户再也点不回自己那条记录。 */
      var liveBest = pickBest(labs);
      var archBest = pickBest(res[1] || []);
      var archWins = !!archBest && (!liveBest || rankOf(archBest) < rankOf(liveBest));
      var lab = archWins ? null : liveBest;
      var arch = archWins ? archBest : null;
      /* 2026-11-30（评审 P1-6）：原来「记录 + 照片 + 方案」只是个徽标，三块内容同屏堆着，
         看着能点其实不能。改成真 Tab：role=tab / tabpanel，左右方向键可切换。 */
      host.innerHTML = adminHTML(labId, lab, arch)
        + '<div class="lab-tabs" role="tablist" aria-label="实验的三块内容">'
        + '<button type="button" role="tab" class="lab-tab on" id="lab-tab-rec-' + labId + '" data-tab="rec" aria-selected="true" tabindex="0">记录</button>'
        + '<button type="button" role="tab" class="lab-tab" id="lab-tab-shots-' + labId + '" data-tab="shots" aria-selected="false" tabindex="-1">照片</button>'
        + '<button type="button" role="tab" class="lab-tab" id="lab-tab-files-' + labId + '" data-tab="files" aria-selected="false" tabindex="-1">方案</button>'
        + '</div>'
        + '<div class="lab-pane" id="lab-pane-rec-' + labId + '" role="tabpanel" aria-labelledby="lab-tab-rec-' + labId + '">'
        + '<div id="lab-rec-' + labId + '">' + labRecordHTML(lab) + '</div>'
        + '<div id="calib-box-' + labId + '"><div class="empty sm">读取中…</div></div>'
        + '</div>'
        + '<div class="lab-pane hide" id="lab-pane-shots-' + labId + '" role="tabpanel" aria-labelledby="lab-tab-shots-' + labId + '">'
        + capturePanelHTML(lab, labId)
        + '<div class="sec-t"><h2>照片分组</h2><span class="hint">建组前先填棋盘格规格；张数按目录实时数，子文件夹里的也算</span></div>'
        + '<div class="card"><div class="card-b" id="cap-list-' + labId + '"><div class="empty sm">读取中…</div></div></div>'
        + '</div>'
        + '<div class="lab-pane hide" id="lab-pane-files-' + labId + '" role="tabpanel" aria-labelledby="lab-tab-files-' + labId + '">'
        + '<div class="sec-t"><h2>实验方案</h2><span class="hint">PDF / Word / Excel / PPT / 图片 / Markdown，单个 ≤ 50 MB</span></div>'
        + '<div class="card"><div class="card-b">'
        + '<div class="row"><input type="file" id="lab-file-in-' + labId + '" multiple'
        + ' accept=".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.png,.jpg,.jpeg,.webp,.md,.txt"'
        + (lab ? '' : ' disabled') + '><span class="tiny muted" id="lab-file-msg-' + labId + '"></span></div>'
        + '<div id="lab-file-list-' + labId + '" class="mt3"><div class="empty sm">读取中…</div></div>'
        + '</div></div>'
        + '</div>';
      /* 采集台与本页不同端口，但同一台机器：用当前访问的主机名拼，局域网打开也成立。 */
      var _box = 'http://' + location.hostname + ':8321';
      var _fr = $('#cap-frame-' + labId, host);
      var _tCap = $('#cap-tab-cap-' + labId, host), _tProc = $('#cap-tab-proc-' + labId, host);
      function _showTab(which) {
        if (_fr) _fr.src = _box + (which === 'cap' ? '/' : '/process');
        if (_tCap) _tCap.classList.toggle('primary', which === 'cap');
        if (_tProc) _tProc.classList.toggle('primary', which === 'proc');
      }
      if (_tCap) _tCap.onclick = function () { _showTab('cap'); };
      if (_tProc) _tProc.onclick = function () { _showTab('proc'); };
      _showTab('cap');                       // 默认就停在"拍照"，因为那是最常做的一步
      var _g1 = $('#cap-goto-' + labId, host);
      if (_g1) _g1.href = _box + '/';
      var _g2 = $('#cap-proc-' + labId, host);
      if (_g2) _g2.href = _box + '/process';
      loadCalib(labId, lab, host);
      wireLabAdmin(labId, lab, arch, host);
      wireLabTabs(host, labId);
      wireCaptures(labId, lab, host);
      wireFiles(labId, lab, host);
      wireCaptureService(labId, host);
    }).catch(function (e) {
      host.innerHTML = '<div class="empty sm">实验页读不出来：' + esc(e.message) + '</div>';
    });
  }

  /* 这一页只显示一条记录。优先级是硬规矩（老记录不能因为改了标签就消失）：
     tags 含 calib → tags 含 lab1 → tags 含 lab2 → 名字含「相机标定 / 实验一 / 实验二」。
     在册列表的 tags 是数组，归档列表的 tags 是 JSON 字符串，这里统一成数组。 */
  function tagList(t) {
    if (!t) return [];
    if (Array.isArray(t)) return t.map(String);
    try { return (JSON.parse(t) || []).map(String); } catch (e) { return [String(t)]; }
  }

  function rankOf(r) {
    var tags = tagList(r.tags);
    for (var i = 0; i < LAB_TAGS.length; i++) if (tags.indexOf(LAB_TAGS[i]) >= 0) return i;
    for (var j = 0; j < LAB_NAMES.length; j++) {
      if ((r.name || '').indexOf(LAB_NAMES[j]) >= 0) return j;
    }
    return LAB_TAGS.length;
  }

  function pickBest(rows) {
    var best = null;
    (rows || []).forEach(function (r) {
      if (!best || rankOf(r) < rankOf(best)) best = r;
    });
    return best;
  }

  function wireLabAdmin(labId, lab, arch, host) {
    var bNew = $('#lab-new-' + labId, host);
    if (bNew) bNew.addEventListener('click', function () {
      if (!window.openLab) { console.warn('openLab 未导出：app.js 没把 openLab 挂到 window'); return; }
      window.openLab(null, (lab && lab.part) || 'A');
      var tags = document.getElementById('f-tags');
      var name = document.getElementById('f-name');
      // 新记录一律打 calib 标签：这一页以后就靠它认自己那条记录
      if (tags) tags.value = 'calib';
      if (name && !name.value) name.value = '相机标定：';
    });
    var bEdit = $('#lab-edit-' + labId, host);
    if (bEdit) bEdit.addEventListener('click', function () {
      if (!window.openLab) { console.warn('openLab 未导出：app.js 没把 openLab 挂到 window'); return; }
      window.openLab(lab, lab.part || 'A');
    });
    var bArch = $('#lab-arch-' + labId, host);
    if (bArch) bArch.addEventListener('click', function () {
      if (!window.confirm('把「' + lab.name + '」归档？\n归档后这条实验从列表消失，但可以在本页恢复。')) return;
      fetch('/api/labs/' + encodeURIComponent(lab.id), { method: 'DELETE' })
        .then(function (r) { return r.json(); })
        .then(function () {
          window.toast && window.toast('已归档，可在本页恢复', 'ok');
          renderLab(labId);
        }).catch(function (e) { window.toast && window.toast(String(e), 'err'); });
    });
    var bRes = $('#lab-restore-' + labId, host);
    if (bRes && arch) bRes.addEventListener('click', function () {
      fetch('/api/labs/' + encodeURIComponent(arch.id) + '/restore', { method: 'POST' })
        .then(function (r) { return r.json(); })
        .then(function () {
          window.toast && window.toast('已恢复', 'ok');
          renderLab(labId);
        }).catch(function (e) { window.toast && window.toast(String(e), 'err'); });
    });
  }

  function loadCaptures(labId, lab, host) {
    var box = $('#cap-list-' + labId, host);
    if (!box) return;
    if (!lab) { box.innerHTML = '<div class="empty sm">先建记录，再建照片文件夹</div>'; return; }
    fetch('/api/labs/' + encodeURIComponent(lab.id) + '/captures')
      .then(function (r) { return r.json(); })
      .then(function (rows) { box.innerHTML = capturesHTML(rows || []); })
      .catch(function () { box.innerHTML = '<div class="empty sm">照片分组读不出来</div>'; });
  }

  /* 打开文件夹 / 删除组用事件委托：列表每次重画都不用重新绑，也不会越绑越多。
     2026-12-02：原来这两段委托写在 wireCaptures 里，每重画一次列表就多挂一份，
     点一次「打开」会真的开两个资源管理器窗口。改成整个页面只挂一次。 */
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
            if (wrap) renderLab(wrap.getAttribute('data-lab'));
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

  function wireFiles(labId, lab, host) {
    loadFiles(lab, host, labId);
    var inp = $('#lab-file-in-' + labId, host);
    if (!inp || !lab) return;
    /* 一次选择里可能有多个文件：按顺序一个个传。
       2026-11-29 实测踩过：原来只传第一个、还去重置 inp.files，结果同一个文件被传了两遍。 */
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
    document.addEventListener('click', function (ev) {
      var del = ev.target.closest ? ev.target.closest('[data-fdel]') : null;
      if (!del) return;
      fetch('/api/lab-files/' + encodeURIComponent(del.getAttribute('data-fdel')), { method: 'DELETE' })
        .then(function (r) { return r.json(); })
        .then(function () { loadFiles(lab, host, labId); })
        .catch(function (e) { window.toast && window.toast(String(e), 'err'); });
    });
  }

  /* 交出本片定义的名字。 */
  Object.assign(I, {
    renderLab: renderLab, tagList: tagList, rankOf: rankOf, pickBest: pickBest,
    wireLabAdmin: wireLabAdmin, loadCaptures: loadCaptures, CAP_DELEGATED: CAP_DELEGATED, wireCaptureDelegation: wireCaptureDelegation,
    wireCaptures: wireCaptures, loadFiles: loadFiles, wireFiles: wireFiles
  });
})();
