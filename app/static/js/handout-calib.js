'use strict';
/* handout.js 拆分第 3/6 片：标定三步（获取相机 → 单目标定 → 双目标定）的渲染与记录。
   外壳仍是一个 IIFE —— 拆前这些名字都在同一个闭包里，拆后经 window.HDINT 一片递一片。 */
(function () {
  'use strict';
  var I = window.HDINT;
  var $ = I.$;

  /* 徽标只认后端 /api/calib/{id} 的 done：done=false → 灰「未完成」；done=true → 绿「已完成」；
     上游那一段比本段更晚改过 → 黄「已失效」。 */
  function calibHTML(st, labId) {
    var d = (st && st.done) || {};
    var at = {};
    ((st && st.items) || []).forEach(function (it) {
      at[it.stage + (it.side || '')] = it.updated_at || '';
    });
    function stale(tk, ups) {
      var me = at[tk];
      if (!me) return false;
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
    var after = function (r) {
      if (r.ok) loadCalib(labId, lab, host);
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

  Object.assign(I, { calibHTML: calibHTML, loadCalib: loadCalib, postJSON: postJSON, wireCalibSteps: wireCalibSteps });
})();