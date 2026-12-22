/* app-calib-params.js —— 实验二/三共用：相机参数（保存到项目数据，不写浏览器） */
'use strict';
(function () {
  var PRESETS = [
    ['2/3" · 8.8×6.6 mm', 8.8, 6.6], ['1/2" · 6.4×4.8 mm', 6.4, 4.8],
    ['1/3" · 4.8×3.6 mm', 4.8, 3.6], ['1/4" · 3.2×2.4 mm', 3.2, 2.4],
    ['1/0.98" · 12.8×9.6 mm（手机近似）', 12.8, 9.6], ['1/1.28" · 10×7.5 mm（手机近似）', 10, 7.5],
    ['1/1.4" · 9×6.75 mm（手机近似）', 9, 6.75], ['1/1.56" · 8×6 mm（手机近似）', 8, 6],
    ['1/1.55" · 8×6 mm（手机近似）', 8, 6], ['1/2" · 6.4×4.8 mm（手机近似）', 6.4, 4.8],
    ['自定义', 0, 0]
  ];
  var FIELDS = [
    ['camera_no', '相机编号', '例如 0'], ['aperture', '光圈', '例如 F2.8'],
    ['focal_mm', '焦距（mm）', '例如 25'], ['pixels_mp', '像素数（万像素）', '例如 500'],
    ['width_px', '分辨率宽（px）', '例如 2592'], ['height_px', '分辨率高（px）', '例如 1944']
  ];
  var LABELS = { left: '左相机 L', right: '右相机 R' };
  function attr(s) { return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;'); }

  function sideHTML(side) {
    var opts = PRESETS.map(function (p) {
      return '<option value="' + attr(p[0]) + '" data-w="' + attr(p[1]) + '" data-h="' + attr(p[2]) + '">' + attr(p[0]) + '</option>';
    }).join('');
    var fields = FIELDS.map(function (f) {
      return '<div class="field"><label>' + f[1] + '</label><input class="input" data-side="' + side
        + '" data-k="' + f[0] + '" value="" placeholder="' + attr(f[2]) + '"></div>';
    }).join('');
    return '<div class="card" style="margin:0"><div class="card-b"><h3 style="margin:0 0 10px">' + LABELS[side]
      + '</h3><div class="grid2">' + fields
      + '<div class="field"><label>传感器靶面</label><select class="select" data-side="' + side
      + '" data-k="sensor_label">' + opts + '</select></div>'
      + '<div class="field"><label>靶面宽（mm）</label><input class="input" data-side="' + side
      + '" data-k="sensor_w_mm" value=""></div>'
      + '<div class="field"><label>靶面高（mm）</label><input class="input" data-side="' + side
      + '" data-k="sensor_h_mm" value=""></div>'
      + '<div class="field"><label>像元大小（自动计算）</label><input class="input" data-side="' + side
      + '" data-k="pixel_um" value="" readonly></div>'
      + '</div></div></div>';
  }

  function html() {
    return '<div class="card"><div class="card-h"><h2>相机参数</h2><span class="spacer"></span>'
      + '<span class="badge muted">保存在项目数据里</span></div><div class="card-b">'
      + '<div class="grid g2">' + sideHTML('left') + sideHTML('right') + '</div>'
      + '<div class="row" style="margin-top:12px;align-items:center;gap:10px;flex-wrap:wrap">'
      + '<button type="button" class="btn primary" id="calib-params-save">保存相机参数</button>'
      + '<span class="tiny muted" id="calib-params-msg"></span></div>'
      + '</div></div>';
  }

  function getEl(root, side, key) {
    return root.querySelector('[data-side="' + side + '"][data-k="' + key + '"]');
  }

  function recompute(root, side) {
    var w = parseFloat((getEl(root, side, 'sensor_w_mm') || {}).value || '');
    var wp = parseFloat((getEl(root, side, 'width_px') || {}).value || '');
    var out = getEl(root, side, 'pixel_um');
    if (!out) return;
    out.value = (isFinite(w) && isFinite(wp) && wp > 0) ? (w / wp * 1000).toFixed(4) : '';
  }

  function wire(root) {
    ['left', 'right'].forEach(function (side) {
      var sel = getEl(root, side, 'sensor_label');
      if (sel) sel.addEventListener('change', function () {
        var opt = sel.options[sel.selectedIndex];
        var w = parseFloat(opt.getAttribute('data-w') || '0');
        var h = parseFloat(opt.getAttribute('data-h') || '0');
        if (w > 0 || h > 0) {
          getEl(root, side, 'sensor_w_mm').value = w;
          getEl(root, side, 'sensor_h_mm').value = h;
        }
        recompute(root, side);
      });
      ['sensor_w_mm', 'width_px'].forEach(function (k) {
        var el = getEl(root, side, k);
        if (el) el.addEventListener('input', function () { recompute(root, side); });
      });
    });
    var save = root.querySelector('#calib-params-save');
    if (save) save.addEventListener('click', saveAll.bind(null, root));
  }

  function fill(root, data) {
    ['left', 'right'].forEach(function (side) {
      var d = (data && data[side]) || {};
      Object.keys(d).forEach(function (k) {
        var el = getEl(root, side, k);
        if (el) el.value = d[k] == null ? '' : d[k];
      });
      var sel = getEl(root, side, 'sensor_label');
      if (sel) {
        var found = false;
        for (var i = 0; i < sel.options.length; i++) {
          if (sel.options[i].value === (d.sensor_label || '')) { sel.selectedIndex = i; found = true; break; }
        }
        if (!found) {
          if (!d.sensor_label) {
            sel.selectedIndex = 0;
            var opt = sel.options[0];
            getEl(root, side, 'sensor_w_mm').value = opt.getAttribute('data-w') || '8.8';
            getEl(root, side, 'sensor_h_mm').value = opt.getAttribute('data-h') || '6.6';
          } else {
            sel.value = '自定义';
            if (!d.sensor_w_mm) getEl(root, side, 'sensor_w_mm').value = '8.8';
            if (!d.sensor_h_mm) getEl(root, side, 'sensor_h_mm').value = '6.6';
          }
        }
      }
      recompute(root, side);
    });
    var msg = root.querySelector('#calib-params-msg');
    if (msg) msg.textContent = data && data.updated_at ? ('上次保存：' + data.updated_at) : '还没有保存过相机参数';
  }

  function collect(root) {
    var out = { left: {}, right: {} };
    ['left', 'right'].forEach(function (side) {
      ['camera_no', 'aperture', 'focal_mm', 'pixels_mp', 'width_px', 'height_px',
        'sensor_label', 'sensor_w_mm', 'sensor_h_mm', 'pixel_um'].forEach(function (k) {
        var el = getEl(root, side, k);
        out[side][k] = el ? String(el.value || '').trim() : '';
      });
    });
    return out;
  }

  async function saveAll(root) {
    var msg = root.querySelector('#calib-params-msg');
    var btn = root.querySelector('#calib-params-save');
    if (btn) btn.disabled = true;
    try {
      var res = await fetch('/api/calib-params', {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(collect(root))
      });
      var d = await res.json();
      if (!res.ok) {
        var e = d.detail && (d.detail.error || d.detail) || ('HTTP ' + res.status);
        throw new Error(typeof e === 'string' ? e : JSON.stringify(e));
      }
      if (msg) msg.textContent = '已保存相机参数（' + (d.updated_at || '') + '）';
      if (window.toast) window.toast('相机参数已保存到项目数据', 'ok');
    } catch (e) {
      if (msg) msg.textContent = '保存失败：' + (e && e.message ? e.message : e);
      if (window.toast) window.toast('相机参数保存失败：' + (e && e.message ? e.message : e), 'err');
    } finally { if (btn) btn.disabled = false; }
  }

  function mount(host, expId) {
    var root = host.querySelector('#calib-params-box-' + expId);
    if (!root) return;
    root.innerHTML = html();
    wire(root);
    fetch('/api/calib-params', { cache: 'no-store' })
      .then(function (r) { return r.json(); })
      .then(function (d) { fill(root, d); })
      .catch(function () {
        var msg = root.querySelector('#calib-params-msg');
        if (msg) msg.textContent = '相机参数读不出来，可以先填写后保存';
      });
  }

  window.CALIBPARAMS = { mount: mount };
})();
