'use strict';
/* 实验五 · 挠度对比：选标定来源与试验会话 → 逐级填阶段、荷载、百分表读数 → 算相机挠度与差值、画曲线、导出 Excel。
   三角化与比较都在后端 bridge_core.py；这里只做界面、画图与下载。 */
(function () {
  var I = window.HDINT;
  var esc = I.esc;
  var KEY = 'dic.bridge.lab5.v1';
  var state = null, lastResult = null, fixedBinding = null, truthNote = '';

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
  function saveState() { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {} markDirty(); }
  /* 表单改过之后：之前铺出来的结果就不再对应新数据了，提示一句，等用户点「计算对比」重算 */
  function markDirty() {
    if (!lastResult) return;
    var m = document.querySelector('#bridge-box-lab5 [data-b="msg"]');
    if (m) m.textContent = '表单改过了：点「计算对比」按新数据重算（下面仍是上次的结果）。';
  }
  /* 这次请求的全部输入（也用来算 sig：只要这些没变，缓存结果就仍然有效） */
  function payloadOf() {
    return {
      session: state.session, calib_session: state.calib_session,
      mono_left_session: state.in_l, mono_right_session: state.in_r,
      board: { cols: state.bcols, rows: state.brows, square_mm: state.square_mm },
      dial_dir: state.dial_dir, ref_pair: state.ref_pair,
      rows: state.rows.map(function (r) { return { pair: r.pair, phase: r.phase, load: r.load, dial: r.dial, use: r.use }; })
    };
  }
  function sigOf(p) {
    return JSON.stringify([p.session, p.calib_session, p.mono_left_session, p.mono_right_session,
      p.board.cols, p.board.rows, p.board.square_mm, p.dial_dir, p.ref_pair,
      p.rows.map(function (r) { return [r.pair, r.phase, r.load == null ? '' : String(r.load), r.dial == null ? '' : String(r.dial), r.use ? 1 : 0]; })]);
  }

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
      var s0 = sv[sv.length - 1];
      d.calib_session = (s0 && s0.stereo_assigned && cids[s0.stereo_assigned]) ? s0.stereo_assigned : (cv.length ? cv[cv.length - 1].id : '');
      if (s0) { d.session = s0.id; d.rows = mkRows(s0.pairs); d.ref_pair = s0.pairs[0] || '';
        d.in_l = lids[s0.stereo_intr_l] ? s0.stereo_intr_l : ''; d.in_r = rids[s0.stereo_intr_r] ? s0.stereo_intr_r : ''; }
      return d;
    }
    var sane = cv.filter(function (c) { return c.sane !== false; });
    if (!cids[st.calib_session] || (cids[st.calib_session] && cids[st.calib_session].sane === false)) {
      var asg = ids[st.session] && ids[st.session].stereo_assigned;
      st.calib_session = (asg && cids[asg]) ? asg : (sane.length ? sane[sane.length - 1].id : (cv.length ? cv[cv.length - 1].id : ''));
    }
    var cs0 = ids[st.session];
    st.in_l = lids[st.in_l] ? st.in_l : ((cs0 && lids[cs0.stereo_intr_l]) ? cs0.stereo_intr_l : '');
    st.in_r = rids[st.in_r] ? st.in_r : ((cs0 && rids[cs0.stereo_intr_r]) ? cs0.stereo_intr_r : '');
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
    Promise.all([
      fetch('/api/bridge/sessions').then(function (r) { return r.json(); }),
      fetch('/api/bridge/truth_binding').then(function (r) { return r.json(); }).catch(function () { return { ok: false, blocks: [] }; })
    ]).then(function (arr) {
      var j = arr[0], jb = arr[1];
      if (!j || !j.ok) throw new Error(errText(j, 200));
      fixedBinding = (jb && jb.ok) ? jb : { blocks: [] };
      var sv = j.sessions || [], cv = j.calibs || [], ml = j.mono_left || [], mr = j.mono_right || [];
      if (!sv.length) {
        box.innerHTML = '<div class="card"><div class="card-b"><div class="empty sm">还没有左右成对的照片会话。先到采集台用左右相机成对拍照：空载拍第一对，之后每加/卸一级各拍一对。</div></div></div>';
        return;
      }
      var saved = loadState();
      state = fixState(saved, sv, cv, ml, mr);
      if (!saved && !window.BRIDGETRUTH.findBinding(fixedBinding, state.session)) {
        for (var k = sv.length - 1; k >= 0; k--) if (window.BRIDGETRUTH.findBinding(fixedBinding, sv[k].id)) { state.session = sv[k].id; state.rows = mkRows(sv[k].pairs); state.ref_pair = sv[k].pairs[0] || ''; break; }
      }
      truthNote = '';
      window.BRIDGETRUTH.applyFixedBinding(fixedBinding, state);
      saveState();
      draw(box, sv, cv, ml, mr);
    }).catch(function (e) {
      box.innerHTML = '<div class="card"><div class="card-b"><div class="empty sm">读不出会话列表：' + esc(e.message || e) + '</div></div></div>';
    });
  }

  function draw(box, sv, cv, ml, mr) {
    var pane = box.closest ? box.closest('.lab-pane') : null;
    if (pane) pane.style.minWidth = '0';   /* 宽表不许把网格子项撑出屏幕；表格自己在 .tbl-wrap 里横向滚 */
    var calOpts = window.BRIDGECAL.opts(cv);
    var sesOpts = sv.slice().sort(function (a, b) { return (a.purpose === 'bridge' ? 0 : 1) - (b.purpose === 'bridge' ? 0 : 1); }).map(function (s) {
      return '<option value="' + A(s.id) + '">' + esc(s.name_display || s.id) + '（' + s.n_pairs + ' 对' + (window.BRIDGETRUTH.findBinding(fixedBinding, s.id) ? ' · 已绑真值' : '') + '）</option>';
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
    box.innerHTML = '<div class="card br-op"><div class="card-h"><span class="secn">1</span><h2>选会话、双目标定来源和棋盘格</h2><span class="spacer"></span>'
      + '<span class="badge muted">双目标定 · 棋盘格 → 毫米</span></div><div class="card-b">'
      + (cv.length ? '' : '<p class="tiny" style="color:#b45309">还没找到可用的双目标定结果：会话目录里要有 calib/calibration.json（左右内参 + 双目外参）。先去采集台把双目标定做完。</p>')
      + '<div class="br-form">'
      + '<div class="br-row">'
      + '<label class="br-f"><span>会话</span><select class="input" data-b="sess">' + sesOpts + '</select></label>'
      + '<label class="br-f"><span>双目标定来源</span><select class="input" data-b="calib">' + (calOpts || '<option value="">（没有）</option>') + '</select></label>'
      + '</div>'
      + '<div class="hint br-calib-info" data-b="calibInfo"></div>'
      + '<div class="br-row">'
      + '<label class="br-f"><span>左相机内参</span><select class="input" data-b="inl">' + window.BRIDGECAL.monoOpts(ml) + '</select></label>'
      + '<label class="br-f"><span>右相机内参</span><select class="input" data-b="inr">' + window.BRIDGECAL.monoOpts(mr) + '</select></label>'
      + '</div>'
      + '<div class="br-row">'
      + '<label class="br-f"><span>内角点列</span><input class="input" type="number" min="2" max="40" step="1" data-b="cols" value="' + A(state.bcols) + '"></label>'
      + '<label class="br-f"><span>内角点行</span><input class="input" type="number" min="2" max="40" step="1" data-b="rows" value="' + A(state.brows) + '"></label>'
      + '<label class="br-f"><span>方格边长 mm</span><input class="input" type="number" step="any" data-b="sq" value="' + A(state.square_mm) + '"></label>'
      + '<label class="br-f"><span>表型</span><select class="input" data-b="kind"><option value="0.01"' + (state.dial_kind === '0.01' ? ' selected' : '') + '>百分表 0.01 mm</option><option value="0.001"' + (state.dial_kind === '0.001' ? ' selected' : '') + '>千分表 0.001 mm</option></select></label>'
      + '<label class="br-f"><span>表的方向</span><select class="input" data-b="dir"><option value="1"' + (state.dial_dir > 0 ? ' selected' : '') + '>向下挠时读数变大</option><option value="-1"' + (state.dial_dir < 0 ? ' selected' : '') + '>向下挠时读数变小</option></select></label>'
      + '<label class="br-f"><span>0 点（空载）</span><select class="input" data-b="ref">' + refOpts + '</select></label>'
      + '</div></div>'
      + '<div class="tbl-wrap" style="margin-top:10px"><table class="tbl"><thead><tr><th>级</th><th>照片</th><th>阶段</th><th class="num">荷载（可空）</th><th class="num">表读数 (mm)</th><th>用</th></tr></thead>'
      + '<tbody data-b="tbody">' + rowsHtml + '</tbody></table></div>'
      + '<div class="row" style="margin-top:8px;gap:10px;align-items:center">'
      + '<label class="btn sm" for="bridge-truth-' + esc(box.id || 'lab5') + '">导入真值 Excel…</label>'
      + '<input type="file" id="bridge-truth-' + esc(box.id || 'lab5') + '" accept=".xlsx" data-b="truthfile" style="display:none">'
      + '<span class="tiny muted" data-b="truthmsg">' + esc(window.BRIDGETRUTH.bindingNote(fixedBinding, state, truthNote)) + '</span></div>'
      + '<p class="tiny muted" style="margin-top:6px">内角点：棋盘格里面黑白交叉的点，横着数几个、竖着数几个（不是方格数）。空载那一级的表读数也要填，它是算表位移的零点。插值统一用 LOESS 局部二次（取离待求点最近的 4 个已知点）。</p>'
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
    function calibInfo() {
      var c = cv.filter(function (x) { return x.id === state.calib_session; })[0];
      var el = q('[data-b="calibInfo"]');
      if (el) el.textContent = window.BRIDGECAL.info(c, q('[data-b="inl"]').value, q('[data-b="inr"]').value);
    }
    calibInfo();
    q('[data-b="calib"]').addEventListener('change', function () { state.calib_session = this.value; calibInfo(); saveState(); });
    q('[data-b="inl"]').addEventListener('change', function () { state.in_l = this.value; calibInfo(); saveState(); });
    q('[data-b="inr"]').addEventListener('change', function () { state.in_r = this.value; calibInfo(); saveState(); });
    q('[data-b="sess"]').addEventListener('change', function () {
      state.session = this.value;
      var s = sv.filter(function (x) { return x.id === state.session; })[0];
      if (s && s.stereo_assigned && cv.some(function (c) { return c.id === s.stereo_assigned; })) state.calib_session = s.stereo_assigned;
      if (s) {
        state.in_l = (s.stereo_intr_l && ml.some(function (m) { return m.id === s.stereo_intr_l; })) ? s.stereo_intr_l : '';
        state.in_r = (s.stereo_intr_r && mr.some(function (m) { return m.id === s.stereo_intr_r; })) ? s.stereo_intr_r : '';
      }
      state.rows = mkRows(s ? s.pairs : []);
      state.ref_pair = s && s.pairs[0] ? s.pairs[0] : '';
      truthNote = '';
      window.BRIDGETRUTH.applyFixedBinding(fixedBinding, state);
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
    q('[data-b="xls"]').addEventListener('click', function () { window.BRIDGERESULT.exportXls(box, lastResult); });
    q('[data-b="truthfile"]').addEventListener('change', function () {
      window.BRIDGETRUTH.importTruth(this, { box: box, sv: sv, state: state, mkRows: mkRows, saveState: saveState, errText: errText,
        getBinding: function () { return fixedBinding; }, setBinding: function (b) { fixedBinding = b; }, setNote: function (t) { truthNote = t; },
        draw: function () { draw(box, sv, cv, ml, mr); } });
    });
    /* 上次算过且表单没改：直接铺出上次结果 */
    restoreLast(box);
  }

  function restoreLast(box) {
    var p = payloadOf(), sig = sigOf(p);
    if (!p.session) return;
    fetch('/api/bridge/analyze', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session: p.session, sig: sig, peek: true }) })
      .then(function (r) { return r.json(); })
      .then(function (j) {
        if (!j || !j.ok || !j.cached || !j.result) return;
        if (sigOf(payloadOf()) !== sig) return;          // 等待期间表单变了：不铺旧结果
        lastResult = j.result;
        var xls = box.querySelector('[data-b="xls"]'); if (xls) xls.disabled = false;
        var msg = box.querySelector('[data-b="msg"]');
        if (msg) msg.textContent = '已恢复上次结果（保存于 ' + String(j.saved_at || '').slice(0, 16) + '），不用重新计算；改了数据再点「计算对比」。';
        window.BRIDGERESULT.show(box, j.result, { step: state.dial_kind === '0.001' ? 3 : 2 });
        scrollToResult(box);
      })
      .catch(function () {});
  }
  /* 结果恢复时「工具」页签可能还藏着（offsetParent 为空）：先记下，等切到工具页签再滚过去、按真实宽度重画曲线 */
  var pendingScroll = false;
  function scrollToResult(box) {
    var out = box.querySelector('[data-b="out"]');
    if (!out || out.offsetParent === null) { pendingScroll = true; return; }
    pendingScroll = false;
    try { out.scrollIntoView({ block: 'start' }); window.scrollBy(0, -64); } catch (e) {}
  }
  document.addEventListener('lab-tab', function (ev) {
    var host = ev.target, key = ev.detail && ev.detail.key;
    if (!host || !host.querySelector || key !== 'tools') return;
    var box = host.querySelector('#bridge-box-lab5');
    if (!box || !lastResult) return;
    var out = box.querySelector('[data-b="out"]');
    if (!out || out.offsetParent === null) return;
    window.BRIDGECHART.all(out, lastResult, { step: state.dial_kind === '0.001' ? 3 : 2 });
    if (pendingScroll) scrollToResult(box);
  });

  function runAnalyze(box) {
    var msg = box.querySelector('[data-b="msg"]'), btn = box.querySelector('[data-b="run"]'), xls = box.querySelector('[data-b="xls"]');
    var payload = payloadOf();
    payload.sig = sigOf(payload);
    lastResult = null; xls.disabled = true; btn.disabled = true;
    msg.textContent = '计算中…（每一对照片都要检角点、三角化、做 LOESS 插值；5 mm 小标靶第一次还要借外参，可能要半分钟到一分钟）';
    fetch('/api/bridge/analyze', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, status: r.status, j: j }; }).catch(function () { return { ok: r.ok, status: r.status, j: null }; }); })
      .then(function (x) {
        btn.disabled = false;
        if (!x.ok) { msg.textContent = errText(x.j, x.status); return; }
        lastResult = x.j; xls.disabled = false;
        msg.textContent = x.j.cached ? ('算好了（表单没改：直接用上次结果，保存于 ' + String(x.j.saved_at || '').slice(0, 16) + '）。') : '算好了。';
        window.BRIDGERESULT.show(box, x.j, { step: state.dial_kind === '0.001' ? 3 : 2 });
      })
      .catch(function (e) { btn.disabled = false; msg.textContent = '出错了：' + (e.message || e); });
  }

  window.addEventListener('resize', function () {
    var out = document.querySelector('#lab-pane-tools-lab5 [data-b="out"]');
    if (out && lastResult) window.BRIDGECHART.all(out, lastResult);
  });

  window.BRIDGE = { mount: mount };
})();
