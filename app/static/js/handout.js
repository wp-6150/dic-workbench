'use strict';
/* handout.js 拆分第 6/6 片（原文件第 1164–1330 行，逐字节搬过来）：对外 window.HDVIEW 与启动期监听（必须最后加载）。
   外壳仍是一个 IIFE —— 拆前这些名字都在同一个闭包里，拆后经 window.HDINT 一片递一片。 */
(function () {
  'use strict';
  /* 从 I 取回前面几片定义的名字（拆前它们就在同一个闭包里）。 */
  var I = window.HDINT;
  var HD = I.HD, chaptersOf = I.chaptersOf, findSection = I.findSection, treeHTML = I.treeHTML,
      rememberReturn = I.rememberReturn, renderHandout = I.renderHandout, nextSection = I.nextSection, prevSection = I.prevSection,
      renderAlgebra = I.renderAlgebra, onFrameClick = I.onFrameClick, renderLab = I.renderLab;
  /* ---------------- 对外 ---------------- */
  function show(view, anchor) {
    if (view === 'handout') return renderHandout(anchor || HD.cur.hand);
    if (view === 'algebra') return renderAlgebra(anchor || HD.cur.alg);
    // 四个实验各自一页（旧地址 #calib 由 app.js 的 route() 归一为实验二 lab2）
    if (view === 'lab1' || view === 'lab2' || view === 'lab3' || view === 'lab4' || view === 'lab5') return renderLab(view);
    return Promise.resolve();
  }

  document.addEventListener('click', function (ev) {
    var ret = ev.target.closest ? ev.target.closest('[data-ret]') : null;
    if (ret) {
      ev.preventDefault();
      var r = HD.ret;
      HD.ret = null;
      if (!r) return;
      var target = (r.view === 'algebra' ? '#algebra!' : '#handout!') + r.sec;
      if (location.hash === target) { window.scrollTo(0, r.y); return; }
      /* 回来时要用「当时那个滚动位置」，不能让渲染把它对齐到小节标题上
         （实测：从附录回到 3.1，位置被拉到 1894，而不是走时的 900）。 */
      /* 落点就交给「对齐到那一节标题」：试过还原像素位置，但一次点击会触发两次渲染
         （直调 + hashchange 路由），第二次渲染总把位置改回去，反而不稳。
         回到那一节的标题，行为可预期。 */
      location.hash = target;
      if (r.view === 'algebra') renderAlgebra(r.sec); else renderHandout(r.sec);
      return;
    }
    var back = ev.target.closest ? ev.target.closest('[data-back]') : null;
    if (back) {
      ev.preventDefault();
      var target = HD.back;
      HD.back = null;
      if (!target) return;
      location.hash = '#' + target.view + '!' + (target.anchor || '');
      if (target.view === 'algebra') renderAlgebra(target.anchor); else renderHandout(target.anchor);
      return;
    }
    // 目录树：卷头只折叠不导航；线性代数那一卷是跳到另一册
    var vgo = ev.target.closest ? ev.target.closest('[data-vgo]') : null;
    if (vgo) {
      var target = vgo.getAttribute('data-vgo');
      if (target === 'algebra') {
        var cur = findSection(HD.hand, HD.cur.hand);
        rememberReturn(cur && cur.sec ? cur.sec.title : '正文', 'handout', HD.cur.hand);
        location.hash = '#algebra!L01-what';
        return;
      }
    }
    var grp = ev.target.closest ? ev.target.closest('.hd-vol') : null;
    if (grp && grp.getAttribute('data-vol')) {
      var key = grp.getAttribute('data-vol');
      HD.volOpen = HD.volOpen || {};
      HD.volOpen[key] = !HD.volOpen[key];
      var box = document.getElementById('hd-tree');
      if (box) box.innerHTML = treeHTML(HD.hand, HD.cur.hand);
      return;
    }
    // 目录树：点章展开/收起，点节翻到那一节
    var ch = ev.target.closest ? ev.target.closest('.hd-ch') : null;
    if (ch) {
      var id = ch.getAttribute('data-ch');
      var inAlg = !!ch.closest('#alg-tree');
      var cv = inAlg ? 'algebra' : 'handout';
      var curSec = inAlg ? HD.cur.alg : HD.cur.hand;
      /* 2026-11-29 修：原来只做 HD.open 取反，章已展开时点什么都没发生，
         用户看到的正是「章节切换失效」。现在点章＝展开并跳到该章第一节；
         只有本来就停在这一章里，再点才收起。 */
      var here = window.HDVIEW && HDVIEW.chapterNav && HDVIEW.chapterNav.chapterOf(cv, curSec);
      if (HD.open[id] && here === id) {
        /* 收起只重画目录树：走 render* 会把 HD.open 又设回 true，章永远收不起来。 */
        HD.open[id] = false;
        var treeHost = document.getElementById(inAlg ? 'alg-tree' : 'hd-tree');
        if (treeHost) treeHost.innerHTML = treeHTML(inAlg ? HD.alg : HD.hand, curSec);
        return;
      }
      HD.open[id] = true;
      var first = window.HDVIEW && HDVIEW.chapterNav && HDVIEW.chapterNav.firstOf(cv, id);
      if (!first) { if (inAlg) renderAlgebra(curSec); else renderHandout(curSec); return; }
      location.hash = '#' + cv + '!' + first;
      if (inAlg) renderAlgebra(first); else renderHandout(first);
      return;
    }
    var sec = ev.target.closest ? ev.target.closest('.hd-sec') : null;
    if (sec) {
      var sid = sec.getAttribute('data-sec');
      var alg = !!sec.closest('#alg-tree');
      location.hash = '#' + (alg ? 'algebra' : 'handout') + '!' + sid;
      if (alg) renderAlgebra(sid); else renderHandout(sid);
      return;
    }
    if (ev.target.closest && ev.target.closest('#hd-main, #alg-main, .hd-body')) onFrameClick(ev);
  });

  window.HDVIEW = {
    show: show,
    refresh: function () { HD.hand = null; HD.alg = null; },
    /* chapter-nav.js 用：只暴露「下一节是谁」与「怎么过去」，不暴露内部状态。 */
    chapterNav: {
      docs: function () { return { handout: HD.hand, algebra: HD.alg }; },
      next: function (v, id) {
        var n = nextSection(v === 'algebra' ? HD.alg : HD.hand, id);
        return n ? { id: n.sec.id, title: n.sec.title, ch: n.ch.id, chTitle: n.ch.title } : null;
      },
      prev: function (v, id) {
        var n = prevSection(v === 'algebra' ? HD.alg : HD.hand, id);
        return n ? { id: n.sec.id, title: n.sec.title, ch: n.ch.id, chTitle: n.ch.title } : null;
      },
      /* 滚动联动：右侧读到哪一节，左侧那一节与它所在的章都亮起来（决策 2）。
         只改类名不重画目录树 —— 每滚一下重画一次会卡。 */
      mark: function (v, secId) {
        var tree = document.getElementById(v === 'algebra' ? 'alg-tree' : 'hd-tree');
        if (!tree || !secId) return;
        var cur = v === 'algebra' ? HD.cur.alg : HD.cur.hand;
        if (cur === secId) return;
        if (v === 'algebra') HD.cur.alg = secId; else HD.cur.hand = secId;
        var on = tree.querySelector('.hd-sec.on');
        if (on) on.classList.remove('on');
        var next = null;
        var all = tree.querySelectorAll('.hd-sec');
        for (var i = 0; i < all.length; i++) {
          if (all[i].getAttribute('data-sec') === secId) { next = all[i]; break; }
        }
        if (next) next.classList.add('on');
        /* 目录固定之后，当前节可能落在目录框外面 —— 只滚目录自己，不带动整页。 */
        if (next) {
          var nb = next.getBoundingClientRect(), tb = tree.getBoundingClientRect();
          if (nb.top < tb.top + 8) tree.scrollTop += nb.top - tb.top - 8;
          else if (nb.bottom > tb.bottom - 8) tree.scrollTop += nb.bottom - tb.bottom + 8;
        }
        var chId = next ? next.getAttribute('data-ch') : null;
        var chOn = tree.querySelector('.hd-ch.on');
        if (chOn && chOn.getAttribute('data-ch') !== chId) chOn.classList.remove('on');
        if (chId) {
          var cm = tree.querySelector('.hd-ch[data-ch="' + chId + '"]');
          if (cm) cm.classList.add('on');
        }
      },
      /* 章节点点击要落到这一章的第一节；只有「就在本章」时再点才收起。 */
      firstOf: function (v, chId) {
        var doc = v === 'algebra' ? HD.alg : HD.hand;
        var chs = chaptersOf(doc);
        for (var i = 0; i < chs.length; i++) {
          if (chs[i].id === chId) {
            var s0 = (chs[i].sections || [])[0];
            return s0 ? s0.id : null;
          }
        }
        return null;
      },
      chapterOf: function (v, secId) {
        var doc = v === 'algebra' ? HD.alg : HD.hand;
        var chs = chaptersOf(doc);
        for (var i = 0; i < chs.length; i++) {
          var ss = chs[i].sections || [];
          for (var j = 0; j < ss.length; j++) if (ss[j].id === secId) return chs[i].id;
        }
        return null;
      },
      go: function (v, id, opts) {
        /* 往上翻时应该落在上一章的「末尾」，不是它的最后一节开头（整章连续读的直觉）。 */
        HD.endUntil = (opts && opts.end) ? Date.now() + 600 : 0;
        location.hash = '#' + v + '!' + id;
        if (v === 'algebra') renderAlgebra(id); else renderHandout(id);
      },
    },
  };
})();
