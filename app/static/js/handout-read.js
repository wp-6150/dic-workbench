'use strict';
/* handout.js 拆分第 2/6 片（原文件第 149–481 行，逐字节搬过来）：名词卡 / 正文 / 讲义页 / 线性代数页。
   外壳仍是一个 IIFE —— 拆前这些名字都在同一个闭包里，拆后经 window.HDINT 一片递一片。 */
(function () {
  'use strict';
  /* 从 I 取回前面几片定义的名字（拆前它们就在同一个闭包里）。 */
  var I = window.HDINT;
  var $ = I.$, esc = I.esc, HD = I.HD, fetchHandout = I.fetchHandout,
      fetchAlg = I.fetchAlg, chaptersOf = I.chaptersOf, findSection = I.findSection, treeHTML = I.treeHTML,
      fixFigures = I.fixFigures, wireImages = I.wireImages;
  /* ---------------- 名词卡（该节挂的卡，来自 terms.json 手写层） ---------------- */
  function termsOf(secTitle) {
    var terms = (window.STATE && window.STATE.terms) || [];
    var list = terms.items ? terms.items : terms;
    if (!Array.isArray(list)) return [];
    return list.filter(function (t) { return (t.section || '').trim() === (secTitle || '').trim(); });
  }

  function termsBlock(sec) {
    var list = termsOf(sec.title);
    if (!list.length) return '';
    /* 卡片的定义/通俗说里混着 $…$ 与 **粗体**。用 MD.inline 渲染（它按
       $$…$$|$…$ 一次扫描交给 LTX，且要求输入已经 esc 过）；MD 不在时退回纯转义。
       修前这里走的是 window.rich —— 它既不认 $…$，顶层 const 也没挂到 window，
       于是 §2.4 的 12 张卡整段显示 `$P = K[R \\mid t]$`。 */
    function rich(s) {
      if (window.MD && MD.inline) return MD.inline(esc(s));
      return window.rich ? window.rich(s) : esc(s);
    }
    return '<div class="hd-terms"><div class="t">这一节的名词（' + list.length + ' 张）</div>'
      + list.map(function (t) {
        /* 生成层 terms.json 的字段是 def / plain（build_terms.py 输出的规范名）；
           旧代码读的是手写层的中文键「定义」「通俗化解释」，于是卡片只剩标题。
           两个名字都认，兼容旧数据，不再静默丢正文。 */
        var def = t.def || t['定义'] ? rich(t.def || t['定义']) : '';
        var plain = t.plain || t['通俗化解释'] ? rich(t.plain || t['通俗化解释']) : '';
        return '<div class="card-term"><div class="h">' + esc(t.term || t.id)
          + (t.en ? '<span class="en">' + esc(t.en) + '</span>' : '') + '</div>'
          + (def ? '<div class="f"><i>定义</i>' + def + '</div>' : '')
          + (plain ? '<div class="f"><i>通俗说</i>' + plain + '</div>' : '')
          /* 2026-12-07：四问复述入口接到卡上。之前只有后端评分器（/api/learn/recite）
             与一张没有载体的旧界面，71 张卡在页面上无处可答。默认折叠，不占版面。 */
          + '<details class="recite-inline" data-term="' + esc(t.id) + '">'
          + '<summary>复述这张卡（四问 · 离线评分）</summary>'
          + '<div class="rq-grid">'
          + [['q1', '它解决什么问题', '针对什么困难、不用它行不行'],
             ['q2', '它怎样工作', '别人按你说的能自己推一遍'],
             ['q3', '它什么时候会失败', '条件、边界、什么情况下不成立'],
             ['q4', '它怎样迁移到你的课设任务', '挂到你自己的实验 / 数据 / 记录上']]
              .map(function (q) {
                return '<label class="rq"><b>' + q[1] + '</b><i>' + q[2] + '</i>'
                  + '<textarea data-rq="' + q[0] + '" rows="2" placeholder="用自己的话写，照抄卡片不算"></textarea></label>';
              }).join('')
          + '</div><div class="rq-foot"><button type="button" class="btn sm primary" data-rec-go="1">提交复述</button>'
          + '<span class="rq-hint">四项都过才记「已掌握」；评分全在本机算，不联网</span></div>'
          + '<div class="rq-out" hidden></div></details>'
          + '</div>';
      }).join('') + '</div>';
  }

  /* 2026-12-07：route() 在 load() 之前跑，首屏渲染讲义时 STATE.terms 还是空的，
     「这一节的名词」整块不会出现（71 张卡在数据里、页面上 0 张）。
     这里在 bootstrap 到达后补一遍：只插入缺的块，不重画正文、不动滚动位置。 */
  function paintTerms(root) {
    root = root || $('#hd-main');
    if (!root) return;
    var secs = root.querySelectorAll('section.hd-part');
    for (var i = 0; i < secs.length; i++) {
      if (secs[i].querySelector('.hd-terms')) continue;
      var h2 = secs[i].querySelector('h2');
      var html = termsBlock({ title: h2 ? h2.textContent : '' });
      if (html) secs[i].insertAdjacentHTML('beforeend', html);
    }
  }

  /* ---------------- 正文 ---------------- */
  /* 2026-11-29：逐节渲染的 bodyHTML 已由 chapterHTML 取代（整章一次渲染），删掉不再留死代码。 */

  /* 「返回原文」（2026-11-29，决策 6）：凡是跨卷/跨册跳走，都记下从哪一节走的、
     走的时候滚到哪，回来时原样还原。条子固定在正文顶部，滚下去也看得见。 */
  function rememberReturn(label, view, secId) {
    HD.ret = { label: label, view: view, sec: secId, y: window.scrollY || 0 };
  }
  function retBarHTML() {
    if (!HD.ret) return '';
    return '<button type="button" class="hd-ret" data-ret="1">← 返回 ' + esc(HD.ret.label) + '</button>';
  }

  /* 整章一次渲染（2026-11-29，决策 1）：一个人读一章要能连着滚。
     每节一个 <section id="sec-N.M">，标题由这里补（生成数据里的 html 不含 h2），
     锚点仍然是 sec-N.M，所以 §引用 / 术语卡 / 附录入口的老跳法全部照旧。 */
  function chapterHTML(doc, ch, curSecId) {
    var secs = ch.sections || [];
    var miss = doc.missing_images || [];
    var onBack = HD.back && HD.back.secId === ch.id;
    var back = onBack ? '<a class="hd-back" data-back="1">← 返回 ' + esc(HD.back.label) + '</a>' : '';
    if (HD.back && !onBack) HD.back = null;
    var head = retBarHTML() + back + '<div class="hd-crumb"><b>' + esc(ch.title) + '</b></div>';
    var parts = secs.map(function (sec) {
      var subs = sec.subs || [];
      var subnav = subs.length
        ? '<div class="hd-subnav">' + subs.map(function (x) {
            return '<a data-sub="' + esc(x.id) + '">' + esc(x.title) + '</a>';
          }).join('') + '</div>'
        : '';
      return '<section class="hd-part" id="' + esc(sec.id) + '" data-sec="' + esc(sec.id) + '">'
        + '<h2 class="hd-ptitle">' + esc(sec.title) + '</h2>' + subnav
        + '<div class="hd-body">' + fixFigures(sec.html || '', miss) + '</div>'
        + termsBlock(sec) + '</section>';
    }).join('');
    var lastId = secs.length ? secs[secs.length - 1].id : ch.id;
    return head + parts
      /* 2026-11-30：自动翻章已取消，别再写「继续往下滚会翻到下一章」（评审 P1-5） */
      + '<div class="hd-end" data-end="' + esc(lastId) + '">本章读完了</div>';
  }

  /* 滚到某一节：首节回顶，其余滚到该节标题下方一点。 */
  function scrollToSec(secId, smooth) {
    var main = $('#hd-main') || $('#alg-main');
    if (!main) return;
    var el = main.querySelector('.hd-part[id="' + secId + '"]');
    if (!el) return;
    var parts = main.querySelectorAll('.hd-part');
    if (parts.length && parts[0] === el) { window.scrollTo(0, 0); return; }
    /* 不用 scrollIntoView：实测它会与路由取整、平滑动画互相打断，停在该节上方 1200px。
       直接算绝对位置再滚，落点可测（目标节顶边对齐到顶栏下方 88px）。 */
    var want = Math.max(0, Math.round(el.getBoundingClientRect().top + (window.scrollY || 0) - 88));
    window.scrollTo({ top: want, behavior: smooth ? 'smooth' : 'auto' });
    /* 落点会被「图片/字体晚到导致的内容增高」顶偏，所以平滑滚动后连查三次再校正。
       实测：只查一次时目标节顶边跑到视口上方 48px，标题被顶栏盖住。 */
    if (smooth) {
      [300, 800, 1500].forEach(function (ms) {
        setTimeout(function () {
          var d = Math.round(el.getBoundingClientRect().top - 88);
          if (Math.abs(d) > 60) window.scrollTo(0, Math.max(0, Math.round(window.scrollY + d)));
        }, ms);
      });
    }
    el.classList.add('hd-flash');
    setTimeout(function () { el.classList.remove('hd-flash'); }, 1200);
  }

  /* 在已加载的讲义里按 HTML 片段找它属于哪一节（用于跨章节的 term-* 锚点）。 */
  function findSectionByMarkup(needle) {
    var doc = HD.hand;
    if (!doc) return null;
    var chs = chaptersOf(doc);
    for (var i = 0; i < chs.length; i++) {
      var ss = chs[i].sections || [];
      for (var j = 0; j < ss.length; j++) {
        if ((ss[j].html || '').indexOf(needle) >= 0) return ss[j];
        var subs = ss[j].subs || [];
        for (var k = 0; k < subs.length; k++) {
          if ((subs[k].html || '').indexOf(needle) >= 0) return ss[j];
        }
      }
    }
    return null;
  }

  /* ---------------- 讲义页 ---------------- */
  function renderHandout(secId) {
    var host = $('#hd-tree');
    var main = $('#hd-main');
    if (!host || !main) return Promise.resolve();
    return fetchHandout().then(function (doc) {
      var chs = chaptersOf(doc);
      if (!chs.length) {
        host.innerHTML = '';
        main.innerHTML = '<div class="empty sm">' + esc((doc && doc.hint) || '讲义还没生成') + '</div>';
        return;
      }
      var hit = secId ? findSection(doc, secId) : null;
      if (!hit) {
        var ch = chs[0];
        HD.open[ch.id] = true;
        hit = { ch: ch, sec: (ch.sections || [])[0] };
      }
      if (!hit || !hit.sec) { main.innerHTML = '<div class="empty sm">这一章还没有小节</div>'; return; }
      HD.open[hit.ch.id] = true;
      if (hit.ch.kind === 'appendix') HD.apOpen = true;
      HD.cur.hand = hit.sec.id;
      /* 同一章里换小节：只滚动，不重画（整章已经在页面上） */
      if (HD.curCh === hit.ch.id && main.querySelector('.hd-part')) {
        host.innerHTML = treeHTML(doc, HD.cur.hand);
        if (Date.now() < (HD.endUntil || 0)) window.scrollTo(0, document.documentElement.scrollHeight);
        else scrollToSec(hit.sec.id, true);
        return;
      }
      HD.curCh = hit.ch.id;
      host.innerHTML = treeHTML(doc, HD.cur.hand);
      main.innerHTML = chapterHTML(doc, hit.ch, hit.sec.id);
      paintTerms(main);
      wireImages(main);
      /* 2026-11-30（评审 P0-1）：交互图是懒加载的，扫描原本只挂在 hashchange 与点击上，
         首屏直接打开讲义时永远扫不到，画面里一直挂着「未自动载入」。渲染完就主动扫一次。 */
      if (window.ARCHIFY_SCAN) window.ARCHIFY_SCAN();
      main.scrollTop = 0;
      requestAnimationFrame(function () {
        if (Date.now() < (HD.endUntil || 0)) { window.scrollTo(0, document.documentElement.scrollHeight); return; }
        var parts = main.querySelectorAll('.hd-part');
        if (parts.length && parts[0].id === hit.sec.id) window.scrollTo(0, 0);
        else scrollToSec(hit.sec.id, false);
      });
      var stat = doc.stats || {};
      var sub = $('#vsub');
      if (sub) sub.textContent = stat.chapters + ' 篇 · ' + stat.sections + ' 节 · 正文 '
        + (stat.chars || 0).toLocaleString() + ' 字';
    }).catch(function (e) {
      main.innerHTML = '<div class="empty sm">讲义读不出来：' + esc(e.message) + '</div>';
    });
  }

  /* 下一节：章内顺序向后找；到章尾就进下一章第一节。
     2026-11-29：只在同一类（正文 / 附录）里走 —— 第 4 章读完停住，不滚进附录 A。 */
  function nextSection(doc, secId) {
    var chs = sameKindAs(doc, secId);
    var flat = [];
    for (var i = 0; i < chs.length; i++) {
      var ss = chs[i].sections || [];
      for (var j = 0; j < ss.length; j++) flat.push({ ch: chs[i], sec: ss[j] });
    }
    for (var k = 0; k < flat.length - 1; k++) {
      if (flat[k].sec.id === secId) return flat[k + 1];
    }
    return null;
  }

  /* 上一节：与 nextSection 对称，到章首就退到上一章最后一节。没有上一节返回 null。 */
  function prevSection(doc, secId) {
    var chs = sameKindAs(doc, secId);
    var flat = [];
    for (var i = 0; i < chs.length; i++) {
      var ss = chs[i].sections || [];
      for (var j = 0; j < ss.length; j++) flat.push({ ch: chs[i], sec: ss[j] });
    }
    for (var k = 1; k < flat.length; k++) {
      if (flat[k].sec.id === secId) return flat[k - 1];
    }
    return null;
  }

  /* 当前小节所在那一类章（正文 kind=chapter / 附录 kind=appendix）。找不到就返回全部。 */
  function sameKindAs(doc, secId) {
    var chs = chaptersOf(doc);
    for (var i = 0; i < chs.length; i++) {
      var ss = chs[i].sections || [];
      for (var j = 0; j < ss.length; j++) {
        if (ss[j].id === secId) {
          var kind = chs[i].kind || 'chapter';
          return chs.filter(function (c) { return (c.kind || 'chapter') === kind; });
        }
      }
    }
    return chs;
  }

  /* 记住「从哪跳来的」，好给一条返回路径。跨册跳转（讲义 ⇄ 线代）才记。 */
  function rememberBack(targetView, secId) {
    var fromView = (location.hash || '#handout').slice(1).split('!')[0];
    if (fromView === targetView) return;
    var doc = fromView === 'algebra' ? HD.alg : HD.hand;
    var id = fromView === 'algebra' ? HD.cur.alg : HD.cur.hand;
    var hit = doc && id ? findSection(doc, id) : null;
    HD.back = {
      view: fromView,
      anchor: id,
      label: (fromView === 'algebra' ? '线代 · ' : '讲义 · ') + (hit ? hit.sec.title : id),
      secId: secId,
    };
  }

  /* 自动翻节见 chapter-nav.js；视图名统一走 app.js 的 window.currentView()。 */

  /* ---------------- 线性代数页 ---------------- */
  function renderAlgebra(secId) {
    var host = $('#alg-tree');
    var main = $('#alg-main');
    if (!host || !main) return Promise.resolve();
    return fetchAlg().then(function (doc) {
      var chs = chaptersOf(doc);
      if (!chs.length) {
        host.innerHTML = '';
        main.innerHTML = '<div class="empty sm">' + esc((doc && doc.hint) || '线代还没生成') + '</div>';
        return;
      }
      var hit = secId ? findSection(doc, secId) : null;
      if (!hit) { var ch = chs[0]; HD.open[ch.id] = true; hit = { ch: ch, sec: (ch.sections || [])[0] }; }
      if (!hit || !hit.sec) { main.innerHTML = '<div class="empty sm">还没内容</div>'; return; }
      HD.open[hit.ch.id] = true;
      if (hit.ch.kind === 'appendix') HD.apOpen = true;
      HD.cur.alg = hit.sec.id;
      if (HD.curChAlg === hit.ch.id && main.querySelector('.hd-part')) {
        host.innerHTML = treeHTML(doc, HD.cur.alg);
        if (Date.now() < (HD.endUntil || 0)) window.scrollTo(0, document.documentElement.scrollHeight);
        else scrollToSec(hit.sec.id, true);
        return;
      }
      HD.curChAlg = hit.ch.id;
      host.innerHTML = treeHTML(doc, HD.cur.alg);
      main.innerHTML = chapterHTML(doc, hit.ch, hit.sec.id);
      paintTerms(main);
      wireImages(main);
      if (window.ARCHIFY_SCAN) window.ARCHIFY_SCAN();
      requestAnimationFrame(function () {
        if (Date.now() < (HD.endUntil || 0)) { window.scrollTo(0, document.documentElement.scrollHeight); return; }
        var parts = main.querySelectorAll('.hd-part');
        if (parts.length && parts[0].id === hit.sec.id) window.scrollTo(0, 0);
        else scrollToSec(hit.sec.id, false);
      });
    }).catch(function (e) {
      main.innerHTML = '<div class="empty sm">线代读不出来：' + esc(e.message) + '</div>';
    });
  }

  /* 交叉引用已在生成阶段落成锚点；hash 被路由占用，故拦截点击自己翻页。 */
  function onFrameClick(ev) {
    var a = ev.target.closest ? ev.target.closest('a') : null;
    if (!a) return;

    var sub = a.getAttribute('data-sub');
    if (sub) {
      ev.preventDefault();
      var el = document.getElementById(sub);
      if (el) { el.scrollIntoView({ behavior: 'smooth', block: 'start' }); el.classList.add('hd-flash'); }
      return;
    }

    var href = a.getAttribute('href') || '';
    if (href.charAt(0) !== '#') return;
    var id = href.slice(1);

    if (/^sec-/.test(id)) {
      ev.preventDefault();
      /* 跳到别的卷（附录/代码/算例）之前先记下「从哪一节走的」，回来才有地方可回。 */
      var fromSec = HD.cur.hand || HD.cur.alg;
      var fromHit = findSection(document.getElementById('alg-main') === null ? HD.hand : HD.hand, fromSec);
      if (fromHit && fromHit.sec && fromHit.sec.id !== id) {
        rememberReturn(fromHit.sec.title, 'handout', fromSec);
      }
      var hit = null;
      [HD.hand, HD.alg].forEach(function (doc) {
        if (doc && !hit) { var f = findSection(doc, id); if (f) hit = { doc: doc, sec: f }; }
      });
      if (!hit) return;
      rememberBack(hit.doc === HD.hand ? 'handout' : 'algebra', id);
      if (hit.doc === HD.hand) { location.hash = '#handout!' + id; renderHandout(id); }
      else { location.hash = '#algebra!' + id; renderAlgebra(id); }
      return;
    }

    if (/^fig-/.test(id)) {
      ev.preventDefault();
      var fig = document.getElementById(id);
      if (fig) fig.scrollIntoView({ behavior: 'smooth', block: 'center' });
      else window.toast && window.toast('这张图在小节里没有锚点（可能是子节内的图）', 'warn');
      return;
    }

    if (/^L\d{2}/.test(id)) {
      ev.preventDefault();
      rememberBack('algebra', id);
      location.hash = '#algebra!' + id;
      renderAlgebra(id);
      return;
    }

    // 术语卡之间的交叉引用（讲义原文里 <a class="termref" href="#term-N35">）：
    // 目标卡片可能在**另一章**的文件里（分片后跨文件），所以要全量找一遍再翻章过去。
    if (/^term-/.test(id)) {
      ev.preventDefault();
      var here = HD.cur.hand || HD.cur.alg;
      var ownerNow = findSection(doc, here);
      rememberReturn((ownerNow && ownerNow.sec ? ownerNow.sec.title : '刚才那一节'),
                     view === 'algebra' ? 'algebra' : 'handout', here);
      var owner = findSectionByMarkup('id="' + id + '"');
      if (!owner) { window.toast && window.toast('这张名词卡还在原讲义 HTML 里，工作台没解析到', 'warn'); return; }
      location.hash = '#handout!' + owner.id;
      renderHandout(owner.id).then(function () {
        var el = document.getElementById(id);
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });
    }
  }


  /* 交出本片定义的名字。 */
  Object.assign(I, {
    termsOf: termsOf, termsBlock: termsBlock, rememberReturn: rememberReturn, retBarHTML: retBarHTML,
    chapterHTML: chapterHTML, scrollToSec: scrollToSec, findSectionByMarkup: findSectionByMarkup, renderHandout: renderHandout, paintTerms: paintTerms,
    nextSection: nextSection, prevSection: prevSection, sameKindAs: sameKindAs, rememberBack: rememberBack,
    renderAlgebra: renderAlgebra, onFrameClick: onFrameClick
  });
})();
