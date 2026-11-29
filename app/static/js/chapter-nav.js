/* ==========================================================================
   chapter-nav.js —— 节的上下切换：滚到边界继续滚 / 按键 / 两个显式按钮

   2026-11-28 从 handout.js 拆出，修掉两个「页面对、交互死」的真因：
     1) route() 默认视图写 (location.hash || '#handout')，自动翻节却写
        (location.hash || '')；直接打开根 URL 时页面显示讲义，翻节把视图名读成
        空串，判「不是讲义也不是线代」直接 return，永久不翻页。
     2) 判据挂在 window 的 scroll 事件上。短节（如第 0 章导语、线代首节）
        整页不足一屏、没有滚动条，用户「继续往下滚」根本不产生 scroll 事件。

   2026-11-29 再修三条（真浏览器 CDP 实测）：
     3) 只能往下，不能往上：滚到节首继续上滚没有任何反应，也没有「上一节」按钮。
        现在节首与节尾对称 —— 到顶继续上滚翻上一节，到底继续下滚翻下一节。
     4) 翻一节的延迟 1.2 s，实测量到 1413 ms，像卡住。现在 260 ms。
     5) 短节会连翻：一次滚轮惯性可以一路翻好几节。翻完给 700 ms 静默期，
        并记住「这一节刚从 fromId 自动翻过来」，同一次动作只翻一节。

   硬约束（scripts/check_chapter_nav.py 守着）：视图名一律走 window.currentView()，
   不能只靠 scroll 事件，节首节尾都要有可点的显式按钮。
   ========================================================================== */
