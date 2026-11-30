  /* 标定三步（2026-11-29，决策 11）：获取相机 → 单目标定 → 双目标定。
     段落顺序由后端强制（跳步会 409），这里只负责把三步摆清楚、把结果填进去。 */
  function calibHTML(st) {
    var d = (st && st.done) || {};
    function mark(ok) { return ok ? '<span class="badge ok">已完成</span>' : '<span class="badge muted">未完成</span>'; }
    return '<div class="sec-t"><h2>标定三步</h2><span class="hint">按顺序做：后一步的输入全来自前一步</span></div>'
      + '<div class="calib3">'
      + '<div class="calib-step"><div class="hd"><b>① 获取相机</b>' + mark(d.cameras) + '</div>'
      + '<p class="tiny muted">确认左右两台相机在本机的编号与分辨率，之后机位、光圈、焦距都不再动。</p>'
      + '<div class="row"><input class="input" id="c1-l" placeholder="左相机编号" style="width:120px">'
      + '<input class="input" id="c1-r" placeholder="右相机编号" style="width:120px">'
      + '<button class="btn sm primary" id="c1-save">记录</button></div></div>'
      + '<div class="calib-step"><div class="hd"><b>② 单目标定（每台各一次）</b>'
      + '<span class="badge ' + (d.mono_L && d.mono_R ? 'ok' : 'muted') + '">L '
      + (d.mono_L ? '✓' : '—') + ' · R ' + (d.mono_R ? '✓' : '—') + '</span></div>'
      + '<p class="tiny muted">一台相机对着标定板拍十几到几十张，解出这台相机的内参与畸变；L、R 各做一次。</p>'
      + '<div class="grid2"><div><label class="tiny">左相机 L</label><br>'
      + '<input class="input" id="c2-lf" placeholder="fx" style="width:88px">'
      + '<input class="input" id="c2-lc" placeholder="cx" style="width:88px">'
      + '<input class="input" id="c2-lr" placeholder="重投影 RMS" style="width:110px">'
      + '<button class="btn sm" id="c2-save-l">记录 L</button></div>'
      + '<div><label class="tiny">右相机 R</label><br>'
      + '<input class="input" id="c2-rf" placeholder="fx" style="width:88px">'
      + '<input class="input" id="c2-rc" placeholder="cx" style="width:88px">'
      + '<input class="input" id="c2-rr" placeholder="重投影 RMS" style="width:110px">'
      + '<button class="btn sm" id="c2-save-r">记录 R</button></div></div>'
      + '<p class="tiny muted" id="c2-msg"></p></div>'
      + '<div class="calib-step"><div class="hd"><b>③ 双目标定</b>' + mark(d.stereo) + '</div>'
      + '<p class="tiny muted">两台相机同时看同一块板，用同一批板位解出右相对左的 R、t 与基线。</p>'
      + '<div class="row"><input class="input" id="c3-base" placeholder="基线 mm" style="width:110px">'
      + '<input class="input" id="c3-rms" placeholder="双目 RMS" style="width:110px">'
      + '<button class="btn sm primary" id="c3-save">记录</button></div>'
      + '<p class="tiny muted" id="c3-msg"></p></div>'
      + '</div>';
  }

  function loadCalib(labId, lab) {
    var box = document.getElementById('calib-box');
    if (!box) return;
    if (!lab) { box.innerHTML = '<div class="empty sm">先建记录，再做标定</div>'; return; }
    fetch('/api/calib/' + encodeURIComponent(lab.id)).then(function (r) { return r.json(); })
      .then(function (st) { box.innerHTML = calibHTML(st); wireCalibSteps(lab); })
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

  function wireCalibSteps(lab) {
    var v = function (id) { var e = document.getElementById(id); return e ? e.value.trim() : ''; };
    var after = function (r) {
      if (r.ok) loadCalib(null, lab);
      else window.toast && window.toast((r.d.detail && r.d.detail.error) || '没记上', 'err');
    };
    var b1 = document.getElementById('c1-save');
    if (b1) b1.addEventListener('click', function () {
      postJSON('/api/calib/' + lab.id + '/cameras',
        { cameras: [{ side: 'L', index: v('c1-l') }, { side: 'R', index: v('c1-r') }] }).then(after);
    });
    var saveMono = function (side) {
      var f = side === 'L' ? 'c2-lf' : 'c2-rf', c = side === 'L' ? 'c2-lc' : 'c2-rc', m = side === 'L' ? 'c2-lr' : 'c2-rr';
      postJSON('/api/calib/' + lab.id + '/mono', { side: side, fx: v(f), cx: v(c), rms: v(m) },
        document.getElementById('c2-msg')).then(after);
    };
    var bl = document.getElementById('c2-save-l'), br = document.getElementById('c2-save-r');
    if (bl) bl.addEventListener('click', function () { saveMono('L'); });
    if (br) br.addEventListener('click', function () { saveMono('R'); });
    var b3 = document.getElementById('c3-save');
    if (b3) b3.addEventListener('click', function () {
      postJSON('/api/calib/' + lab.id + '/stereo', { baseline_mm: v('c3-base'), rms: v('c3-rms') },
        document.getElementById('c3-msg')).then(after);
    });
  }

