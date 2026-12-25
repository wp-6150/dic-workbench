'use strict';
/* 实验五 · 挠度对比的曲线与差值柱状图（画在 canvas 上，不引任何图表库）。
   颜色读 tokens.css 的语义变量，浅色 / 深色主题自动跟着换；图例在 HTML 里，不画进画布。 */
(function () {
  function tokens(cv) {
    var cs = getComputedStyle(cv), root = getComputedStyle(document.documentElement);
    function v(name, fb) { var x = root.getPropertyValue(name).trim(); return x || fb; }
    return {
      ink: cs.color || v('--ink-2', '#41454c'),
      muted: v('--muted', '#777d86'),
      line: v('--line', '#e5e6e3'),
      strong: v('--line-strong', '#d3d5d1'),
      info: v('--info', '#0b62a4'),
      warn: v('--warn', '#a86400'),
      paper: v('--paper', '#ffffff')
    };
  }
  function prep(cv) {
    var dpr = window.devicePixelRatio || 1;
    var w = Math.max(260, Math.round(cv.getBoundingClientRect().width || 640));
    var h = Math.max(120, Math.round(cv.getBoundingClientRect().height || 200));
    cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
    var ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx: ctx, w: w, h: h, T: tokens(cv) };
  }
  function font(px, weight) { return (weight || 400) + ' ' + px + 'px -apple-system,"Segoe UI","Microsoft YaHei",sans-serif'; }

  function drawLineChart(cv, labels, series) {
    var p = prep(cv), ctx = p.ctx, W = p.w, H = p.h, T = p.T;
    var pad = { l: 52, r: 14, t: 14, b: 26 };
    var all = [0];
    series.forEach(function (s) { s.values.forEach(function (v) { if (v !== null && v !== undefined) all.push(v); }); });
    var mn = Math.min.apply(null, all), mx = Math.max.apply(null, all);
    if (mx - mn < 1e-9) mx = mn + 1;
    var py = (mx - mn) * 0.12; mn -= py; mx += py;
    var x0 = pad.l, x1 = W - pad.r, y0 = pad.t, y1 = H - pad.b;
    function X(i) { return labels.length <= 1 ? (x0 + x1) / 2 : x0 + (x1 - x0) * i / (labels.length - 1); }
    function Y(v) { return y1 - (v - mn) / (mx - mn) * (y1 - y0); }
    ctx.clearRect(0, 0, W, H);
    ctx.lineWidth = 1; ctx.font = font(11); ctx.textBaseline = 'middle';
    var dec = (mx - mn) < 0.3 ? 3 : 2;
    for (var t = 0; t <= 4; t++) {
      var val = mn + (mx - mn) * t / 4, y = Math.round(Y(val)) + 0.5;
      ctx.strokeStyle = T.line;
      ctx.beginPath(); ctx.moveTo(x0, y); ctx.lineTo(x1, y); ctx.stroke();
      ctx.fillStyle = T.muted; ctx.textAlign = 'right';
      ctx.fillText(val.toFixed(dec), x0 - 8, y);
    }
    ctx.strokeStyle = T.strong;
    ctx.beginPath(); ctx.moveTo(x0 + 0.5, y0); ctx.lineTo(x0 + 0.5, y1 + 0.5); ctx.lineTo(x1, y1 + 0.5); ctx.stroke();
    ctx.fillStyle = T.muted; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
    var stepN = labels.length > 14 ? Math.ceil(labels.length / 12) : 1;
    for (var i = 0; i < labels.length; i++) {
      if (i % stepN !== 0 && i !== labels.length - 1) continue;
      ctx.fillText(labels[i], X(i), y1 + 7);
    }
    series.forEach(function (s) {
      ctx.strokeStyle = s.color; ctx.fillStyle = s.color; ctx.lineWidth = 2;
      ctx.beginPath(); var started = false;
      s.values.forEach(function (v, k) {
        if (v === null || v === undefined) { started = false; return; }
        if (!started) { ctx.moveTo(X(k), Y(v)); started = true; } else ctx.lineTo(X(k), Y(v));
      });
      ctx.stroke();
      s.values.forEach(function (v, k) {
        if (v === null || v === undefined) return;
        ctx.beginPath(); ctx.arc(X(k), Y(v), 3.2, 0, Math.PI * 2);
        ctx.fillStyle = T.paper; ctx.fill(); ctx.strokeStyle = s.color; ctx.lineWidth = 2; ctx.stroke();
      });
    });
  }

  function drawBarChart(cv, labels, values) {
    var p = prep(cv), ctx = p.ctx, W = p.w, H = p.h, T = p.T;
    var pad = { l: 52, r: 14, t: 16, b: 26 };
    var all = [0];
    values.forEach(function (v) { if (v !== null && v !== undefined) all.push(Math.abs(v)); });
    var mx = Math.max.apply(null, all) || 1; mx *= 1.15;
    var x0 = pad.l, x1 = W - pad.r, y0 = pad.t, y1 = H - pad.b;
    function Y(v) { return (y0 + y1) / 2 - v / mx * (y1 - y0) / 2; }
    ctx.clearRect(0, 0, W, H);
    ctx.font = font(11); ctx.lineWidth = 1;
    [mx, 0, -mx].forEach(function (val) {
      var y = Math.round(Y(val)) + 0.5;
      ctx.strokeStyle = val === 0 ? T.strong : T.line;
      ctx.beginPath(); ctx.moveTo(x0, y); ctx.lineTo(x1, y); ctx.stroke();
      ctx.fillStyle = T.muted; ctx.textAlign = 'right'; ctx.textBaseline = 'middle';
      ctx.fillText(val === 0 ? '0' : val.toFixed(2), x0 - 8, y);
    });
    ctx.strokeStyle = T.strong;
    ctx.beginPath(); ctx.moveTo(x0 + 0.5, y0); ctx.lineTo(x0 + 0.5, y1 + 0.5); ctx.stroke();
    var n = values.length, slot = n ? (x1 - x0) / n : 1, bw = Math.max(6, slot * 0.56);
    var stepN = labels.length > 14 ? Math.ceil(labels.length / 12) : 1;
    for (var i = 0; i < n; i++) {
      var v = values[i], cx = x0 + slot * (i + 0.5);
      if (v !== null && v !== undefined) {
        var top = Y(Math.max(0, v)), bot = Y(Math.min(0, v));
        ctx.fillStyle = v >= 0 ? T.info : T.warn;
        ctx.fillRect(cx - bw / 2, top, bw, Math.max(1.5, bot - top));
      }
      if (i % stepN === 0 || i === n - 1) {
        ctx.fillStyle = T.muted; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
        ctx.fillText(labels[i], cx, y1 + 7);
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
    if (c1) {
      var T = tokens(c1);
      drawLineChart(c1, labels, [{ name: '相机换算', color: T.info, values: cam }, { name: '表位移', color: T.warn, values: dial }]);
    }
    if (c2) drawBarChart(c2, labels, diff);
  }

  window.BRIDGECHART = { all: all };
})();