(function () {
  'use strict';

  var DWELL_MS = 260;      /* 停在边界后再滚多久翻页 */
  var QUIET_MS = 700;      /* 翻完之后这段时间内不再响应，防一次惯性连翻 */
  var EDGE_PX = 6;         /* 「到顶 / 到底」的容差 */

  var timer = null, io = null, watched = [], watchedStart = null;
  var atEnd = false, atStart = false, quietUntil = 0, lockFor = '';

  function nav() { return window.HDVIEW && window.HDVIEW.chapterNav; }
  function curChOf(v, secId) {
    var n = nav();
    return (n && n.chapterOf) ? n.chapterOf(v, secId) : null;
  }
  function view() { return window.currentView ? window.currentView() : ''; }
  function isReadView(v) { return v === 'handout' || v === 'algebra'; }
  function host(v) { return document.getElementById(v === 'algebra' ? 'alg-main' : 'hd-main'); }
  function endEl(v) { var h = host(v); return h ? h.querySelector('.hd-end') : null; }
  function startEl(v) { var h = host(v); return h ? h.querySelector('.hd-start') : null; }
  function secId(v) {
    var e = endEl(v);
    return e ? (e.getAttribute('data-end') || '') : '';
  }
  /* 整章连续渲染后，「章首」要拿的是第一节，不是章末 .hd-end 上记的最后一节。
     （2026-11-29 实测：章首按钮曾显示「上一节：2.7」—— 就是读错了这一头。） */
  function firstSec(v) {
    var h = host(v);
    var p = h ? h.querySelector('.hd-part') : null;
    return p ? (p.getAttribute('data-sec') || '') : secId(v);
  }
  function cancel() { if (timer) { clearTimeout(timer); timer = null; } }

  function atBottom() {
    var doc = document.documentElement;
    return (window.scrollY || 0) + window.innerHeight >= doc.scrollHeight - EDGE_PX;
  }
  function atTop() { return (window.scrollY || 0) <= EDGE_PX; }

  /* 节首的显式「上一节」按钮。节尾那个由 handout.js 的 .hd-end 提供，这里补按钮。 */
  function ensureStart(v) {
    var h = host(v);
    if (!h) return null;
    var box = h.querySelector('.hd-start');
    if (!box) {
      box = document.createElement('div');
      box.className = 'hd-start';
      /* 放在面包屑之后：先告诉读者「你在哪」，再给「往上走」的入口。 */
      var crumb = h.querySelector('.hd-crumb');
      h.insertBefore(box, crumb ? crumb.nextSibling : h.firstChild);
    }
    var id = firstSec(v);
    if (!id || box.dataset.for === id) return box;
    box.dataset.for = id;
    box.innerHTML = '';
    var n = nav();
    var prv = n && n.prev ? n.prev(v, id) : null;
    if (prv) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'hd-prev';
      btn.setAttribute('data-prev', prv.id);
      btn.textContent = '← 上一节：' + prv.title;
      btn.addEventListener('click', function () { go(v, id, 'prev'); });
      box.appendChild(btn);
    } else {
      var s = document.createElement('span');
      s.className = 'hd-start-hint';
      s.textContent = '已是第一节';
      box.appendChild(s);
    }
    return box;
  }

  /* 节尾的显式「下一节」按钮。节 id 由 handout.js 写在 .hd-end 的 data-end 上。 */
  function ensureEnd(v) {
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
      /* 整章连续读（2026-11-29）之后，章末那个按钮跨的是「章」不是「节」。 */
      var cross = nxt.ch && nxt.ch !== curChOf(v, id);
      btn.textContent = (cross ? '下一章：' + (nxt.chTitle || nxt.title) : '下一节：' + nxt.title) + ' →';
      btn.addEventListener('click', function () { go(v, id, 'next'); });
    } else {
      btn.textContent = '已经是最后一章';
      btn.disabled = true;
      var first = e.firstChild;
      /* 别把按钮文案重复一遍：提示说「后面没有正文」，按钮说「已经是最后一章」。 */
      if (first && first.nodeType === 3) first.nodeValue = '本章读完了 —— 后面没有正文了';
    }
    e.appendChild(btn);
  }

  function go(v, fromId, dir) {
    var n = nav();
    if (!n) return;
    var t = (dir === 'prev' && n.prev) ? n.prev(v, fromId) : n.next(v, fromId);
    if (!t) return;
    if (lockFor === fromId + dir) return;
    cancel();
    lockFor = fromId + dir;
    quietUntil = Date.now() + QUIET_MS;
    n.go(v, t.id, { end: dir === 'prev' });
    if (window.toast) window.toast((dir === 'prev' ? '已翻到上一节：' : '已翻到下一节：') + t.title, 'ok');
  }

  function tryGo(dir) {
    timer = null;
    var v = view();
    if (!isReadView(v)) return;
    if (Date.now() < quietUntil) return;
    if (dir === 'next') {
      if (!(atEnd && atBottom())) return;
      go(v, secId(v), 'next');
    } else {
      if (!(atStart && atTop())) return;
      go(v, firstSec(v), 'prev');
    }
  }

  /* 只在「已经在边界上」时接住继续滚的意图；页面还能滚动时不抢用户的手。 */
  function arm(dir) {
    var v = view();
    if (!isReadView(v)) return;
    if (dir === 'next' ? !(atEnd && atBottom()) : !(atStart && atTop())) { cancel(); return; }
    if (Date.now() < quietUntil) return;
    cancel();
    timer = setTimeout(function () { tryGo(dir); }, DWELL_MS);
  }

  function bind() {
    var v = view();
    if (!isReadView(v)) { cancel(); return; }
    ensureStart(v);
    ensureEnd(v);

    var s = startEl(v), e = endEl(v);
    if (e === watched[0] && s === watchedStart) return;
    watched = [e];
    watchedStart = s;
    lockFor = '';
    atEnd = false;
    atStart = false;
    cancel();
    if (!('IntersectionObserver' in window)) {
      atEnd = true; atStart = true;
      return;
    }
    if (!io) {
      io = new IntersectionObserver(function (entries) {
        var vv = view();
        if (!isReadView(vv)) return;
        entries.forEach(function (en) {
          if (en.target === endEl(vv)) atEnd = en.isIntersecting;
          else if (en.target === startEl(vv)) atStart = en.isIntersecting;
        });
        if (timer) { cancel(); var d = atEnd ? 'next' : 'prev'; timer = setTimeout(function () { tryGo(d); }, 60); }
      }, { rootMargin: '0px 0px -48px 0px', threshold: 0 });
    }
    try { io.disconnect(); } catch (err) { /* 忽略 */ }
    if (e) io.observe(e);
    if (s) io.observe(s);
    spyTick();
  }

  /* ---------------- 滚动联动（2026-11-29，决策 2） ----------------
     整章连续渲染之后，一屏里可能压着好几节。取「标题已经越过顶部那条线」的最后一节
     作为当前节，交给 handout.js 点亮左侧的节与它所在的章。用 rAF 节流，不重画目录树。 */
  var spyRaf = 0;
  function spyTick() {
    spyRaf = 0;
    var v = view();
    if (!isReadView(v)) return;
    var h = host(v);
    if (!h) return;
    var parts = h.querySelectorAll('.hd-part');
    if (!parts.length) return;
    var cur = parts[0];
    for (var i = 0; i < parts.length; i++) {
      if (parts[i].getBoundingClientRect().top <= 130) cur = parts[i];
    }
    var n = nav();
    var sid = cur.getAttribute('data-sec');
    if (n && n.mark) n.mark(v, sid);
  }
  window.addEventListener('scroll', function () {
    if (!spyRaf) spyRaf = requestAnimationFrame(spyTick);
  }, { passive: true });

  /* 侧栏自己会滚，不该把它当成「读完本节、继续往下」的动作。 */
  function inSidebar(ev) {
    var t = ev.target;
    return !!(t && t.closest && t.closest('#hd-tree, #alg-tree, .side, .sidebar, #nav'));
  }

  window.addEventListener('wheel', function (ev) {
    if (inSidebar(ev)) return;
    if (ev.deltaY > 0) arm('next');
    else if (ev.deltaY < 0) arm('prev');
  }, { passive: true });

  window.addEventListener('keydown', function (ev) {
    if (ev.target && ev.target.closest && ev.target.closest('input, textarea, select, [contenteditable]')) return;
    var k = ev.key;
    if (['PageDown', 'ArrowDown', 'End', ' '].indexOf(k) >= 0) arm('next');
    else if (['PageUp', 'ArrowUp', 'Home'].indexOf(k) >= 0) arm('prev');
  });

  window.addEventListener('touchend', function () { arm('next'); }, { passive: true });
  window.addEventListener('scroll', function () { setTimeout(bind, 120); }, { passive: true, capture: true });

  /* 正文按节重渲染会换掉整个 innerHTML，节首节尾元素随之换新 —— 必须重新绑定。 */
  if ('MutationObserver' in window) {
    var mo = new MutationObserver(function () { bind(); });
    ['hd-main', 'alg-main'].forEach(function (mid) {
      var el = document.getElementById(mid);
      if (el) mo.observe(el, { childList: true });
    });
  }
  window.addEventListener('hashchange', function () { setTimeout(bind, 60); });

  document.addEventListener('click', function (ev) {
    if (ev.target.closest && ev.target.closest('.hd-sec, .hd-ch, .hd-back, .xref, [data-next], [data-prev]')) {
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
  window.CHAPTER_NAV = { bind: bind, arm: arm,
    state: function () {
      return { atStart: atStart, atEnd: atEnd, y: Math.round(window.scrollY || 0),
        lockFor: lockFor, quiet: Date.now() < quietUntil, first: firstSec(view()) };
    } };
})();
