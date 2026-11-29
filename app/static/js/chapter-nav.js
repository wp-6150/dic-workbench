/* ==========================================================================
   chapter-nav.js —— 滚到本节末尾后继续往下滚，自动翻到下一节

   2026-11-28 从 handout.js 拆出。原实现失效的**两个真因**（CDP 实测复现）：
     1) route() 默认视图写 (location.hash || '#handout')，自动翻节却写
        (location.hash || '')；直接打开根 URL 时页面显示讲义，翻节把视图名读成
        空串，判「不是讲义也不是线代」直接 return，永久不翻页。
     2) 判据挂在 window 的 scroll 事件上。短节（如第 0 章导语、线代首节）
        整页不足一屏、没有滚动条，用户「继续往下滚」根本不产生 scroll 事件；
        即使有滚动条，滚到底后停住再滚也不再产生事件。

   修法：视图名统一走 app.js 的 window.currentView()；用 IntersectionObserver
   盯节尾 .hd-end（不依赖滚动条是否存在），wheel / 方向键 / 触屏 / 向下 scroll
   共同维护「明确的继续往下」意图。只有节尾可见 + 有向下意图 + 停留满 1.2 s
   才自动翻，且一次意图只翻一节 —— 短节不会一口气连翻，用户读完再滚一次才继续。
   节尾另有显式的「下一节」按钮，键盘 / 触屏 / 不想猜手势的人直接点。
   ========================================================================== */
