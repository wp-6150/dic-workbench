'use strict';
/* 实验页：每个实验单独一个页面，页签为 方案 / 工具 / 数据 / 结论。
   加载顺序在 handout-core / calib / capture / lab 之后、handout.js 之前。 */
(function () {
  'use strict';
  var I = window.HDINT;
  var $ = I.$, esc = I.esc;
  var loadCalib = I.loadCalib, wireFiles = I.wireFiles, wireCaptures = I.wireCaptures;
  var captureToolsHTML = I.captureToolsHTML, photoGroupsHTML = I.photoGroupsHTML;
  var wireFrameTabs = I.wireFrameTabs, wireCaptureService = I.wireCaptureService;
  var reportInner = I.reportInner, fetchContent = I.fetchContent, wireContentEditors = I.wireContentEditors;
  var FILE_ACCEPT = '.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.png,.jpg,.jpeg,.webp,.md,.txt';

  var EXP = {
    lab1: {
      title: '实验一 角点识别', name: '实验一：角点识别', tagName: '角点识别',
      report: 'lab1.html', frameTab: 'cap', calib: false, corner: true,
      summary: '暂无实测数据。'
    },
    lab2: {
      title: '实验二 单目标定', name: '实验二：单目标定', tagName: '单目标定',
      report: 'lab2.html', frameTab: 'cap', calib: true, calibParams: true,
      summary: '10 mm 平板标定板：20261216T110505_R0L2（左，28 张，RMS 0.1170 px，fx 重复性 0.019%）、20261216T112158_R0L2（右，28 张，RMS 0.1216 px，fx 重复性 0.023%）；6 mm 打印板：20261202T152913_L0R2（左，0.4565 px）、20261202T152429_L0R2（右，0.5949 px）；8 mm 打印板：20261209 六个单目记录，RMS 0.2944–0.9679 px。完整表见「结论」。'
    },
    lab3: {
      title: '实验三 双目标定', name: '实验三：双目标定', tagName: '双目标定',
      report: 'lab3.html', frameTab: 'cap', calib: false, calibParams: true,
      summary: '10 mm 直接双目 20261216T113031_R0L2：28 对，RMS 0.3012 px，基线 169.570 mm；分步合成 产物/双目-…-214637：28 对，RMS 0.3010 px，基线 169.656 mm。8 mm 直接双目 20261209T120234_L0R2：25 对，RMS 1.1371 px；分步合成 产物/双目-…-214649：25 对，RMS 1.1052 px。完整对比见「结论」。'
    },
    lab4: {
      title: '实验四 轨迹追踪', name: '实验四：轨迹追踪', tagName: '轨迹追踪',
      report: 'lab4.html', frameTab: 'traj', calib: false,
      summary: '轨迹会话 20261216T115205_R0L2：18 对，追踪板 7×4·18 mm；标定来源为合成双目 184459（基线 169.544 mm，立体 RMS 0.2912 px）；18/18 对追踪成功。整体位置误差 RMS 0.356 mm / 最大 0.908 mm；全部 476 个点三维偏差 RMS 0.413 mm / 最大 0.984 mm。完整数据见「结论」。'
    },
    lab5: {
      title: '实验五 挠度对比', name: '实验五：挠度对比', tagName: '挠度对比',
      report: 'lab5.html', frameTab: 'cap', calib: false, bridge: true,
      summary: '还没有计算记录。到「工具」页选标定来源与试验会话、逐级填好表读数，点「计算对比」。'
    }
  };

  function tagsOf(l) {
    var t = l && l.tags;
    if (Array.isArray(t)) return t;
    if (typeof t === 'string') {
      try { var a = JSON.parse(t); return Array.isArray(a) ? a : [t]; } catch (e) { return [t]; }
    }
    return [];
  }

  function findLab(list, expId) {
    list = list || [];
    var byTag = list.filter(function (l) { return tagsOf(l).indexOf(expId) >= 0; });
    if (byTag.length) return byTag[0];
    var prefix = { lab1: '实验一', lab2: '实验二', lab3: '实验三', lab4: '实验四', lab5: '实验五' }[expId];
    if (prefix) {
      var byName = list.filter(function (l) { return (l.name || '').indexOf(prefix) >= 0; });
      if (byName.length) return byName[0];
    }
    if (expId === 'lab2') {
      var c = list.filter(function (l) {
        var t = tagsOf(l);
        return t.indexOf('calib') >= 0 && t.indexOf('lab3') < 0 && t.indexOf('lab4') < 0 && t.indexOf('lab5') < 0;
      });
      if (c.length) return c[0];
    }
    return null;
  }

  function stepsHTML(lab) {
    return (lab.steps || []).map(function (s, i) {
      var t = typeof s === 'string' ? s : (s.title || s['做什么'] || s.what || '');
      var how = typeof s === 'string' ? '' : (s.detail || s['怎么做'] || s.how || '');
      return '<div class="v lab-step"><span class="lab-step-n">' + (i + 1) + '</span><div class="lab-step-b"><b>' + esc(t) + '</b>'
        + (how ? '<span class="tiny muted">' + esc(how) + '</span>' : '') + '</div></div>';
    }).join('');
  }

  function planPaneHTML(expId, lab, editable) {
    var card;
    if (lab) {
      card = '<div class="card"><div class="card-b"><div class="lab-rec">'
        + '<div class="k">实验名称</div><div class="v">' + esc(lab.name) + '</div>'
        + '<div class="k">目标</div><div class="v">' + esc(lab.goal || '—') + '</div>'
        + '<div class="k">方法</div><div class="v">' + esc(lab.method || '—') + '</div>'
        + '<div class="k">流程</div><div class="v">' + (stepsHTML(lab) || '<span class="muted">待填</span>') + '</div>'
        + '</div></div></div>';
    } else {
      card = '<div class="card"><div class="card-b"><div class="empty sm">还没有记录</div></div></div>';
    }
    var files = '<div class="sec-t"><h2>方案附件</h2></div>'
      + '<div class="card"><div class="card-b">'
      + '<div class="row"><label class="btn sm">选择文件<input type="file" id="lab-file-in-' + expId + '" multiple accept="' + FILE_ACCEPT + '" style="display:none"' + (editable ? '' : ' disabled') + '></label>'
      + '<span class="tiny muted" id="lab-file-msg-' + expId + '"></span></div>'
      + '<div id="lab-file-list-' + expId + '" class="mt3"><div class="empty sm">读取中…</div></div>'
      + '</div></div>';
    return card + files;
  }

  function toolsPaneHTML(expId, meta) {
    if (meta.corner) {
      return '<div id="corner-box-' + expId + '"><div class="empty sm">读取角点工具…</div></div>';
    }
    if (expId === 'lab5') {
      return '<div id="bridge-box-lab5"><div class="empty sm">读取挠度对比工具…</div></div>'
        + '<div class="card"><div class="card-h"><h2>拍照</h2><span class="spacer"></span><span class="badge muted">采集台 · 本机 8321</span></div>'
        + '<div class="card-b"><div class="row" style="flex-wrap:wrap;align-items:center">'
        + '<a class="btn sm primary" id="lab5-open-cap" href="' + window.CAPTURE_ORIGIN + '/" target="_blank" rel="noopener">打开采集台拍照（新窗口）</a>'
        + '<span class="tiny muted">空载先拍第一对；之后每加一级、每卸一级各拍一对左右照片。拍完回到上面选这次会话。</span></div></div></div>';
    }
    var params = meta.calibParams ? '<div id="calib-params-box-' + expId + '"><div class="empty sm">读取相机参数…</div></div>' : '';
    var h = params + captureToolsHTML(expId);
    if (meta.calib) {
      return h + '<div id="calib-box-' + expId + '"><div class="empty sm">读取中…</div></div>';
    }
    var box = window.CAPTURE_ORIGIN;
    if (expId === 'lab3') {
      h += '<div class="card"><div class="card-h"><h2>双目标定工具</h2><span class="spacer"></span>'
        + '<span class="badge muted">采集台 · 数据处理</span></div><div class="card-b">'
        + '<div class="row"><a class="btn sm primary" id="lab3-open-proc" href="' + box + '/process" target="_blank" rel="noopener">打开数据处理（双目标定 / 合成双目）</a></div>'
        + '</div></div>';
    } else if (expId === 'lab4') {
      h += '<div class="card"><div class="card-h"><h2>轨迹追踪工具</h2><span class="spacer"></span>'
        + '<span class="badge muted">复用已有标定</span></div><div class="card-b">'
        + '<div class="row"><a class="btn sm primary" id="lab4-open-traj" href="' + box + '/trajectory" target="_blank" rel="noopener">打开轨迹追踪页</a></div>'
        + '</div></div>';
    }
    return h;
  }

  function dataRecordsHTML(lab) {
    var data = (lab && lab.data) || [];
    var results = (lab && lab.results) || [];
    function val(o, keys) {
      for (var i = 0; i < keys.length; i++) {
        var v = o[keys[i]];
        if (v !== undefined && v !== null && v !== '') return v;
      }
      return '';
    }
    var dh = data.map(function (d) {
      return '<tr><td>' + esc(val(d, ['name', '量名'])) + '</td><td class="num">' + esc(val(d, ['value', '值']))
        + '</td><td>' + esc(val(d, ['unit', '单位'])) + '</td><td class="dim small">' + esc(val(d, ['note', '备注'])) + '</td></tr>';
    }).join('');
    var rh = results.map(function (r) {
      var v = val(r, ['verdict', '判定']);
      var badge = (v === 'pass' || v === '通过') ? '<span class="badge ok">通过</span>'
        : ((v === 'fail' || v === '未通过') ? '<span class="badge danger">未通过</span>' : '<span class="badge muted">未判定</span>');
      return '<tr><td>' + esc(val(r, ['key', '指标'])) + '</td><td class="num">' + esc(val(r, ['value', '值']))
        + '</td><td>' + badge + '</td><td class="dim small">' + esc(val(r, ['note', '备注'])) + '</td></tr>';
    }).join('');
    return '<div class="sec-t"><h2>实验记录 · 数据</h2></div>'
      + (dh ? '<div class="tbl-wrap"><table class="tbl"><thead><tr><th>名称</th><th class="num">值</th><th>单位</th><th>备注</th></tr></thead><tbody>' + dh + '</tbody></table></div>'
        : '<div class="card"><div class="card-b"><div class="empty sm">还没有数据 · 点右上角「编辑」添加</div></div></div>')
      + '<div class="sec-t"><h2>实验记录 · 结果与判定</h2></div>'
      + (rh ? '<div class="tbl-wrap"><table class="tbl"><thead><tr><th>指标</th><th class="num">值</th><th>判定</th><th>备注</th></tr></thead><tbody>' + rh + '</tbody></table></div>'
        : '<div class="card"><div class="card-b"><div class="empty sm">还没有结果 · 点右上角「编辑」添加</div></div></div>');
  }

  function dataPaneHTML(expId, meta, lab, content) {
    var hm = (content && content.summary) ? content.summary : ('<p>' + esc(meta.summary) + '</p>');
    var summary = '<div class="card"><div class="card-h"><h2>真实数据摘要</h2><span class="spacer"></span>'
      + '<span class="badge muted">工作台记录</span>'
      + '<button class="btn sm" id="summary-edit-' + expId + '">编辑摘要</button>'
      + '<button class="btn sm ghost" id="summary-cancel-' + expId + '" hidden>取消</button>'
      + '<button class="btn sm ghost" id="summary-reset-' + expId + '"' + (content && content.summaryCustom ? '' : ' disabled') + '>恢复默认</button></div>'
      + '<div class="card-b"><div class="exp-summary" id="summary-body-' + expId + '">' + hm + '</div></div></div>';
    return summary + dataRecordsHTML(lab) + (expId === 'lab1' ? '' : photoGroupsHTML(expId, lab));
  }

  function conclusionPaneHTML(expId, content) {
    var body = (content && content.report) ? reportInner(content.report) : '';
    return '<div class="row tight" style="justify-content:flex-end;margin:0 0 8px">'
      + '<button class="btn sm" id="report-edit-' + expId + '">编辑结论</button>'
      + '<button class="btn sm ghost" id="report-cancel-' + expId + '" hidden>取消</button>'
      + '<button class="btn sm ghost" id="report-reset-' + expId + '"' + (content && content.reportCustom ? '' : ' disabled') + '>恢复默认</button></div>'
      + '<div class="exp-report" id="report-body-' + expId + '">' + (body || '<div class="empty sm">报告读不出来</div>') + '</div>';
  }

  function headHTML(expId, meta, rec, isArch) {
    var badge = rec
      ? (isArch ? '<span class="badge warn">已归档</span>' : '<span class="badge muted">已建记录</span>')
      : '<span class="badge warn">还没建记录</span>';
    var actions;
    if (isArch && rec) actions = '<button class="btn sm primary" id="lab-restore-' + expId + '">恢复这条实验</button>';
    else if (rec) actions = '<button class="btn sm" id="lab-edit-' + expId + '">编辑</button>'
      + '<button class="btn sm ghost" id="lab-arch-' + expId + '">删除</button>';
    else actions = '<button class="btn sm primary" id="lab-new-' + expId + '">＋ 新建实验</button>';
    return '<div class="lab-head"><h2>' + esc(meta.title) + '</h2>' + badge
      + '<span class="spacer"></span><div class="row tight">' + actions + '</div></div>';
  }

  function tabsHTML(expId) {
    function tab(key, label, on) {
      return '<button type="button" role="tab" class="lab-tab' + (on ? ' on' : '') + '" id="lab-tab-' + key + '-' + expId + '"'
        + ' data-tab="' + key + '" aria-selected="' + (on ? 'true' : 'false') + '" tabindex="' + (on ? '0' : '-1') + '">' + label + '</button>';
    }
    return '<div class="lab-tabs" role="tablist" aria-label="实验内容">'
      + tab('plan', '方案', true) + tab('tools', '工具', false)
      + tab('data', '数据', false) + tab('conclusion', '结论', false) + '</div>';
  }

  function wireExpTabs(host, expId) {
    var bar = $('.lab-tabs', host);
    if (!bar || bar.dataset.wired) return;
    bar.dataset.wired = '1';
    var tabs = Array.prototype.slice.call(bar.querySelectorAll('[data-tab]'));
    var keys = tabs.map(function (t) { return t.getAttribute('data-tab'); });
    function show(key) {
      tabs.forEach(function (t) {
        var on = t.getAttribute('data-tab') === key;
        t.classList.toggle('on', on);
        t.setAttribute('aria-selected', on ? 'true' : 'false');
        t.setAttribute('tabindex', on ? '0' : '-1');
      });
      keys.forEach(function (k) {
        var p = $('#lab-pane-' + k + '-' + expId, host);
        if (p) p.classList.toggle('hide', k !== key);
      });
      /* 告诉页签里的工具「自己被切到了」：实验五结果在页签还被藏着时恢复的，切过来要按当前宽度重画曲线 */
      try { host.dispatchEvent(new CustomEvent('lab-tab', { detail: { key: key } })); } catch (e) {}
    }
    tabs.forEach(function (t, i) {
      t.addEventListener('click', function () { show(t.getAttribute('data-tab')); });
      t.addEventListener('keydown', function (ev) {
        var d = ev.key === 'ArrowRight' ? 1 : (ev.key === 'ArrowLeft' ? -1 : 0);
        if (!d) return;
        ev.preventDefault();
        var n = tabs[(i + d + tabs.length) % tabs.length];
        show(n.getAttribute('data-tab'));
        n.focus();
      });
    });
    return show;
  }

  function wireExpAdmin(expId, meta, rec, isArch, host) {
    var bEdit = $('#lab-edit-' + expId, host);
    if (bEdit && rec && !isArch) bEdit.addEventListener('click', function () {
      if (window.openLab) window.openLab(rec, rec.part || 'A');
    });
    var bNew = $('#lab-new-' + expId, host);
    if (bNew) bNew.addEventListener('click', function () {
      if (!window.openLab) return;
      window.openLab(null, 'A');
      var tags = document.getElementById('f-tags'); if (tags) tags.value = expId + ', ' + meta.tagName;
      var name = document.getElementById('f-name'); if (name && !name.value) name.value = meta.name;
    });
    var bArch = $('#lab-arch-' + expId, host);
    if (bArch && rec && !isArch) bArch.addEventListener('click', function () {
      if (!window.confirm('把「' + rec.name + '」归档？\n归档后这条实验从列表消失，但可以在本页恢复。')) return;
      fetch('/api/labs/' + encodeURIComponent(rec.id), { method: 'DELETE' })
        .then(function (r) { return r.json(); })
        .then(function () { window.toast && window.toast('已归档，可在本页恢复', 'ok'); renderLab(expId); })
        .catch(function (e) { window.toast && window.toast(String(e), 'err'); });
    });
    var bRes = $('#lab-restore-' + expId, host);
    if (bRes && rec && isArch) bRes.addEventListener('click', function () {
      fetch('/api/labs/' + encodeURIComponent(rec.id) + '/restore', { method: 'POST' })
        .then(function (r) { return r.json(); })
        .then(function () { window.toast && window.toast('已恢复', 'ok'); renderLab(expId); })
        .catch(function (e) { window.toast && window.toast(String(e), 'err'); });
    });
  }

  function renderLab(expId) {
    var meta = EXP[expId];
    var host = document.querySelector('.lab-wrap[data-lab="' + expId + '"]');
    if (!host || !meta) return Promise.resolve();
    var prevTabEl = host.querySelector('.lab-tabs .lab-tab.on');
    var activeTab = prevTabEl ? prevTabEl.getAttribute('data-tab') : 'plan';
    host.innerHTML = '<div class="empty sm">读取中…</div>';
    var pLabs = window.API && window.API.labs ? window.API.labs.list()
      : fetch('/api/labs').then(function (r) { return r.json(); });
    var pDel = fetch('/api/labs/deleted').then(function (r) { return r.json(); }).catch(function () { return []; });
    var pContent = fetchContent(expId, meta);
    return Promise.all([pLabs.catch(function () { return []; }), pDel, pContent]).then(function (res) {
      var live = findLab(res[0], expId);
      var arch = findLab(res[1], expId);
      var isArch = !live && !!arch;
      var rec = live || arch || null;
      var lab = live || null;        // 只有未归档的记录才去调照片/方案/标定接口
      var content = res[2] || { summary: '', report: '', summaryCustom: false, reportCustom: false };
      host.innerHTML = headHTML(expId, meta, rec, isArch)
        + tabsHTML(expId)
        + '<div class="lab-pane" id="lab-pane-plan-' + expId + '">' + planPaneHTML(expId, rec, lab) + '</div>'
        + '<div class="lab-pane hide" id="lab-pane-tools-' + expId + '">' + toolsPaneHTML(expId, meta) + '</div>'
        + '<div class="lab-pane hide" id="lab-pane-data-' + expId + '">' + dataPaneHTML(expId, meta, lab, content) + '</div>'
        + '<div class="lab-pane hide" id="lab-pane-conclusion-' + expId + '">' + conclusionPaneHTML(expId, content) + '</div>';
      var showTab = wireExpTabs(host, expId);
      if (showTab && activeTab && activeTab !== 'plan') showTab(activeTab);
      wireExpAdmin(expId, meta, rec, isArch, host);
      wireFiles(expId, lab, host);
      wireCaptures(expId, lab, host);
      if (meta.calib) {
        if (lab) loadCalib(expId, lab, host);
        else { var cb = $('#calib-box-' + expId, host); if (cb) cb.innerHTML = '<div class="empty sm">先建记录，再做标定</div>'; }
      }
      if (meta.corner && window.CORNERVIEW) window.CORNERVIEW.mount(host, expId, lab);
      if (meta.calibParams && window.CALIBPARAMS) window.CALIBPARAMS.mount(host, expId);
      if (meta.bridge && window.BRIDGE) window.BRIDGE.mount(host, expId, lab);
      wireContentEditors(expId, meta, content, host);
      if (!meta.corner) {
        wireFrameTabs(host, expId, meta.frameTab);
        wireCaptureService(expId, host);
      }
    }).catch(function (e) {
      host.innerHTML = '<div class="empty sm">实验页读不出来：' + esc(e.message || e) + '</div>';
    });
  }

  Object.assign(I, { renderLab: renderLab, EXP: EXP, findLab: findLab });
})();
