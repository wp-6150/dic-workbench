'use strict';
/* 实验五 · 真值与照片的固定配对：读 /api/bridge/truth_binding 的固定配对表，选到会话就自动把表读数/阶段/标靶规格填好；
   导入 Excel 后 POST 同一接口，把「Excel 会话列 + 现存照片先后顺序」固定下来（照片跳号不影响）。 */
(function () {
  function findBinding(binding, sessionId) {
    var bs = (binding && binding.blocks) || [];
    for (var i = 0; i < bs.length; i++) {
      var e = bs[i].sessions && bs[i].sessions[sessionId];
      if (e) return { block: bs[i], entry: e };
    }
    return null;
  }
  function applyFixedBinding(binding, state) {
    if (!state) return false;
    var hit = findBinding(binding, state.session);
    if (!hit) { state.bound = ''; return false; }
    var b = hit.block || {}, e = hit.entry || {}, binds = e.bindings || [];
    var pairs = (state.rows || []).map(function (r) { return r.pair; });
    var ok = binds.length === pairs.length && binds.every(function (x, i) { return x && x.pair === pairs[i]; });
    if (!ok) { state.bound = ''; return false; }
    var old = {};
    (state.rows || []).forEach(function (r) { old[r.pair] = r; });
    state.rows = binds.map(function (x) {
      var o = old[x.pair] || {};
      return { pair: x.pair, phase: x.phase === 'unload' ? 'unload' : 'load',
               load: o.load == null ? '' : o.load, dial: String(x.dial), use: o.use !== false };
    });
    state.bcols = b.cols; state.brows = b.rows; state.square_mm = b.square_mm;
    if (!state.dial_kind) state.dial_kind = '0.01';
    if (!state.dial_dir) state.dial_dir = 1;
    if (pairs.indexOf(state.ref_pair) < 0) state.ref_pair = pairs[0] || '';
    state.bound = b.label || '固定配对';
    return true;
  }
  function bindingNote(binding, state, truthNote) {
    if (truthNote) return truthNote;
    if (state && state.bound) {
      var hit = findBinding(binding, state.session);
      var e = (hit && hit.entry) || {};
      return '已按固定配对填好真值（' + ((binding && binding.source) || '固定配对') + ' · ' + state.bound + '）：' + (e.pairs || []).join('、') + ' 依次对应第 1~' + (e.bindings || []).length + ' 级，跳号不影响。';
    }
    return '这个会话还没有固定配对：点「导入真值 Excel…」导入一次就固定下来（按会话名找列、按现存照片先后顺序对应，跳号不影响；张数和条数对不上会提示、不乱填）。';
  }
  function readB64(file, cb) {
    var rd = new FileReader();
    rd.onload = function () {
      var s = String(rd.result || ''), k = s.indexOf(',');
      cb(k >= 0 ? s.slice(k + 1) : s, file.name || '');
    };
    rd.onerror = function () { cb(null, file.name || ''); };
    rd.readAsDataURL(file);
  }
  function importTruth(input, host) {
    var file = input.files && input.files[0];
    if (!file) return;
    var box = host.box, sv = host.sv, st = host.state;
    var msg0 = box.querySelector('[data-b="truthmsg"]');
    if (msg0) msg0.textContent = '正在读 ' + file.name + '…';
    readB64(file, function (b64, name) {
      input.value = '';
      if (!b64) { if (msg0) msg0.textContent = '文件读不出来：' + name; return; }
      fetch('/api/bridge/truth', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: name, data_base64: b64 }) })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, status: r.status, j: j }; }).catch(function () { return { ok: r.ok, status: r.status, j: null }; }); })
        .then(function (x) {
          var after = function (t) { host.setNote(t); host.draw(); var el = box.querySelector('[data-b="truthmsg"]'); if (el) el.textContent = t; };
          if (!x.ok || !x.j || !x.j.ok) { after('真值表没读出来：' + host.errText(x.j, x.status)); return; }
          var j = x.j, hit = null, col = null, switched = '';
          (j.blocks || []).forEach(function (b) { if (b && b.sessions && b.sessions[st.session]) { hit = b; col = b.sessions[st.session]; } });
          if (!hit || !col) {
            (j.blocks || []).some(function (b) {
              var ks = Object.keys((b && b.sessions) || {});
              for (var i = 0; i < ks.length; i++) {
                var ss = sv.filter(function (s) { return s.id === ks[i]; })[0];
                if (ss) { switched = st.session; st.session = ks[i]; st.rows = host.mkRows(ss.pairs); st.ref_pair = ss.pairs[0] || ''; hit = b; col = b.sessions[ks[i]]; return true; }
              }
              return false;
            });
            if (!hit || !col) { after('这份 Excel 里没有能在照片库里找到的会话（当前 ' + st.session + '）。'); return; }
          }
          var svv = sv.filter(function (s) { return s.id === st.session; })[0];
          var pairs = svv ? svv.pairs : [];
          var vals = col.values || [];
          if (!vals.length) { after('Excel 里这次会话没有读数。'); return; }
          if (vals.length !== pairs.length) { after('对不上：会话 ' + st.session + ' 有 ' + pairs.length + ' 张照片，Excel 这一列有 ' + vals.length + ' 条读数，没有填。'); return; }
          st.bcols = hit.cols; st.brows = hit.rows; st.square_mm = hit.square_mm;
          if (!st.dial_kind) st.dial_kind = '0.01';
          if (!st.dial_dir) st.dial_dir = 1;
          if (pairs.indexOf(st.ref_pair) < 0) st.ref_pair = pairs[0] || '';
          var oldRows = {};
          (st.rows || []).forEach(function (r) { oldRows[r.pair] = r; });
          st.rows = pairs.map(function (p, i) {
            var o = oldRows[p] || {};
            return { pair: p, phase: col.phases[i] === 'unload' ? 'unload' : 'load',
                     load: o.load == null ? '' : o.load, dial: String(vals[i]), use: o.use !== false };
          });
          st.bound = hit.label || '固定配对';
          host.saveState();
          after('已从 ' + name + ' 填入 ' + vals.length + ' 级（' + (hit.label || '') + '：' + hit.cols + '×' + hit.rows + ' 内角点，每格 ' + hit.square_mm + ' mm），正在固定配对…');
          fetch('/api/bridge/truth_binding', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: j.name || name, blocks: j.blocks }) })
            .then(function (r) { return r.json(); })
            .then(function (b) {
              host.setBinding((b && b.ok) ? b : (host.getBinding() || { blocks: [] }));
              var t = (switched ? '原会话 ' + switched + ' 不在表里，已切到 ' + st.session + '；' : '') + '已从 ' + name + ' 填入 ' + vals.length + ' 级' + ((b && b.ok) ? '并固定配对' : '（固定配对没存成：' + host.errText(b, 200) + '）') + '（' + (hit.label || '') + '：' + hit.cols + '×' + hit.rows + ' 内角点，每格 ' + hit.square_mm + ' mm）；以后选到这次会话会自动填好';
              host.setNote(t);
              var el = box.querySelector('[data-b="truthmsg"]'); if (el) el.textContent = t;
            })
            .catch(function (e) { var el = box.querySelector('[data-b="truthmsg"]'); if (el) el.textContent = '已填入 ' + vals.length + ' 级，但固定配对没存成：' + (e.message || e); });
        })
        .catch(function (e) { var el = box.querySelector('[data-b="truthmsg"]'); if (el) el.textContent = '导入失败：' + (e.message || e); });
    });
  }
  window.BRIDGETRUTH = { findBinding: findBinding, applyFixedBinding: applyFixedBinding, bindingNote: bindingNote, importTruth: importTruth };
})();