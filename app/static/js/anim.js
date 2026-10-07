/* ==========================================================================
   anim.js —— 名词解释的「离线交互动画」播放器（迭代10）

   设计纪律（三条例线，违反即返工）：
   1) **不发任何外部请求**：没有 CDN、没有字体、没有运行时库、没有模型调用。
      所谓"AI 交互动画"在本项目里的落地形态 = **由资料自动驱动的离线交互动画**
      （spec 来自 data/animations.json，播放器是本地代码）。理由见
      out/迭代10-资料入口与教学动画/design.md §1.1。
   2) **零第三方库**：只用 Canvas 2D + requestAnimationFrame，几十行数学自己写。
      Lottie / GSAP / anime.js / D3 / three.js 一律不许引（要运行时 = 要依赖）。
   3) **只暴露一个主变量**：一个滑块。一屏摆三个滑块，读者就不知道自己在验证什么。

   数据流：server /api/bootstrap 出口 merge 一份 animations →
           ANIM.setData(d.animations) → ANIM.html(termId) 出标记 → ANIM.mount(root) 挂 canvas。
   ========================================================================== */
window.ANIM = (function () {
  'use strict';

  var REDUCED = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  var items = {};

  function escA(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function setData(d) { items = (d && d.items) || {}; }
  function spec(id) { return items[id] || null; }

  /* ------------------------------------------------------------- 调色板
     颜色一律从 tokens.css 的变量读，不写字面色 —— 这是"换主题只改一个文件"的前提。 */
  function pal() {
    var cs = getComputedStyle(document.documentElement);
    var g = function (n, f) { return (cs.getPropertyValue(n) || '').trim() || f; };
    return {
      ideal: g('--muted', '#8a8f98'),
      line: g('--line', '#2a2f36'),
      strong: g('--line-strong', '#4a515b'),
      accent: g('--accent', '#c6ff3d'),
      ink: g('--ink', '#ecedf0'),
      ink2: g('--ink-2', '#b3b9c2'),
      muted: g('--muted', '#8a8f98'),
      warn: g('--warn', '#e0b054'),
      danger: g('--danger', '#f2857c')
    };
  }

  /* ------------------------------------------------------------- 画法 ① 径向畸变
     现算 x_d = x(1 + k₁r²)。灰色虚线 = 理想（无畸变）网格；实线 = 实际成像位置。
     采样成折线而不是直线段 —— 弯的就是线本身，不能只挪端点。 */
  function drawDistortion(ctx, w, h, k, P) {
    var cx = w / 2, cy = h / 2, S = Math.min(w, h) * 0.42;
    var N = 7, STEP = 40;                      /* 7 条线；每条采 40 段 */
    var to = function (x, y) { return [cx + x * S, cy + y * S]; };
    var dist = function (x, y) {              /* 唯一的物理公式，就在这一行 */
      var f = 1 + k * (x * x + y * y);
      return to(x * f, y * f);
    };

    ctx.clearRect(0, 0, w, h);
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';

    var i, t, x, y, p;
    /* 理想网格（虚线） */
    ctx.strokeStyle = P.ideal;
    ctx.lineWidth = 1;
    ctx.globalAlpha = 0.55;
    ctx.setLineDash([4, 4]);
    for (i = -N; i <= N; i++) {
      x = i / N;
      ctx.beginPath();
      for (t = 0; t <= STEP; t++) { y = -1 + 2 * t / STEP; p = to(x, y); t ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]); }
      ctx.stroke();
      y = i / N;
      ctx.beginPath();
      for (t = 0; t <= STEP; t++) { x = -1 + 2 * t / STEP; p = to(x, y); t ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]); }
      ctx.stroke();
    }
    ctx.setLineDash([]);
    ctx.globalAlpha = 1;

    /* 实际成像网格（强调色实线） */
    ctx.strokeStyle = P.accent;
    ctx.lineWidth = 1.6;
    for (i = -N; i <= N; i++) {
      x = i / N;
      ctx.beginPath();
      for (t = 0; t <= STEP; t++) { y = -1 + 2 * t / STEP; p = dist(x, y); t ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]); }
      ctx.stroke();
      y = i / N;
      ctx.beginPath();
      for (t = 0; t <= STEP; t++) { x = -1 + 2 * t / STEP; p = dist(x, y); t ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]); }
      ctx.stroke();
    }

    /* 主点 */
    ctx.strokeStyle = P.ink2;
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.moveTo(cx - 7, cy); ctx.lineTo(cx + 7, cy);
    ctx.moveTo(cx, cy - 7); ctx.lineTo(cx, cy + 7);
    ctx.stroke();

    /* 图例 */
    ctx.font = '11px ui-monospace, Consolas, monospace';
    ctx.fillStyle = P.ideal;
    ctx.fillText('虚线 = 无畸变（理想）', 10, h - 24);
    ctx.fillStyle = P.accent;
    ctx.fillText('实线 = 实际成像（k₁ = ' + k.toFixed(2) + '）', 10, h - 10);
  }

  /* ------------------------------------------------------------- 画法 ② 针孔投影
     俯视剖面图：物点 → 光心 → 像平面。像平面到光心的距离 ∝ fx，所以 fx 一变
     像平面就前后移动，像点在平面上的落点随之外扩或内收。 */
  function drawPinhole(ctx, w, h, f, P) {
    var ox = w * 0.42, oy = h * 0.56;
    var U = Math.min(w * 0.045, h * 0.34);           /* 单位长度 */
    var fd = 26 + (f - 300) / (2500 - 300) * Math.min(w * 0.20, 120);
    var ix = ox + fd;                                 /* 像平面 x */
    var objs = [                                      /* [深度(单位), 垂直偏移(单位)] */
      [3.0, 1.60], [5.0, -1.00], [8.0, 0.60]
    ];

    ctx.clearRect(0, 0, w, h);

    /* 光轴 */
    ctx.strokeStyle = P.line;
    ctx.lineWidth = 1;
    ctx.setLineDash([5, 5]);
    ctx.beginPath(); ctx.moveTo(12, oy); ctx.lineTo(w - 12, oy); ctx.stroke();
    ctx.setLineDash([]);

    /* 像平面 */
    ctx.strokeStyle = P.strong;
    ctx.lineWidth = 1.4;
    ctx.beginPath(); ctx.moveTo(ix, 14); ctx.lineTo(ix, h - 14); ctx.stroke();

    var i, o, opx, opy, ipy, p;
    for (i = 0; i < objs.length; i++) {
      o = objs[i];
      opx = ox - o[0] * U;
      opy = oy - o[1] * U;
      ipy = oy - (opy - oy) * (fd / (o[0] * U));      /* 过光心的直线与像平面相交 */

      /* 光线：物点 → 光心 → 像平面 */
      ctx.strokeStyle = P.muted;
      ctx.globalAlpha = 0.7;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(opx, opy); ctx.lineTo(ox, oy); ctx.lineTo(ix, ipy);
      ctx.stroke();
      ctx.globalAlpha = 1;

      /* 物点 */
      ctx.fillStyle = P.ink2;
      ctx.beginPath(); ctx.arc(opx, opy, 3.4, 0, 6.2832); ctx.fill();

      /* 像点 */
      ctx.fillStyle = P.accent;
      ctx.beginPath(); ctx.arc(ix, ipy, 3.4, 0, 6.2832); ctx.fill();
      ctx.strokeStyle = P.accent;
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(ix - 6, ipy); ctx.lineTo(ix + 6, ipy); ctx.stroke();
    }

    /* 光心 / 主点 */
    p = pal();
    ctx.fillStyle = p.ink;
    ctx.beginPath(); ctx.arc(ox, oy, 3.2, 0, 6.2832); ctx.fill();
    ctx.strokeStyle = p.ink2;
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.moveTo(ix - 6, oy); ctx.lineTo(ix + 6, oy);
    ctx.moveTo(ix, oy - 6); ctx.lineTo(ix, oy + 6);
    ctx.stroke();

    /* 标注 */
    ctx.font = '11px ui-monospace, Consolas, monospace';
    ctx.fillStyle = P.muted;
    ctx.fillText('物点', 12, oy - 10);
    ctx.fillText('光心 O', ox - 20, oy + 18);
    ctx.fillStyle = P.ink2;
    ctx.fillText('像平面', ix + 6, 22);
    ctx.fillStyle = P.accent;
    ctx.fillText('像点', ix - 26, h - 26);
    /* 焦距标注 */
    ctx.strokeStyle = P.warn;
    ctx.beginPath(); ctx.moveTo(ox, h - 16); ctx.lineTo(ix, h - 16); ctx.stroke();
    ctx.fillStyle = P.warn;
    ctx.fillText('f ∝ fx = ' + Math.round(f) + ' px', (ox + ix) / 2 - 52, h - 8);
  }

  var RENDER = { 'radial-distortion': drawDistortion, 'pinhole-projection': drawPinhole };

  /* ------------------------------------------------------------- 挂载 */
  function mount(root) {
    var nodes = (root || document).querySelectorAll('.anim[data-anim]:not([data-anim-on])');
    Array.prototype.forEach.call(nodes, function (el) { mountOne(el); });
  }

  function mountOne(el) {
    var id = el.getAttribute('data-anim');
    var s = spec(id);
    if (!s) return;
    var fn = RENDER[s.kind];
    var cv = el.querySelector('canvas');
    var rg = el.querySelector('[data-anim-rg]');
    var val = el.querySelector('[data-anim-val]');
    var btn = el.querySelector('[data-anim-predict]');
    var ans = el.querySelector('[data-anim-ans]');
    if (!cv || !rg || !fn) return;
    el.setAttribute('data-anim-on', '1');

    var shown = Number(rg.value);       /* 当前显示值（补间中会追 target） */
    var target = shown;
    var raf = 0;

    function paint() {
      var w = cv.clientWidth, h = cv.clientHeight;
      if (!w || !h) return;
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
        cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
      }
      var ctx = cv.getContext('2d');
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      fn(ctx, w, h, shown, pal());
    }

    function tween() {
      if (REDUCED) { shown = target; paint(); return; }
      if (raf) return;
      var step = function () {
        var d = target - shown;
        if (Math.abs(d) < Math.abs(target - Number(rg.min)) * 0.004 + 0.0005) {
          shown = target; paint(); raf = 0; return;
        }
        shown += d * 0.28;
        paint();
        raf = requestAnimationFrame(step);
      };
      raf = requestAnimationFrame(step);
    }

    function sync() {
      var unit = (s.control && s.control.unit) || '';
      val.textContent = (Number(rg.value) % 1 === 0 ? Number(rg.value).toFixed(0)
        : s.kind === 'pinhole-projection' ? Number(rg.value).toFixed(0)
          : Number(rg.value).toFixed(2)) + unit;
    }

    rg.addEventListener('input', function () {
      target = Number(rg.value);
      sync();
      tween();
    });

    if (btn && ans) {
      btn.addEventListener('click', function () {
        var open = !ans.classList.contains('hide');
        ans.classList.toggle('hide', open);
        btn.textContent = open ? '预测 → 揭示' : '收起答案';
      });
    }

    /* 容器宽度变化（侧栏折起 / 分栏 / 转屏）要重画 */
    if (window.ResizeObserver) {
      var ro = new ResizeObserver(function () { paint(); });
      ro.observe(cv);
    } else {
      window.addEventListener('resize', paint);
    }

    sync();
    paint();                     /* 首帧：无 JS 动画库，也没有入场动画时的一次静态帧 */
    requestAnimationFrame(function () { paint(); });   /* 布局稳定后补一次，避免首帧宽度为 0 */
    el._anPaint = paint;         /* 换主题时由 ANIM.repaint() 重新取色重画 */
  }

  /* 换主题（data-theme 切换）后颜色变了，画布不会自己知道 —— 逐个重画 */
  function repaint() {
    var nodes = document.querySelectorAll('.anim[data-anim-on]');
    Array.prototype.forEach.call(nodes, function (el) {
      if (typeof el._anPaint === 'function') el._anPaint();
    });
  }

  /* ------------------------------------------------------------- 出标记 */
  function html(id) {
    var s = spec(id);
    if (!s) return '';
    var c = s.control || {};
    /* 缺字段就兜底：min/max 缺失会让 range 退化成 0~100，滑块看着能动、图却是错的 */
    var mn = (c.min === undefined || c.min === null) ? 0 : c.min;
    var mx = (c.max === undefined || c.max === null) ? 1 : c.max;
    var st = c.step || 0.01;
    var dv = (c.value === undefined || c.value === null) ? mn : c.value;
    var unit = escA(c.unit || '');
    return '' +
      '<div class="anim" data-anim="' + escA(id) + '">' +
      '<div class="anim-h"><b>' + escA(s.title || '看得见的解释') + '</b>' +
      '<span class="spacer"></span>' +
      '<span class="tiny muted">离线绘制 · 本页不发任何外部请求</span></div>' +
      '<div class="anim-lead">' + escA(s.lead || '') + '</div>' +
      '<canvas class="anim-cv" role="img" aria-label="交互动画：' + escA(s.title || '') + '"></canvas>' +
      '<div class="anim-ctl">' +
      '<label class="anim-lb" for="an-' + escA(id) + '">' + escA(c.label || '参数') + '</label>' +
      '<input class="anim-rg" id="an-' + escA(id) + '" type="range" data-anim-rg min="' + mn +
      '" max="' + mx + '" step="' + st + '" value="' + dv + '">' +
      '<output class="anim-val mono num" data-anim-val>' + escA(String(dv)) + unit + '</output>' +
      '<button class="btn sm" type="button" data-anim-predict>预测 → 揭示</button>' +
      '</div>' +
      (s.predict ? '<div class="anim-ans hide" data-anim-ans>' +
        '<div class="q"><b>先猜一下：</b>' + escA(s.predict.q || '') + '</div>' +
        '<div class="a">' + escA(s.predict.a || '') + '</div></div>' : '') +
      (s.foot ? '<div class="anim-foot">' + escA(s.foot) + '</div>' : '') +
      (s.note ? '<div class="anim-note tiny muted">' + escA(s.note) + '</div>' : '') +
      '</div>';
  }

  return { setData: setData, spec: spec, html: html, mount: mount, repaint: repaint };
})();