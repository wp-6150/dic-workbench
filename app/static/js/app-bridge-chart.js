'use strict';
/* 实验五 · 挠度对比的曲线与差值柱状图（画在 canvas 上，不引任何图表库）。 */
(function () {
  function prep(cv) {
    var dpr = window.devicePixelRatio || 1;
    var w = Math.max(260, Math.round(cv.getBoundingClientRect().width || 640));
    var h = Math.max(120, Math.round(cv.getBoundingClientRect().height || 200));
    cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
    var ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    var ink = window.getComputedStyle(cv).color || '#666';
    return { ctx: ctx, w: w, h: h, ink: ink };
  }

  function drawLineChart(cv, labels, series) {
    var p = prep(cv), ctx = p.ctx, W = p.w, H = p.h;
    var pad = { l: 56, r: 14, t: 26, b: 24 };
    var all = [0];
    series.forEach(function (s) { s.values.forEach(function (v) { if (v !== null && v !== undefined) all.push(v); }); });
    var mn = Math.min.apply(null, all), mx = Math.max.apply(null, all);
    if (mx - mn < 1e-9) mx = mn + 1;
    var py = (mx - mn) * 0.12; mn -= py; mx += py;
    var x0 = pad.l, x1 = W - pad.r, y0 = pad.t, y1 = H - pad.b;
    function X(i) { return labels.length <= 1 ? (x0 + x1) / 2 : x0 + (x1 - x0) * i / (labels.length - 1); }
    function Y(v) { return y1 - (v - mn) / (mx - mn) * (y1 - y0); }
    ctx.clearRect(0, 0, W, H);
    ctx.font = '11px sans-serif'; ctx.lineWidth = 1;
    var dec = (mx - mn) < 0.3 ? 3 : 2;
    for (var t = 0; t <= 4; t++) {
      var val = mn + (mx - mn) * t / 4, y = Y(val);
      ctx.strokeStyle = 'rgba(128,128,128,0.22)';
      ctx.beginPath(); ctx.moveTo(x0, y); ctx.lineTo(x1, y); ctx.stroke();
      ctx.fillStyle = p.ink; ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
      ctx.fillText(val.toFixed(dec), x0 - 6, y);
    }
    ctx.strokeStyle = 'rgba(128,128,128,0.55)';
    ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x0, y1); ctx.lineTo(x1, y1); ctx.stroke();
    ctx.fillStyle = p.ink; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
    var stepN = labels.length > 14 ? Math.ceil(labels.length / 12) : 1;
    for (var i = 0; i < labels.length; i++) {
      if (i % stepN !== 0 && i !== labels.length - 1) continue;
      ctx.fillText(labels[i], X(i), y1 + 6);
    }
    series.forEach(function (s, si) {
      ctx.strokeStyle = s.color; ctx.fillStyle = s.color; ctx.lineWidth = 2;
      ctx.beginPath(); var started = false;
      s.values.forEach(function (v, k) {
        if (v === null || v === undefined) { started = false; return; }
        if (!started) { ctx.moveTo(X(k), Y(v)); started = true; } else ctx.lineTo(X(k), Y(v));
      });
      ctx.stroke();
      s.values.forEach(function (v, k) {
        if (v === null || v === undefined) return;
        ctx.beginPath(); ctx.arc(X(k), Y(v), 3, 0, Math.PI * 2); ctx.fill();
      });
      var lx = x0 + si * 130, ly = 12;
      ctx.beginPath(); ctx.moveTo(lx, ly); ctx.lineTo(lx + 18, ly); ctx.stroke();
      ctx.font = '12px sans-serif'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
      ctx.fillStyle = p.ink; ctx.fillText(s.name, lx + 24, ly); ctx.font = '11px sans-serif';
    });
  }

  function drawBarChart(cv, labels, values) {
    var p = prep(cv), ctx = p.ctx, W = p.w, H = p.h;
    var pad = { l: 56, r: 14, t: 12, b: 24 };
    var all = [0];
    values.forEach(function (v) { if (v !== null && v !== undefined) all.push(Math.abs(v)); });
    var mx = Math.max.apply(null, all) || 1; mx *= 1.15;
    var x0 = pad.l, x1 = W - pad.r, y0 = pad.t, y1 = H - pad.b;
    function Y(v) { return (y0 + y1) / 2 - v / mx * (y1 - y0) / 2; }
    ctx.clearRect(0, 0, W, H);
    ctx.font = '11px sans-serif';
    ctx.strokeStyle = 'rgba(128,128,128,0.55)';
    ctx.beginPath(); ctx.moveTo(x0, Y(0)); ctx.lineTo(x1, Y(0)); ctx.stroke();
    ctx.fillStyle = p.ink; ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
    ctx.fillText(mx.toFixed(2), x0 - 6, y0 + 4); ctx.fillText('0', x0 - 6, Y(0)); ctx.fillText((-mx).toFixed(2), x0 - 6, y1 - 4);
    var n = values.length, slot = n ? (x1 - x0) / n : 1, bw = slot * 0.6;
    var stepN = labels.length > 14 ? Math.ceil(labels.length / 12) : 1;
    for (var i = 0; i < n; i++) {
      var v = values[i], cx = x0 + slot * (i + 0.5);
      if (v !== null && v !== undefined) {
        var top = Y(Math.max(0, v)), bot = Y(Math.min(0, v));
        ctx.fillStyle = v >= 0 ? '#2563eb' : '#d97706';
        ctx.fillRect(cx - bw / 2, top, bw, Math.max(1, bot - top));
      }
      if (i % stepN === 0 || i === n - 1) {
        ctx.fillStyle = p.ink; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
        ctx.fillText(labels[i], cx, y1 + 6);
      }
    }
  }

  function all(out, res) {
    var rows = (res && res.stages) || [];
    var labels = rows.map(function (r) { return String(r.no); });
    var cam = rows.map(function (r) { return r.ok ? r.cam_down_mm : null; });
    var dial = rows.map(function (r) { return r.ok ? r.dial_disp_mm : null; });
    var diff = rows.map(function (r) { return r.ok ? r.diff_mm : null; });
    var c1 = out.querySelector('[data-b="c1"]'), c2 = out.querySelector('[data-b="c2"]');
    if (c1) drawLineChart(c1, labels, [{ name: '相机换算', color: '#2563eb', values: cam }, { name: '表位移', color: '#d97706', values: dial }]);
    if (c2) drawBarChart(c2, labels, diff);
  }



  window.BRIDGECHART = { all: all };
})();
