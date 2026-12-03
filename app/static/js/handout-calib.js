'use strict';
/* handout.js 拆分第 3/6 片（原文件第 482–694 行，逐字节搬过来）：标定页结构：相机、单目标定、双目标定三步。
   外壳仍是一个 IIFE —— 拆前这些名字都在同一个闭包里，拆后经 window.HDINT 一片递一片。 */
(function () {
  'use strict';
  /* 从 I 取回前面几片定义的名字（拆前它们就在同一个闭包里）。 */
  var I = window.HDINT;
  var $ = I.$, esc = I.esc;
  /* ---------------- 实验页（2026-11-29 重做：手动拍照 + 方案上传 + 归档删除） ----------------
     规则见 docs/decisions-ux-editing.md 第 10–15 条：手动单张拍、张数不固定、
     程序只建空文件夹、删除进归档、方案挂在本实验页。 */
  /* 2026-12-02 合并：原来「实验一 / 实验二」是两个入口，却渲染同一套「标定三步」，
     同一块界面出现两遍、id 还得靠后缀区分。现在只剩一页 —— 相机标定。 */
  var LAB_TITLE = { calib: '相机标定' };
  /* 老记录靠 tags 认：先认新标签 calib，没有再退回 lab1，最后退回 lab2；
     名字兜底同一个顺序（早期记录可能 tags 没写）。 */
  var LAB_TAGS = ['calib', 'lab1', 'lab2'];
  var LAB_NAMES = ['相机标定', '实验一', '实验二'];

  function labRecordHTML(lab) {
    if (!lab) {
      return '<div class="card"><div class="card-b"><div class="empty sm">'
        + '这条实验还没有记录 —— 点右上角「＋ 新建实验」，名字与标签会自动带上。</div></div></div>';
    }
    var steps = (lab.steps || []).map(function (s, i) {
      var t = typeof s === 'string' ? s : (s['做什么'] || s.what || '');
      var how = typeof s === 'string' ? '' : (s['怎么做'] || s.how || '');
      return '<div class="v">' + (i + 1) + '. ' + esc(t)
        + (how ? '<br><span class="tiny muted">' + esc(how) + '</span>' : '') + '</div>';
    }).join('');
    var data = (lab.data || []).map(function (d) {
      return '<div class="v">' + esc(d['量名'] || d.name || '') + ' = ' + esc(d['值'] || d.value || '')
        + ' ' + esc(d['单位'] || d.unit || '') + '</div>';
    }).join('');
    var res = (lab.results || []).map(function (r) {
      return '<div class="v">' + esc(r['指标'] || r.name || '') + ' = ' + esc(r['值'] || r.value || '')
        + ' <span class="badge ' + (r['判定'] === '通过' ? 'ok' : 'muted') + '">'
        + esc(r['判定'] || r.verdict || '') + '</span></div>';
    }).join('');
    return '<div class="card"><div class="card-b"><div class="lab-rec">'
      + '<div class="k">实验名称</div><div class="v">' + esc(lab.name) + '</div>'
      + '<div class="k">目标</div><div class="v">' + esc(lab.goal || '—') + '</div>'
      + '<div class="k">方法</div><div class="v">' + esc(lab.method || '—') + '</div>'
      + '<div class="k">流程</div><div class="v">' + (steps || '<span class="muted">待填</span>') + '</div>'
      + '<div class="k">实验数据</div><div class="v">' + (data || '<span class="muted">还没有数据：点右上角「编辑」，用「＋ 加一条」填量名 / 数值 / 单位</span>') + '</div>'
      + '<div class="k">结果与判定</div><div class="v">' + (res || '<span class="muted">还没有结果：点右上角「编辑」，用「＋ 加一条」填指标与判定</span>') + '</div>'
      + '</div></div></div>';
  }

  /* 标定三步（2026-11-29，决策 11）：获取相机 → 单目标定 → 双目标定。
     段落顺序由后端强制（跳步会 409），这里只负责把三步摆清楚、把结果填进去。
     模板 id 仍带 labId 后缀：合并成一个入口后它恒为 'calib'，但查询一律走容器作用域，
     不再依赖 document.getElementById 命中唯一节点这套巧合。 */
  /* 徽标只认后端 /api/calib/{id} 的 done（2026-12-02 修「一直绿」）：
     done=false → 灰「未完成」（绝不出绿）；done=true → 绿「已完成」；
     上游那一段比本段更晚改过 → 黄「已失效」（参数被改过，这一步得重做）。
     「上游更晚」用同一次响应里 items 的 updated_at 比大小，不另算一份规则。 */
  function calibHTML(st, labId) {
    var d = (st && st.done) || {};
    var at = {};
    ((st && st.items) || []).forEach(function (it) {
      at[it.stage + (it.side || '')] = it.updated_at || '';
    });
    function stale(tk, ups) {
      var me = at[tk];
      if (!me) return false;
      // 上游那段不存在了（被清掉）或者比本段更晚改过 —— 两种都算本段的输入已过期
      return ups.some(function (k) { var u = at[k]; return !u || u > me; });
    }
    function mark(key, tk, ups, side) {
      var label = side ? side + ' ' : '';
      if (!d[key]) return '<span class="badge muted">' + label + '未完成</span>';
      if (stale(tk, ups)) {
        return '<span class="badge warn" title="上游那一段改过，这一步的输入已经过期">'
          + label + '已失效</span>';
      }
      return '<span class="badge ok">' + label + '已完成</span>';
    }
    function clearBtn(id, off) {
      return '<button class="btn sm ghost" id="' + id + '-' + labId + '"' + (off ? ' disabled' : '')
        + '>清除本步</button>';
    }
    return '<div class="sec-t"><h2>标定三步</h2><span class="hint">按顺序做：后一步的输入全来自前一步</span></div>'
      + '<div class="calib3">'
      + '<div class="calib-step"><div class="hd"><b>① 获取相机</b>' + mark('cameras', 'cameras', []) + '</div>'
      + '<p class="tiny muted">确认左右两台相机在本机的编号与分辨率，之后机位、光圈、焦距都不再动。</p>'
      + '<div class="row"><input class="input" id="c1-l-' + labId + '" placeholder="左相机编号" style="width:120px">'
      + '<input class="input" id="c1-r-' + labId + '" placeholder="右相机编号" style="width:120px">'
      + '<button class="btn sm primary" id="c1-save-' + labId + '">记录</button>'
      + clearBtn('c1-clear', !d.cameras) + '</div></div>'
      + '<div class="calib-step"><div class="hd"><b>② 单目标定（每台各一次）</b>'
      + mark('mono_L', 'monoL', ['cameras'], 'L') + mark('mono_R', 'monoR', ['cameras'], 'R') + '</div>'
      + '<p class="tiny muted">一台相机对着标定板拍十几到几十张，解出这台相机的内参与畸变；L、R 各做一次。</p>'
      + '<div class="grid2"><div><label class="tiny">左相机 L</label><br>'
      + '<input class="input" id="c2-lf-' + labId + '" placeholder="fx" style="width:88px">'
      + '<input class="input" id="c2-lc-' + labId + '" placeholder="cx" style="width:88px">'
      + '<input class="input" id="c2-lr-' + labId + '" placeholder="重投影 RMS" style="width:110px">'
      + '<button class="btn sm" id="c2-save-l-' + labId + '">记录 L</button>'
      + clearBtn('c2-clear-l', !d.mono_L) + '</div>'
      + '<div><label class="tiny">右相机 R</label><br>'
      + '<input class="input" id="c2-rf-' + labId + '" placeholder="fx" style="width:88px">'
      + '<input class="input" id="c2-rc-' + labId + '" placeholder="cx" style="width:88px">'
      + '<input class="input" id="c2-rr-' + labId + '" placeholder="重投影 RMS" style="width:110px">'
      + '<button class="btn sm" id="c2-save-r-' + labId + '">记录 R</button>'
      + clearBtn('c2-clear-r', !d.mono_R) + '</div></div>'
      + '<p class="tiny muted" id="c2-msg-' + labId + '"></p></div>'
      + '<div class="calib-step"><div class="hd"><b>③ 双目标定</b>'
      + mark('stereo', 'stereo', ['cameras', 'monoL', 'monoR']) + '</div>'
      + '<p class="tiny muted">两台相机同时看同一块板，用同一批板位解出右相对左的 R、t 与基线。</p>'
      + '<div class="row"><input class="input" id="c3-base-' + labId + '" placeholder="基线 mm" style="width:110px">'
      + '<input class="input" id="c3-rms-' + labId + '" placeholder="双目 RMS" style="width:110px">'
      + '<button class="btn sm primary" id="c3-save-' + labId + '">记录</button>'
      + clearBtn('c3-clear', !d.stereo) + '</div>'
      + '<p class="tiny muted" id="c3-msg-' + labId + '"></p></div>'
      + '</div>';
  }

  /* 2026-12-01（修 bug 2a）：实验一/二的 DOM 同时存在时，document 级查找永远命中
     排在前面的实验一 —— 实验二的每个按钮都挂到了别人的节点上。这一层函数一律接收
     host（.lab-wrap[data-lab]），查询只在本视图容器里做。 */
  function wireLabTabs(host, labId) {
    var bar = $('.lab-tabs', host);
    if (!bar || bar.dataset.wired) return;
    bar.dataset.wired = '1';
    var tabs = Array.prototype.slice.call(bar.querySelectorAll('[data-tab]'));
    function show(key) {
      tabs.forEach(function (t) {
        var on = t.getAttribute('data-tab') === key;
        t.classList.toggle('on', on);
        t.setAttribute('aria-selected', on ? 'true' : 'false');
        t.setAttribute('tabindex', on ? '0' : '-1');
      });
      ['rec', 'shots', 'files'].forEach(function (k) {
        var p = $('#lab-pane-' + k + '-' + labId, host);
        if (p) p.classList.toggle('hide', k !== key);
      });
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
  }

  function loadCalib(labId, lab, host) {
    var box = $('#calib-box-' + labId, host);
    if (!box) return;
    if (!lab) { box.innerHTML = '<div class="empty sm">先建记录，再做标定</div>'; return; }
    fetch('/api/calib/' + encodeURIComponent(lab.id)).then(function (r) { return r.json(); })
      .then(function (st) { box.innerHTML = calibHTML(st, labId); wireCalibSteps(lab, host, labId); })
      .catch(function () { box.innerHTML = '<div class="empty sm">标定状态读不出来</div>'; });
  }

  function postJSON(url, body, msgEl) {
    return fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
      .then(function (res) {
        if (msgEl) msgEl.textContent = res.ok ? '已记录' : ((res.d.detail && res.d.detail.error) || '没记上');
        return res;
      });
  }

  function wireCalibSteps(lab, host, labId) {
    var v = function (id) { var e = $('#' + id + '-' + labId, host); return e ? e.value.trim() : ''; };
    /* 记录/撤销之后一律只重画这一块（loadCalib 重新拉 /api/calib），不整页重载：
       整页重载会把用户停在别的 Tab 上、把输入框清空。 */
    var after = function (r) {
      if (r.ok) loadCalib(labId, lab, host);   // 刷新也得带 labId，否则查不到 #calib-box-<labId>
      else window.toast && window.toast((r.d.detail && r.d.detail.error) || '没记上', 'err');
    };
    var STAGE_CN = { cameras: '① 获取相机', stereo: '③ 双目标定' };
    var clearStage = function (stage, side) {
      var what = STAGE_CN[stage] || ('② 单目标定 ' + side);
      if (!window.confirm('清除' + what + '的记录？\n只删这一段，别的段不动；清完要重新做这一步。')) return;
      fetch('/api/calib/' + encodeURIComponent(lab.id) + '/stage/' + stage
            + (side ? '?side=' + side : ''), { method: 'DELETE' })
        .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
        .then(function (r) {
          if (r.ok) {
            window.toast && window.toast('已清除' + what + '的记录', 'ok');
            loadCalib(labId, lab, host);
          } else {
            window.toast && window.toast((r.d.detail && r.d.detail.error) || '没清掉', 'err');
          }
        })
        .catch(function () { window.toast && window.toast('清除请求没送到 —— 刷新一次页面再试', 'err'); });
    };
    var b1 = $('#c1-save-' + labId, host);
    if (b1) b1.addEventListener('click', function () {
      postJSON('/api/calib/' + lab.id + '/cameras',
        { cameras: [{ side: 'L', index: v('c1-l') }, { side: 'R', index: v('c1-r') }] }).then(after);
    });
    var saveMono = function (side) {
      var f = side === 'L' ? 'c2-lf' : 'c2-rf', c = side === 'L' ? 'c2-lc' : 'c2-rc', m = side === 'L' ? 'c2-lr' : 'c2-rr';
      postJSON('/api/calib/' + lab.id + '/mono', { side: side, fx: v(f), cx: v(c), rms: v(m) },
        $('#c2-msg-' + labId, host)).then(after);
    };
    var bl = $('#c2-save-l-' + labId, host), br = $('#c2-save-r-' + labId, host);
    if (bl) bl.addEventListener('click', function () { saveMono('L'); });
    if (br) br.addEventListener('click', function () { saveMono('R'); });
    var b3 = $('#c3-save-' + labId, host);
    if (b3) b3.addEventListener('click', function () {
      postJSON('/api/calib/' + lab.id + '/stereo', { baseline_mm: v('c3-base'), rms: v('c3-rms') },
        $('#c3-msg-' + labId, host)).then(after);
    });
    var b1c = $('#c1-clear-' + labId, host);
    if (b1c) b1c.addEventListener('click', function () { clearStage('cameras', ''); });
    var b2c = $('#c2-clear-l-' + labId, host);
    if (b2c) b2c.addEventListener('click', function () { clearStage('mono', 'L'); });
    var b2d = $('#c2-clear-r-' + labId, host);
    if (b2d) b2d.addEventListener('click', function () { clearStage('mono', 'R'); });
    var b3c = $('#c3-clear-' + labId, host);
    if (b3c) b3c.addEventListener('click', function () { clearStage('stereo', ''); });
  }

  /* 交出本片定义的名字。 */
  Object.assign(I, {
    LAB_TITLE: LAB_TITLE, LAB_TAGS: LAB_TAGS, LAB_NAMES: LAB_NAMES, labRecordHTML: labRecordHTML,
    calibHTML: calibHTML, wireLabTabs: wireLabTabs, loadCalib: loadCalib, postJSON: postJSON,
    wireCalibSteps: wireCalibSteps
  });
})();