(function () {
  'use strict';

  var DWELL_MS = 1200;
  var timer = null, io = null, watched = null;
  var endVisible = false, endAt = 0, armAt = 0, autoFor = '', lastY = 0;

  function nav() { return window.HDVIEW && window.HDVIEW.chapterNav; }
  function view() { return window.currentView ? window.currentView() : ''; }
  function isReadView(v) { return v === 'handout' || v === 'algebra'; }
  function host(v) { return document.getElementById(v === 'algebra' ? 'alg-main' : 'hd-main'); }
  function endEl(v) { var h = host(v); return h ? h.querySelector('.hd-end') : null; }
  function cancel() { if (timer) { clearTimeout(timer); timer = null; } }

  /* 节尾的显式按钮。节 id 由 handout.js 写在 .hd-end 的 data-end 上。 */
  function ensureButton(v) {
    var e = endEl(v);
    if (!e || e.dataset.navBtn) return;
    var n = nav();
    if (!n) return;
    e.dataset.navBtn = '1';
    var id = e.getAttribute('data-end') || '';
    var nxt = n.next(v, id);
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'hd-next';
    btn.setAttribute('data-next', '1');
    if (nxt) {
      btn.textContent = '下一节：' + nxt.title + ' →';
      btn.addEventListener('click', function () { go(v, id, true); });
    } else {
      btn.textContent = '已经是最后一节';
      btn.disabled = true;
    }
    e.appendChild(btn);
  }

  function go(v, fromId, manual) {
    var n = nav();
    if (!n) return;
    var nxt = n.next(v, fromId);
    if (!nxt) return;
    if (!manual && autoFor === fromId) return;
    cancel();
    autoFor = fromId;
    armAt = 0;              // 消费掉这次向下意图，防止短节连翻
    n.go(v, nxt.id);
    if (window.toast) window.toast('已翻到下一节：' + nxt.title, 'ok');
  }

  function tryAuto() {
    timer = null;
    var v = view();
    if (!isReadView(v) || !endVisible || !armAt) return;
    var e = endEl(v);
    if (!e) return;
    var id = e.getAttribute('data-end') || '';
    if (autoFor === id) return;
    var since = Math.max(endAt, armAt);
    var wait = DWELL_MS - (Date.now() - since);
    if (wait > 0) { timer = setTimeout(tryAuto, wait + 20); return; }
    go(v, id, false);
  }

  function arm() {
    if (!isReadView(view())) return;
    armAt = Date.now();
    cancel();
    timer = setTimeout(tryAuto, DWELL_MS);
  }

  function bind() {
    var v = view();
    if (!isReadView(v)) { cancel(); return; }
    var e = endEl(v);
    if (!e) { cancel(); return; }
    ensureButton(v);
    if (e === watched) return;
    watched = e;
    autoFor = '';            // 换节：重置连翻锁
    armAt = 0;               // 换节后要有新的向下动作才翻
    endVisible = false;
    endAt = Date.now();
    lastY = window.scrollY || 0;
    cancel();
    if (!('IntersectionObserver' in window)) {
      endVisible = true; endAt = Date.now(); return;
    }
    if (!io) {
      io = new IntersectionObserver(function (entries) {
        entries.forEach(function (en) {
          var vv = view();
          if (!isReadView(vv) || en.target !== endEl(vv)) return;
          endVisible = en.isIntersecting;
          if (en.isIntersecting) {
            endAt = Date.now();
            if (armAt && !timer) { cancel(); timer = setTimeout(tryAuto, 60); }
          } else {
            cancel();
          }
        });
      }, { rootMargin: '0px 0px -48px 0px', threshold: 0 });
    }
    try { io.disconnect(); } catch (err) { /* 忽略 */ }
    io.observe(e);
  }

  /* 明确的「继续往下」动作。滚轮事件在没有滚动条的短节上照样触发。 */
  window.addEventListener('wheel', function (ev) {
    if (ev.deltaY > 0) arm();
  }, { passive: true });
  window.addEventListener('keydown', function (ev) {
    if (['PageDown', 'ArrowDown', 'End', ' '].indexOf(ev.key) >= 0) arm();
  });
  window.addEventListener('touchend', function () { arm(); }, { passive: true });
  window.addEventListener('scroll', function () {
    var y = window.scrollY || 0;
    if (y > lastY + 2) arm();
    lastY = y;
    setTimeout(bind, 100);
  }, { passive: true, capture: true });

  /* 正文按节重渲染会换掉整个 innerHTML，节尾元素随之换新 —— 必须重新绑定。 */
  if ('MutationObserver' in window) {
    var mo = new MutationObserver(function () { bind(); });
    ['hd-main', 'alg-main'].forEach(function (mid) {
      var el = document.getElementById(mid);
      if (el) mo.observe(el, { childList: true });
    });
  }
  window.addEventListener('hashchange', function () { setTimeout(bind, 60); });
  document.addEventListener('click', function (ev) {
    if (ev.target.closest && ev.target.closest('.hd-sec, .hd-ch, .hd-back, .xref, [data-next]')) {
      setTimeout(bind, 260);
    }
    /* §3.6.3 这类三级引用生成的是 #sub-… 锚点，handout.js 的 onFrameClick 只认
       #sec-，不 preventDefault，浏览器就把 hash 改成裸锚点，页面既不跳也不滚。 */
    var a = ev.target.closest ? ev.target.closest('a[href^="#sub-"]') : null;
    if (!a) return;
    var sub = a.getAttribute('href').slice(1);
    var target = document.getElementById(sub);
    if (target) {
      ev.preventDefault();
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
      target.classList.add('hd-flash');
      return;
    }
    var n = nav();
    if (!n || !n.docs) return;
    var docs = n.docs();
    var hit = null;
    for (var key in docs) {
      var chs = (docs[key] && docs[key].chapters) || [];
      for (var i = 0; i < chs.length && !hit; i++) {
        var ss = chs[i].sections || [];
        for (var j = 0; j < ss.length && !hit; j++) {
          var subs = ss[j].subs || [];
          for (var k = 0; k < subs.length; k++) {
            if (subs[k].id === sub) { hit = { view: key, sec: ss[j].id }; break; }
          }
        }
      }
      if (hit) break;
    }
    if (!hit) return;
    ev.preventDefault();
    n.go(hit.view, hit.sec);
    setTimeout(function () {
      var el = document.getElementById(sub) || document.querySelector('[data-sub="' + sub + '"]');
      if (el) { el.scrollIntoView({ behavior: 'smooth', block: 'start' }); el.classList.add('hd-flash'); }
    }, 300);
  });
  setTimeout(bind, 400);
  window.CHAPTER_NAV = { bind: bind, arm: arm };
})();
