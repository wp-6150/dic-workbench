/* ==========================================================================
   archify.js —— 讲义里的三张交互图（懒加载 iframe）

   背景（2026-11-28 排查）：原《完善版讲义》把三张交互图整页 HTML 以 base64
   存在 <script type="text/plain" id="arch-payload-…"> 里，由页尾脚本滚到附近时
   解码塞进 iframe.srcdoc。工作台迁移讲义时只搬了 <div class="archify-embed"
   data-payload="…"> 这个占位，数据和加载器都没搬，于是正文永远停在
   「正在准备交互图…」，「单独打开」又指向不存在的 图示/*.html（实测 404）。

   修法：把三份 payload 解码成真实文件放进 handouts/图示/（服务端已挂 /handouts），
   占位改成 data-src；本模块用 IntersectionObserver 在滚到附近时才插入同源
   iframe。不引外部资源、断网可用；失败时保留可见的「单独打开」链接，不留空白。
   ========================================================================== */
(function () {
  'use strict';

  var MIN_H = 420, MAX_H = 1700;

  function themeNow() {
    return document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
  }

  function fit(rec) {
    try {
      var d = rec.frame.contentDocument;
      if (!d || !d.body) return;
      var h = Math.max(d.documentElement.scrollHeight || 0,
                       d.body.scrollHeight || 0, d.body.offsetHeight || 0);
      if (!h || h < 260) return;
      h = Math.min(Math.max(h, MIN_H), MAX_H);
      if (Math.abs(h - rec.lastH) > 4) { rec.lastH = h; rec.frame.style.height = h + 'px'; }
    } catch (e) { /* 尚未就绪或跨域，忽略 */ }
  }

  function applyTheme(rec) {
    try {
      var d = rec.frame.contentDocument;
      if (d && d.documentElement.getAttribute('data-theme') !== themeNow()) {
        d.documentElement.setAttribute('data-theme', themeNow());
      }
    } catch (e) { /* 忽略 */ }
  }

  function mount(box) {
    if (box.dataset.mounted) return;
    box.dataset.mounted = '1';
    var src = box.getAttribute('data-src');
    if (!src) return;
    var frame = document.createElement('iframe');
    frame.setAttribute('title', box.getAttribute('data-title') || '交互示意图');
    frame.setAttribute('scrolling', 'no');
    frame.setAttribute('loading', 'lazy');
    frame.src = src;
    box.innerHTML = '';
    box.appendChild(frame);
    box.classList.add('ready');

    var rec = { box: box, frame: frame, lastH: 0 };
    frame.addEventListener('load', function () {
      fit(rec); applyTheme(rec);
      [120, 400, 1000].forEach(function (ms) { setTimeout(function () { fit(rec); }, ms); });
    });
    frame.addEventListener('error', function () {
      box.classList.remove('ready');
      box.classList.add('failed');
      box.innerHTML = '<div class="archify-fallback">交互图载入失败 —— '
        + '<a href="' + src + '" target="_blank" rel="noopener">单独打开</a></div>';
    });
    window.ARCHIFY && window.ARCHIFY.push(rec);
  }

  function scan() {
    var boxes = document.querySelectorAll('.archify-embed[data-src]');
    Array.prototype.forEach.call(boxes, function (b) { if (!b.dataset.mounted) observe(b); });
  }

  var io = null;
  function observe(box) {
    if (!('IntersectionObserver' in window)) { mount(box); return; }
    if (!io) {
      io = new IntersectionObserver(function (entries) {
        entries.forEach(function (en) { if (en.isIntersecting) { io.unobserve(en.target); mount(en.target); } });
      }, { rootMargin: '300px 0px' });
    }
    io.observe(box);
  }

  window.ARCHIFY = [];
  scan();
  // 讲义按节重渲染，每次渲染后都要重新扫一遍；hashchange 与点击目录都会触发。
  window.addEventListener('hashchange', function () { setTimeout(scan, 60); });
  document.addEventListener('click', function (ev) {
    if (ev.target.closest && ev.target.closest('.hd-sec, .hd-ch, .hd-back, .xref')) setTimeout(scan, 250);
  });
  // 主题切换后同步 iframe 内部
  var themeBtn = document.getElementById('theme-btn');
  if (themeBtn) themeBtn.addEventListener('click', function () {
    setTimeout(function () { window.ARCHIFY.forEach(applyTheme); }, 30);
  });
  window.ARCHIFY_SCAN = scan;
})();
