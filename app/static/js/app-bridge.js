'use strict';
/* 实验五 · 挠度对比：选标定来源与试验会话 → 逐级填阶段、荷载、百分表读数 → 算相机挠度与差值、画曲线、导出 Excel。
   三角化与比较都在后端 bridge_core.py；这里只做界面、画图与下载。 */
(function () {
  var I = window.HDINT;
  var esc = I.esc;
  var KEY = 'dic.bridge.lab5.v1';
  var state = null, lastResult = null;

  function A(v) { return esc(v == null ? '' : String(v)); }
  function f(v, d) { return (v === null || v === undefined || v === '' || isNaN(v)) ? '—' : Number(v).toFixed(d); }
  function errText(j, status) {
    var d = j && j.detail;
    if (typeof d === 'string' && d) return d;
    if (d && d.error) return d.error;
    return '请求失败（HTTP ' + status + '）';
  }
  function loadState() {
    try { var j = JSON.parse(localStorage.getItem(KEY) || 'null'); return j && typeof j === 'object' ? j : null; }
    catch (e) { return null; }
  }
  function saveState() { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {} }

  function mkRows(pairs) {
    return (pairs || []).map(function (p) { return { pair: p, phase: 'load', load: '', dial: '', use: true }; });
  }

  function fixState(st, sv, cv, ml, mr) {
    var ids = {}, cids = {};
    sv.forEach(function (s) { ids[s.id] = s; });
    cv.forEach(function (c) { cids[c.id] = c; });
    var lids = {}, rids = {};
    (ml || []).forEach(function (m) { lids[m.id] = 1; });
    (mr || []).forEach(function (m) { rids[m.id] = 1; });
    if (!st || !ids[st.session]) {
      var d = { calib_session: '', session: '', in_l: '', in_r: '', bcols: 11, brows: 8, square_mm: 3, dial_kind: '0.01', dial_dir: 1, ref_pair: '', rows: [] };
      if (cv.length) d.calib_session = cv[cv.length - 1].id;
      var s0 = sv[sv.length - 1];
      if (s0) { d.session = s0.id; d.rows = mkRows(s0.pairs); d.ref_pair = s0.pairs[0] || ''; }
      return d;
    }
    if (!cids[st.calib_session]) st.calib_session = cv.length ? cv[cv.length - 1].id : '';
    st.in_l = lids[st.in_l] ? st.in_l : '';
    st.in_r = rids[st.in_r] ? st.in_r : '';
    st.bcols = parseInt(st.bcols, 10) || 11;
    st.brows = parseInt(st.brows, 10) || 8;
    st.square_mm = (st.square_mm === '' || st.square_mm == null || isNaN(st.square_mm)) ? 3 : Number(st.square_mm);
    st.dial_kind = st.dial_kind === '0.001' ? '0.001' : '0.01';
    st.dial_dir = Number(st.dial_dir) < 0 ? -1 : 1;
    var pairs = ids[st.session].pairs, have = {};
    (Array.isArray(st.rows) ? st.rows : []).forEach(function (r) { if (r && r.pair) have[r.pair] = r; });
    st.rows = pairs.map(function (p) {
      var r = have[p] || {};
      return { pair: p, phase: r.phase === 'unload' ? 'unload' : 'load',
               load: r.load == null ? '' : r.load, dial: r.dial == null ? '' : r.dial, use: r.use !== false };
    });
    if (pairs.indexOf(st.ref_pair) < 0) st.ref_pair = pairs[0] || '';
    return st;
  }

  function mount(host, expId) {
    var box = document.getElementById('bridge-box-' + expId);
    if (!box) return;
    box.innerHTML = '<div class="card"><div class="card-b"><div class="empty sm">读取照片会话…</div></div></div>';
    fetch('/api/bridge/sessions').then(function (r) { return r.json(); }).then(function (j) {
      if (!j || !j.ok) throw new Error(errText(j, 200));
      var sv = j.sessions || [], cv = j.calibs || [], ml = j.mono_left || [], mr = j.mono_right || [];
      if (!sv.length) {
        box.innerHTML = '<div class="card"><div class="card-b"><div class="empty sm">还没有左右成对的照片会话。先到采集台用左右相机成对拍照：空载拍第一对，之后每加/卸一级各拍一对。</div></div></div>';
        return;
      }
      state = fixState(loadState(), sv, cv, ml, mr);
      saveState();
      draw(box, sv, cv, ml, mr);
    }).catch(function (e) {
      box.innerHTML = '<div class="card"><div class="card-b"><div class="empty sm">读不出会话列表：' + esc(e.message || e) + '</div></div></div>';
    });
  }

  function draw(box, sv, cv, ml, mr) {
    function monoOpts(list) {
      return '<option value="">跟随标定来源</option>' + (list || []).map(function (m) {
        return '<option value="' + A(m.id) + '">' + esc(m.id) + '（fx ' + f(m.fx, 0) + '，' + m.used + ' 张，RMS ' + f(m.rms_px, 3) + ' px）</option>';
      }).join('');
    }
    var calOpts = cv.map(function (c) {
      return '<option value="' + A(c.id) + '">' + esc(c.id) + '（基线 ' + f(c.baseline_mm, 1) + ' mm，RMS ' + f(c.rms_px, 2) + ' px）</option>';
    }).join('');
    var sesOpts = sv.map(function (s) {
      return '<option value="' + A(s.id) + '">' + esc(s.id) + '（' + s.n_pairs + ' 对）</option>';
    }).join('');
    var cur = sv.filter(function (s) { return s.id === state.session; })[0] || sv[sv.length - 1];
    var refOpts = cur.pairs.map(function (p, i) {
      return '<option value="' + A(p) + '">第 ' + (i + 1) + ' 级 · ' + esc(p) + '</option>';
    }).join('');
    var step = state.dial_kind === '0.001' ? '0.001' : '0.01';
    var rowsHtml = state.rows.map(function (r, i) {
      return '<tr data-pair="' + A(r.pair) + '"><td>' + (i + 1) + '</td><td class="mono">' + esc(r.pair) + '</td>'
        + '<td><select class="input" data-r="phase" style="width:78px"><option value="load"' + (r.phase === 'load' ? ' selected' : '') + '>加载</option>'
        + '<option value="unload"' + (r.phase === 'unload' ? ' selected' : '') + '>卸载</option></select></td>'
        + '<td><input class="input" type="number" step="any" data-r="load" style="width:88px" value="' + A(r.load) + '"></td>'
        + '<td><input class="input" type="number" step="' + step + '" data-r="dial" style="width:104px" value="' + A(r.dial) + '"></td>'
        + '<td><input type="checkbox" data-r="use"' + (r.use ? ' checked' : '') + '></td></tr>';
    }).join('');
    box.innerHTML = '<div class="card"><div class="card-h"><h2>挠度对比</h2><span class="spacer"></span>'
      + '<span class="badge muted">双目标定 · 棋盘格 → 毫米</span></div><div class="card-b">'
      + (cv.length ? '' : '<p class="tiny" style="color:#b45309">还没找到可用的双目标定结果：会话目录里要有 calib/calibration.json（左右内参 + 双目外参）。先去采集台把双目标定做完。</p>')
      + '<div class="row" style="gap:12px;flex-wrap:wrap;align-items:flex-end">'
      + '<label class="field" style="min-width:260px"><span class="tiny muted">标定来源（做过双目标定的会话）</span><select class="input" data-b="calib">' + (calOpts || '<option value="">（没有）</option>') + '</select></label>'
      + '<label class="field" style="min-width:230px"><span class="tiny muted">试验会话（拍桥的那次）</span><select class="input" data-b="sess">' + sesOpts + '</select></label>'
      + '</div>'
      + '<div class="row" style="gap:12px;flex-wrap:wrap;align-items:flex-end;margin-top:8px">'
      + '<label class="field" style="min-width:300px"><span class="tiny muted">左相机内参（可选：另一次单目标定的结果）</span><select class="input" data-b="inl">' + monoOpts(ml) + '</select></label>'
      + '<label class="field" style="min-width:300px"><span class="tiny muted">右相机内参（可选：另一次单目标定的结果）</span><select class="input" data-b="inr">' + monoOpts(mr) + '</select></label>'
      + '</div>'
      + '<div class="row" style="gap:12px;flex-wrap:wrap;align-items:flex-end;margin-top:8px">'
      + '<label class="field"><span class="tiny muted">内角点列数</span><input class="input" type="number" min="2" max="40" step="1" data-b="cols" style="width:84px" value="' + A(state.bcols) + '"></label>'
      + '<label class="field"><span class="tiny muted">内角点行数</span><input class="input" type="number" min="2" max="40" step="1" data-b="rows" style="width:84px" value="' + A(state.brows) + '"></label>'
      + '<label class="field"><span class="tiny muted">每格边长 (mm)</span><input class="input" type="number" step="any" data-b="sq" style="width:90px" value="' + A(state.square_mm) + '"></label>'
      + '<label class="field"><span class="tiny muted">表型</span><select class="input" data-b="kind"><option value="0.01"' + (state.dial_kind === '0.01' ? ' selected' : '') + '>百分表（0.01 mm）</option><option value="0.001"' + (state.dial_kind === '0.001' ? ' selected' : '') + '>千分表（0.001 mm）</option></select></label>'
      + '<label class="field"><span class="tiny muted">表的方向</span><select class="input" data-b="dir"><option value="1"' + (state.dial_dir > 0 ? ' selected' : '') + '>向下挠时读数变大</option><option value="-1"' + (state.dial_dir < 0 ? ' selected' : '') + '>向下挠时读数变小</option></select></label>'
      + '<label class="field"><span class="tiny muted">0 点（空载）是哪一级</span><select class="input" data-b="ref">' + refOpts + '</select></label>'
      + '</div>'
      + '<div class="tbl-wrap" style="margin-top:10px"><table class="tbl"><thead><tr><th>级</th><th>照片</th><th>阶段</th><th class="num">荷载（可空）</th><th class="num">表读数 (mm)</th><th>用</th></tr></thead>'
      + '<tbody data-b="tbody">' + rowsHtml + '</tbody></table></div>'
      + '<p class="tiny muted" style="margin-top:6px">内角点：棋盘格里面黑白交叉的点，横着数几个、竖着数几个（不是方格数）。空载那一级的表读数也要填，它是算表位移的零点。</p>'
      + '<div class="row" style="margin-top:10px;gap:10px;align-items:center">'
      + '<button class="btn primary" data-b="run">计算对比</button>'
      + '<button class="btn" data-b="xls" disabled>导出 Excel</button>'
      + '<span class="tiny muted" data-b="msg"></span></div>'
      + '</div></div><div data-b="out"></div>';
    var q = function (sel) { return box.querySelector(sel); };
    q('[data-b="calib"]').value = state.calib_session;
    q('[data-b="sess"]').value = state.session;
    q('[data-b="inl"]').value = state.in_l;
    q('[data-b="inr"]').value = state.in_r;
    q('[data-b="ref"]').value = state.ref_pair;
    lastResult = null;
    q('[data-b="calib"]').addEventListener('change', function () { state.calib_session = this.value; saveState(); });
    q('[data-b="inl"]').addEventListener('change', function () { state.in_l = this.value; saveState(); });
    q('[data-b="inr"]').addEventListener('change', function () { state.in_r = this.value; saveState(); });
    q('[data-b="sess"]').addEventListener('change', function () {
      state.session = this.value;
      var s = sv.filter(function (x) { return x.id === state.session; })[0];
      state.rows = mkRows(s ? s.pairs : []);
      state.ref_pair = s && s.pairs[0] ? s.pairs[0] : '';
      saveState(); draw(box, sv, cv, ml, mr);
    });
    function numBind(name, key, isInt) {
      q('[data-b="' + name + '"]').addEventListener('input', function () {
        var v = isInt ? parseInt(this.value, 10) : parseFloat(this.value);
        state[key] = isNaN(v) ? '' : v; saveState();
      });
    }
    numBind('cols', 'bcols', true);
    numBind('rows', 'brows', true);
    q('[data-b="sq"]').addEventListener('input', function () { var v = parseFloat(this.value); state.square_mm = isNaN(v) ? '' : v; saveState(); });
    q('[data-b="kind"]').addEventListener('change', function () {
      state.dial_kind = this.value === '0.001' ? '0.001' : '0.01'; saveState();
      var stp = state.dial_kind === '0.001' ? '0.001' : '0.01';
      Array.prototype.forEach.call(box.querySelectorAll('[data-r="dial"]'), function (el) { el.step = stp; });
    });
    q('[data-b="dir"]').addEventListener('change', function () { state.dial_dir = Number(this.value) < 0 ? -1 : 1; saveState(); });
    q('[data-b="ref"]').addEventListener('change', function () { state.ref_pair = this.value; saveState(); });
    function syncRow(tr) {
      var i = -1;
      for (var k = 0; k < state.rows.length; k++) if (state.rows[k].pair === tr.getAttribute('data-pair')) { i = k; break; }
      if (i < 0) return;
      var r = state.rows[i];
      r.phase = tr.querySelector('[data-r="phase"]').value;
      r.load = tr.querySelector('[data-r="load"]').value;
      r.dial = tr.querySelector('[data-r="dial"]').value;
      r.use = tr.querySelector('[data-r="use"]').checked;
      saveState();
    }
    var tb = q('[data-b="tbody"]');
    var onRow = function (ev) { var tr = ev.target.closest && ev.target.closest('tr[data-pair]'); if (tr) syncRow(tr); };
    tb.addEventListener('input', onRow);
    tb.addEventListener('change', onRow);
    q('[data-b="run"]').addEventListener('click', function () { runAnalyze(box); });
    q('[data-b="xls"]').addEventListener('click', function () { exportXls(box); });
  }

  function runAnalyze(box) {
    var msg = box.querySelector('[data-b="msg"]'), btn = box.querySelector('[data-b="run"]'), xls = box.querySelector('[data-b="xls"]');
    var payload = {
      session: state.session, calib_session: state.calib_session,
      mono_left_session: state.in_l, mono_right_session: state.in_r,
      board: { cols: state.bcols, rows: state.brows, square_mm: state.square_mm },
      dial_dir: state.dial_dir, ref_pair: state.ref_pair,
      rows: state.rows.map(function (r) { return { pair: r.pair, phase: r.phase, load: r.load, dial: r.dial, use: r.use }; })
    };
    lastResult = null; xls.disabled = true; btn.disabled = true;
    msg.textContent = '计算中…（每一对照片都要检角点、三角化，第一次可能要十几秒）';
    fetch('/api/bridge/analyze', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, status: r.status, j: j }; }).catch(function () { return { ok: r.ok, status: r.status, j: null }; }); })
      .then(function (x) {
        btn.disabled = false;
        if (!x.ok) { msg.textContent = errText(x.j, x.status); return; }
        lastResult = x.j; msg.textContent = '算好了。'; xls.disabled = false;
        showResult(box, x.j);
      })
      .catch(function (e) { btn.disabled = false; msg.textContent = '出错了：' + (e.message || e); });
  }

  function showResult(box, res) {
    var out = box.querySelector('[data-b="out"]');
    var s = res.summary || {}, rows = res.stages || [];
    var step = state.dial_kind === '0.001' ? 3 : 2;
    var trs = rows.map(function (r) {
      var status = r.ok ? '<span class="badge ok">正常</span>'
        : '<span class="badge muted" title="' + A(r.why) + '">' + (r.use ? '没算成' : '没用') + '</span>';
      var load = (r.load === null || r.load === undefined) ? '—' : esc(String(r.load));
      return '<tr' + (r.use ? '' : ' style="opacity:.5"') + '><td>' + r.no + '</td><td class="mono">' + esc(r.pair) + '</td><td>' + esc(r.phase_label) + '</td>'
        + '<td class="num">' + load + '</td>'
        + '<td class="num">' + f(r.cam_down_mm, 3) + '</td>'
        + '<td class="num">' + f(r.dial_mm, step) + '</td>'
        + '<td class="num">' + f(r.dial_disp_mm, 3) + '</td>'
        + '<td class="num">' + f(r.diff_mm, 3) + '</td>'
        + '<td class="num">' + (r.rel_pct === null || r.rel_pct === undefined ? '—' : f(r.rel_pct, 2) + '%') + '</td>'
        + '<td class="num">' + f(r.cam_spread_mm, 3) + '</td>'
        + '<td class="num">' + f(r.reproj_rms_px, 2) + '</td>'
        + '<td>' + status + '</td></tr>';
    }).join('');
    var bits = ['0 点：' + esc(res.reference.pair), '参与对比 ' + s.n_compared + ' 级', '相机最大挠度 ' + f(s.max_cam_down_mm, 3) + ' mm'];
    if (res.intrinsics_note) bits.push('内参：' + esc(res.intrinsics_note));
    if (s.n_compared > 0) {
      bits.push('最大绝对差值 ' + f(s.max_abs_diff_mm, 3) + ' mm');
      bits.push('差值均方根 ' + f(s.rms_diff_mm, 3) + ' mm');
      bits.push('最大相对误差 ' + f(s.max_rel_pct, 2) + '%');
    } else {
      bits.push('表读数没填齐或只用了 0 点那一级，还没算出差值');
    }
    if (s.n_failed) bits.push('<span style="color:#b45309">' + s.n_failed + ' 级没算成（鼠标停在状态上看原因）</span>');
    var note = res.extrinsic_note ? '<p class="tiny" style="margin:0 0 8px;color:#b45309">' + esc(res.extrinsic_note) + '</p>' : '';
    out.innerHTML = '<div class="sec-t"><h2>逐级对照</h2></div>'
      + '<div class="card"><div class="card-b">' + note + '<p class="tiny" style="margin:0 0 8px">' + bits.join(' · ') + '</p>'
      + '<div class="tbl-wrap"><table class="tbl"><thead><tr><th>级</th><th>照片</th><th>阶段</th><th class="num">荷载</th>'
      + '<th class="num">相机挠度 (mm)</th><th class="num">表读数 (mm)</th><th class="num">表位移 (mm)</th><th class="num">差值 (mm)</th>'
      + '<th class="num">相对误差</th><th class="num">角点离散 (mm)</th><th class="num">重投影 (px)</th><th>状态</th></tr></thead><tbody>' + trs + '</tbody></table></div>'
      + '<p class="tiny muted" style="margin:8px 0 0">相机挠度 = 所有棋盘格角点竖向位移的平均（向下为正）；差值 = 相机挠度 − 表位移；相对误差 = |差值| ÷ |表位移| × 100%。</p>'
      + '</div></div>'
      + '<div class="sec-t"><h2>曲线</h2></div>'
      + '<div class="card"><div class="card-b">'
      + '<canvas data-b="c1" style="width:100%;height:240px;display:block"></canvas>'
      + '<p class="tiny muted" style="margin:4px 0 10px">横轴 = 上表的级序。蓝线：相机换算挠度；橙线：表位移（mm）。</p>'
      + '<canvas data-b="c2" style="width:100%;height:170px;display:block"></canvas>'
      + '<p class="tiny muted" style="margin:4px 0 0">每一级的差值（相机挠度 − 表位移，mm）。柱子在 0 线上方 = 相机比表大，下方 = 相机比表小。</p>'
      + '</div></div>';
    window.BRIDGECHART.all(out, lastResult);
  }

  function exportXls(box) {
    if (!lastResult) return;
    var msg = box.querySelector('[data-b="msg"]');
    msg.textContent = '正在生成 Excel…';
    fetch('/api/bridge/export', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(lastResult) })
      .then(function (r) {
        if (r.ok) return r.blob();
        return r.json().catch(function () { return {}; }).then(function (j) { throw new Error(errText(j, r.status)); });
      })
      .then(function (blob) {
        var a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = '挠度对比_' + (lastResult.session || '') + '.xlsx';
        document.body.appendChild(a); a.click();
        setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 800);
        msg.textContent = '已导出 Excel。';
      })
      .catch(function (e) { msg.textContent = '导出失败：' + (e.message || e); });
  }

  window.addEventListener('resize', function () {
    var out = document.querySelector('#lab-pane-tools-lab5 [data-b="out"]');
    if (out && lastResult) window.BRIDGECHART.all(out, lastResult);
  });

  window.BRIDGE = { mount: mount };
})();