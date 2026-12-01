/* ==========================================================================
   handout.js —— 讲义 / 线性代数 / 实验页（2026-11-28 重构新增）
   数据源：/api/handout（content/讲义/*.html → scripts/build_handout_content.py）
           /api/algebra（content/线性代数/*.html，同一脚本装配）
   为什么单独一个文件：这三页的渲染逻辑与老的单页 app.js 无关（老页面在 A/B/C 三块上），
   写在一起会把 app.js 撑得更大；这里只对外暴露 window.HDVIEW。
   ========================================================================== */
(function () {
  'use strict';

  var $ = function (s, r) { return (r || document).querySelector(s); };
  var esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  };

  var HD = {
    hand: null,          // 讲义数据
    alg: null,           // 线代数据
    open: {},            // 章展开状态
    cur: { hand: '', alg: '' },   // 当前选中的节
    lab: { lab1: null, lab2: null },
    capTimer: null,
  };

  /* ---------------- 数据 ---------------- */
  /* HD.hand / HD.alg 必须是解析后的数据，不能存 Promise：findSection 直接读它。 */
  function fetchHandout() {
    if (HD.hand) return Promise.resolve(HD.hand);
    return window.API.get('/api/handout').then(function (d) { HD.hand = d; return d; });
  }
  function fetchAlg() {
    if (HD.alg) return Promise.resolve(HD.alg);
    return window.API.get('/api/algebra').then(function (d) { HD.alg = d; return d; });
  }

  function chaptersOf(doc) { return (doc && doc.chapters) || []; }

  function findSection(doc, secId) {
    var chs = chaptersOf(doc);
    for (var i = 0; i < chs.length; i++) {
      var ss = chs[i].sections || [];
      for (var j = 0; j < ss.length; j++) if (ss[j].id === secId) return { ch: chs[i], sec: ss[j] };
    }
    // 线代那边跳过来的是**篇号**（L07），不是节 id（L07-def）——目标是"打开这一篇"。
    for (var k = 0; k < chs.length; k++) {
      if (chs[k].id === secId && (chs[k].sections || []).length) {
        return { ch: chs[k], sec: chs[k].sections[0] };
      }
    }
    return null;
  }

  /* 目录树左侧的短徽标：讲义用章号（3）、线代用篇号（L07）、附录用字母（A）。
     不能拿标题前两个字顶 —— 会渲染成「附录 附录 A 新名词总表」这种重复。 */
  function badgeOf(ch) {
    var id = String(ch.id || '');
    var m = id.match(/^L(\d{2})$/);
    if (m) return 'L' + m[1];
    m = id.match(/^ap([A-G])$/i);
    if (m) return m[1].toUpperCase();
    m = id.match(/^ch(\d+)$/);
    if (m) return m[1];
    return ch.no == null ? '' : String(ch.no);
  }

  /* ---------------- 目录树 ---------------- */
  function treeHTML(doc, curSec) {
    var chs = chaptersOf(doc);
    if (!chs.length) {
      return '<div class="empty sm">还没有讲义数据 —— 先跑 '
        + '<span class="mono">scripts/build_handout_content.py</span></div>';
    }
    function rowHTML(ch) {
      var open = HD.open[ch.id] ? ' open' : '';
      var secs = (ch.sections || []).map(function (s) {
        return '<a class="hd-sec' + (s.id === curSec ? ' on' : '') + '" data-sec="' + esc(s.id)
          + '" data-ch="' + esc(ch.id) + '">' + esc(s.title) + '</a>';
      }).join('');
      var badge = '<span class="no">' + esc(badgeOf(ch)) + '</span>';
      var curOn = (ch.sections || []).some(function (s) { return s.id === curSec; }) ? ' on' : '';
      return '<div class="hd-ch' + open + curOn + '" data-ch="' + esc(ch.id) + '">' + badge
        + '<span>' + esc(ch.title) + '</span></div><div class="hd-secs">' + secs + '</div>';
    }
    /* 六分卷（2026-11-29，决策 1）：这本书分成六卷，卷名固定、可折叠；
       每卷下面才是原来的章/节。线代是另一册，这里只放一条跳转，不重复渲染它的目录。 */
    var vols = [['flow', '全过程'], ['text', '讲义正文'], ['alg', '线性代数工具库'],
                ['appendix', '附录'], ['code', '代码'], ['case', '算例']];
    var byVol = {};
    chs.forEach(function (ch) { var v = ch.volume || 'text'; (byVol[v] = byVol[v] || []).push(ch); });
    if (Object.keys(byVol).length <= 1) return chs.map(rowHTML).join('');
    HD.volOpen = HD.volOpen || { flow: true, text: true, alg: false, appendix: false, code: false, case: false };
    var html = '';
    vols.forEach(function (pair) {
      var key = pair[0], name = pair[1];
      var list = byVol[key] || [];
      /* 2026-11-30：这一卷删掉 —— 左侧一级导航已经有「线性代数工具库」入口，
         树里再来一条是重复（用户圈出）。 */
      if (key === 'alg') return;
      if (!list.length) return;
      var open = HD.volOpen[key];
      html += '<div class="hd-vol' + (open ? ' open' : '') + '" data-vol="' + key + '">'
        + '<span class="caret">▸</span>' + esc(name) + '<span class="n">' + list.length + ' 篇</span></div>'
        + '<div class="hd-volbox' + (open ? '' : ' closed') + '">' + list.map(rowHTML).join('') + '</div>';
    });
    return html;
  }

  /* 缺图占位：只显示图号与图注，不偷偷换图。 */
  function fixFigures(html, missing) {
    missing = missing || [];
    return String(html).replace(/<figure[\s\S]*?<\/figure>/g, function (m) {
      var src = (m.match(/src="([^"]+)"/) || [])[1] || '';
      var base = src.split('/').pop();
      var cap = (m.match(/<figcaption[^>]*>([\s\S]*?)<\/figcaption>/) || [])[1] || '';
      var label = cap.replace(/<[^>]+>/g, '').trim();
      var num = (label.match(/图\s*(\d+)\s*[.．]\s*(\d+)/) || []);
      var id = num.length ? ' id="fig-' + num[1] + '-' + num[2] + '"' : '';
      if (base && missing.indexOf(base) >= 0) {
        return '<figure' + id + '><div class="fig-missing"><b>缺图</b> —— ' + esc(label)
          + '<br><span class="tiny">原文件 ' + esc(src) + ' 不在本机；补图后按图号替换即可</span></div>'
          + (label ? '<figcaption>' + label + '</figcaption>' : '') + '</figure>';
      }
      return m.replace('<figure', '<figure' + id);
    });
  }

  /* 图加载失败时换成看得见的占位：浏览器默认只给一个裂图小图标，用户会以为页面坏了。
     这里把图注与原始路径一起写出来，缺哪张一眼就知道。 */
  function wireImages(root) {
    Array.prototype.forEach.call(root.querySelectorAll('img'), function (img) {
      img.addEventListener('error', function () {
        var fig = img.closest ? img.closest('figure') : null;
        var cap = fig ? fig.querySelector('figcaption') : null;
        var box = document.createElement('div');
        box.className = 'fig-missing';
        box.innerHTML = '<b>图未载入</b> —— ' + (cap ? cap.textContent : (img.alt || ''))
          + '<br><span class="tiny">原文件 ' + (img.getAttribute('src') || '') + '</span>';
        if (fig) {
          if (cap) fig.insertBefore(box, cap); else fig.appendChild(box);
          img.remove();
        } else {
          img.parentNode.replaceChild(box, img);
        }
      });
    });
  }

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
    function rich(s) { return window.rich ? window.rich(s) : esc(s); }
    return '<div class="hd-terms"><div class="t">这一节的名词（' + list.length + ' 张）</div>'
      + list.map(function (t) {
        var def = t['定义'] ? rich(t['定义']) : '';
        var plain = t['通俗化解释'] ? rich(t['通俗化解释']) : '';
        return '<div class="card-term"><div class="h">' + esc(t.term || t.id)
          + (t.en ? '<span class="en">' + esc(t.en) + '</span>' : '') + '</div>'
          + (def ? '<div class="f"><i>定义</i>' + def + '</div>' : '')
          + (plain ? '<div class="f"><i>通俗说</i>' + plain + '</div>' : '')
          + '</div>';
      }).join('') + '</div>';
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


  /* ---------------- 实验页（2026-11-29 重做：手动拍照 + 方案上传 + 归档删除） ----------------
     规则见 docs/decisions-ux-editing.md 第 10–15 条：手动单张拍、张数不固定、
     程序只建空文件夹、删除进归档、方案挂在本实验页。 */
  var LAB_TITLE = { lab1: '实验一 · 单目标定', lab2: '实验二 · 双目标定' };

  function labRecordHTML(lab) {
    if (!lab) {
      return '<div class="card"><div class="card-b"><div class="empty sm">'
        + '这条实验还没有记录 —— 点右上角「＋ 新建实验」，名字与标签会自动带上。</div></div></div>';
    }
    var steps = (lab.steps || []).map(function (s, i) {
      var t = typeof s === 'string' ? s : (s['做什么'] || s.what || '');
      var how = typeof s === 'string' ? '' : (s['怎么做'] || s.how || '');
      return '<div class="v">' + (i + 1) + '. ' + esc(t)
        + (how ? '<br><span class="tiny muted">' + esc(how) + '</span>' : '') + '</div>';
    }).join('');
    var data = (lab.data || []).map(function (d) {
      return '<div class="v">' + esc(d['量名'] || d.name || '') + ' = ' + esc(d['值'] || d.value || '')
        + ' ' + esc(d['单位'] || d.unit || '') + '</div>';
    }).join('');
    var res = (lab.results || []).map(function (r) {
      return '<div class="v">' + esc(r['指标'] || r.name || '') + ' = ' + esc(r['值'] || r.value || '')
        + ' <span class="badge ' + (r['判定'] === '通过' ? 'ok' : 'muted') + '">'
        + esc(r['判定'] || r.verdict || '') + '</span></div>';
    }).join('');
    return '<div class="card"><div class="card-b"><div class="lab-rec">'
      + '<div class="k">实验名称</div><div class="v">' + esc(lab.name) + '</div>'
      + '<div class="k">目标</div><div class="v">' + esc(lab.goal || '—') + '</div>'
      + '<div class="k">方法</div><div class="v">' + esc(lab.method || '—') + '</div>'
      + '<div class="k">流程</div><div class="v">' + (steps || '<span class="muted">待填</span>') + '</div>'
      + '<div class="k">实验数据</div><div class="v">' + (data || '<span class="muted">还没有数据：点右上角「编辑」，用「＋ 加一条」填量名 / 数值 / 单位</span>') + '</div>'
      + '<div class="k">结果与判定</div><div class="v">' + (res || '<span class="muted">还没有结果：点右上角「编辑」，用「＋ 加一条」填指标与判定</span>') + '</div>'
      + '</div></div></div>';
  }

  /* 标定三步（2026-11-29，决策 11）：获取相机 → 单目标定 → 双目标定。
     段落顺序由后端强制（跳步会 409），这里只负责把三步摆清楚、把结果填进去。 */
  /* 2026-12-01（修 bug 2b）：实验一/二两块 DOM 同时存在，模板里的裸 id 会撞车——
     document.getElementById 永远命中排在前面的实验一。所有模板 id 一律带 labId 后缀，
     查询串、aria-labelledby 与模板三处同步改。 */
  function calibHTML(st, labId) {
    var d = (st && st.done) || {};
    function mark(ok) { return ok ? '<span class="badge ok">已完成</span>' : '<span class="badge muted">未完成</span>'; }
    return '<div class="sec-t"><h2>标定三步</h2><span class="hint">按顺序做：后一步的输入全来自前一步</span></div>'
      + '<div class="calib3">'
      + '<div class="calib-step"><div class="hd"><b>① 获取相机</b>' + mark(d.cameras) + '</div>'
      + '<p class="tiny muted">确认左右两台相机在本机的编号与分辨率，之后机位、光圈、焦距都不再动。</p>'
      + '<div class="row"><input class="input" id="c1-l-' + labId + '" placeholder="左相机编号" style="width:120px">'
      + '<input class="input" id="c1-r-' + labId + '" placeholder="右相机编号" style="width:120px">'
      + '<button class="btn sm primary" id="c1-save-' + labId + '">记录</button></div></div>'
      + '<div class="calib-step"><div class="hd"><b>② 单目标定（每台各一次）</b>'
      + '<span class="badge ' + (d.mono_L && d.mono_R ? 'ok' : 'muted') + '">L '
      + (d.mono_L ? '✓' : '—') + ' · R ' + (d.mono_R ? '✓' : '—') + '</span></div>'
      + '<p class="tiny muted">一台相机对着标定板拍十几到几十张，解出这台相机的内参与畸变；L、R 各做一次。</p>'
      + '<div class="grid2"><div><label class="tiny">左相机 L</label><br>'
      + '<input class="input" id="c2-lf-' + labId + '" placeholder="fx" style="width:88px">'
      + '<input class="input" id="c2-lc-' + labId + '" placeholder="cx" style="width:88px">'
      + '<input class="input" id="c2-lr-' + labId + '" placeholder="重投影 RMS" style="width:110px">'
      + '<button class="btn sm" id="c2-save-l-' + labId + '">记录 L</button></div>'
      + '<div><label class="tiny">右相机 R</label><br>'
      + '<input class="input" id="c2-rf-' + labId + '" placeholder="fx" style="width:88px">'
      + '<input class="input" id="c2-rc-' + labId + '" placeholder="cx" style="width:88px">'
      + '<input class="input" id="c2-rr-' + labId + '" placeholder="重投影 RMS" style="width:110px">'
      + '<button class="btn sm" id="c2-save-r-' + labId + '">记录 R</button></div></div>'
      + '<p class="tiny muted" id="c2-msg-' + labId + '"></p></div>'
      + '<div class="calib-step"><div class="hd"><b>③ 双目标定</b>' + mark(d.stereo) + '</div>'
      + '<p class="tiny muted">两台相机同时看同一块板，用同一批板位解出右相对左的 R、t 与基线。</p>'
      + '<div class="row"><input class="input" id="c3-base-' + labId + '" placeholder="基线 mm" style="width:110px">'
      + '<input class="input" id="c3-rms-' + labId + '" placeholder="双目 RMS" style="width:110px">'
      + '<button class="btn sm primary" id="c3-save-' + labId + '">记录</button></div>'
      + '<p class="tiny muted" id="c3-msg-' + labId + '"></p></div>'
      + '</div>';
  }

  /* 2026-12-01（修 bug 2a）：实验一/二的 DOM 同时存在时，document 级查找永远命中
     排在前面的实验一 —— 实验二的每个按钮都挂到了别人的节点上。这一层函数一律接收
     host（.lab-wrap[data-lab]），查询只在本视图容器里做。 */
  function wireLabTabs(host, labId) {
    var bar = $('.lab-tabs', host);
    if (!bar || bar.dataset.wired) return;
    bar.dataset.wired = '1';
    var tabs = Array.prototype.slice.call(bar.querySelectorAll('[data-tab]'));
    function show(key) {
      tabs.forEach(function (t) {
        var on = t.getAttribute('data-tab') === key;
        t.classList.toggle('on', on);
        t.setAttribute('aria-selected', on ? 'true' : 'false');
        t.setAttribute('tabindex', on ? '0' : '-1');
      });
      ['rec', 'shots', 'files'].forEach(function (k) {
        var p = $('#lab-pane-' + k + '-' + labId, host);
        if (p) p.classList.toggle('hide', k !== key);
      });
    }
    tabs.forEach(function (t, i) {
      t.addEventListener('click', function () { show(t.getAttribute('data-tab')); });
      t.addEventListener('keydown', function (ev) {
        var d = ev.key === 'ArrowRight' ? 1 : (ev.key === 'ArrowLeft' ? -1 : 0);
        if (!d) return;
        ev.preventDefault();
        var n = tabs[(i + d + tabs.length) % tabs.length];
        show(n.getAttribute('data-tab'));
        n.focus();
      });
    });
  }

  function loadCalib(labId, lab, host) {
    var box = $('#calib-box-' + labId, host);
    if (!box) return;
    if (!lab) { box.innerHTML = '<div class="empty sm">先建记录，再做标定</div>'; return; }
    fetch('/api/calib/' + encodeURIComponent(lab.id)).then(function (r) { return r.json(); })
      .then(function (st) { box.innerHTML = calibHTML(st, labId); wireCalibSteps(lab, host, labId); })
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

  function wireCalibSteps(lab, host, labId) {
    var v = function (id) { var e = $('#' + id + '-' + labId, host); return e ? e.value.trim() : ''; };
    var after = function (r) {
      if (r.ok) loadCalib(labId, lab, host);   // 刷新也得带 labId，否则查不到 #calib-box-<labId>
      else window.toast && window.toast((r.d.detail && r.d.detail.error) || '没记上', 'err');
    };
    var b1 = $('#c1-save-' + labId, host);
    if (b1) b1.addEventListener('click', function () {
      postJSON('/api/calib/' + lab.id + '/cameras',
        { cameras: [{ side: 'L', index: v('c1-l') }, { side: 'R', index: v('c1-r') }] }).then(after);
    });
    var saveMono = function (side) {
      var f = side === 'L' ? 'c2-lf' : 'c2-rf', c = side === 'L' ? 'c2-lc' : 'c2-rc', m = side === 'L' ? 'c2-lr' : 'c2-rr';
      postJSON('/api/calib/' + lab.id + '/mono', { side: side, fx: v(f), cx: v(c), rms: v(m) },
        $('#c2-msg-' + labId, host)).then(after);
    };
    var bl = $('#c2-save-l-' + labId, host), br = $('#c2-save-r-' + labId, host);
    if (bl) bl.addEventListener('click', function () { saveMono('L'); });
    if (br) br.addEventListener('click', function () { saveMono('R'); });
    var b3 = $('#c3-save-' + labId, host);
    if (b3) b3.addEventListener('click', function () {
      postJSON('/api/calib/' + lab.id + '/stereo', { baseline_mm: v('c3-base'), rms: v('c3-rms') },
        $('#c3-msg-' + labId, host)).then(after);
    });
  }

  function capturePanelHTML(lab, labId) {
    var dis = lab ? '' : ' disabled';
    return '<div class="card"><div class="card-h"><h2>照片</h2>'
      + '<span class="spacer"></span><span class="badge muted">单机手动拍照</span></div>'
      + '<div class="card-b">'
      + '<p class="tiny muted" style="margin:0 0 10px">点下面的按钮，程序在照片根目录里建好两个空文件夹：'
      + '<span class="mono">20261129_1430_L</span> 放左相机、<span class="mono">20261129_1430_R</span> 放右相机。'
      + '你自己按快门拍，张数不固定；拍完把照片拷进对应文件夹，下面按目录里的实际张数显示。</p>'
      + '<div class="row"><button class="btn primary" id="cap-new-' + labId + '"' + dis + '>＋ 新建一组照片文件夹</button>'
      + '<span class="tiny muted">根目录读 data/capture.json 的 out</span></div>'
      + '</div></div>';
  }

  function capturesHTML(items) {
    if (!items || !items.length) {
      return '<div class="empty sm">还没有照片文件夹：点上面的「＋ 新建一组照片文件夹」，程序会建好 L / R 两个空目录</div>';
    }
    return '<div class="lab-caps">' + items.map(function (c) {
      return '<div class="lab-cap"><div class="hd mono">' + esc(c.session) + '</div>'
        + '<div class="n">左 ' + (c.shots_l || 0) + ' 张 · 右 ' + (c.shots_r || 0) + ' 张</div>'
        + '<div class="tiny muted" style="word-break:break-all">' + esc(c.dir_l) + '</div>'
        + '<div class="tiny muted" style="word-break:break-all">' + esc(c.dir_r) + '</div>'
        + '<button class="btn sm" data-copen="' + esc(c.id) + '">打开左文件夹</button></div>';
    }).join('') + '</div>';
  }

  function filesHTML(items) {
    if (!items || !items.length) {
      return '<div class="empty sm">还没有上传过方案：点上面的「选择文件」就能传（PDF / Word / Excel / 图片 / Markdown，单个 ≤ 50 MB）</div>';
    }
    return '<div class="lab-files">' + items.map(function (f) {
      var kb = Math.max(1, Math.round((f.bytes || 0) / 1024));
      return '<div class="lab-file"><a class="nm" href="/api/lab-files/' + esc(f.id) + '/download">'
        + esc(f.name) + '</a><span class="tiny muted">' + kb + ' KB · ' + esc(f.created_at || '') + '</span>'
        + '<span class="spacer"></span>'
        + '<button class="btn sm ghost" data-fdel="' + esc(f.id) + '">删除</button></div>';
    }).join('') + '</div>';
  }

  function adminHTML(labId, lab, arch) {
    var show = lab ? lab.name : LAB_TITLE[labId];
    var h = '<div class="lab-head"><h2>' + esc(show) + '</h2>'
      + '<span class="badge ' + (lab ? 'muted' : 'warn') + '">'
      + (lab ? '记录 + 照片 + 方案' : (arch ? '已归档' : '还没建记录')) + '</span>'
      + '<span class="spacer"></span><div class="row tight">';
    if (lab) {
      h += '<button class="btn sm" id="lab-edit-' + labId + '">编辑</button>'
        + '<button class="btn sm ghost" id="lab-arch-' + labId + '">删除</button>';
    } else if (arch) {
      h += '<button class="btn sm primary" id="lab-restore-' + labId + '">恢复这条实验</button>';
    } else {
      h += '<button class="btn sm primary" id="lab-new-' + labId + '">＋ 新建实验</button>';
    }
    return h + '</div></div>';
  }

  function renderLab(labId) {
    var host = document.querySelector('.lab-wrap[data-lab="' + labId + '"]');
    if (!host) return Promise.resolve();
    host.innerHTML = '<div class="empty sm">读取中…</div>';
    var gone = fetch('/api/labs/deleted').then(function (r) { return r.json(); })
      .catch(function () { return []; });
    return Promise.all([window.API.labs.list(), gone]).then(function (res) {
      var labs = res[0] || [];
      if (window.STATE) window.STATE.labs = labs;
      var lab = pickLab(labId, labs);
      var arch = lab ? null : pickArchived(labId, res[1] || []);
      /* 2026-11-30（评审 P1-6）：原来「记录 + 照片 + 方案」只是个徽标，三块内容同屏堆着，
         看着能点其实不能。改成真 Tab：role=tab / tabpanel，左右方向键可切换。 */
      host.innerHTML = adminHTML(labId, lab, arch)
        + '<div class="lab-tabs" role="tablist" aria-label="实验的三块内容">'
        + '<button type="button" role="tab" class="lab-tab on" id="lab-tab-rec-' + labId + '" data-tab="rec" aria-selected="true" tabindex="0">记录</button>'
        + '<button type="button" role="tab" class="lab-tab" id="lab-tab-shots-' + labId + '" data-tab="shots" aria-selected="false" tabindex="-1">照片</button>'
        + '<button type="button" role="tab" class="lab-tab" id="lab-tab-files-' + labId + '" data-tab="files" aria-selected="false" tabindex="-1">方案</button>'
        + '</div>'
        + '<div class="lab-pane" id="lab-pane-rec-' + labId + '" role="tabpanel" aria-labelledby="lab-tab-rec-' + labId + '">'
        + '<div id="lab-rec-' + labId + '">' + labRecordHTML(lab) + '</div>'
        + '<div id="calib-box-' + labId + '"><div class="empty sm">读取中…</div></div>'
        + '</div>'
        + '<div class="lab-pane hide" id="lab-pane-shots-' + labId + '" role="tabpanel" aria-labelledby="lab-tab-shots-' + labId + '">'
        + capturePanelHTML(lab, labId)
        + '<div class="sec-t"><h2>照片分组</h2><span class="hint">每组一对空文件夹，张数按目录实时数</span></div>'
        + '<div class="card"><div class="card-b" id="cap-list-' + labId + '"><div class="empty sm">读取中…</div></div></div>'
        + '</div>'
        + '<div class="lab-pane hide" id="lab-pane-files-' + labId + '" role="tabpanel" aria-labelledby="lab-tab-files-' + labId + '">'
        + '<div class="sec-t"><h2>实验方案</h2><span class="hint">PDF / Word / Excel / PPT / 图片 / Markdown，单个 ≤ 50 MB</span></div>'
        + '<div class="card"><div class="card-b">'
        + '<div class="row"><input type="file" id="lab-file-in-' + labId + '" multiple'
        + ' accept=".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.png,.jpg,.jpeg,.webp,.md,.txt"'
        + (lab ? '' : ' disabled') + '><span class="tiny muted" id="lab-file-msg-' + labId + '"></span></div>'
        + '<div id="lab-file-list-' + labId + '" class="mt3"><div class="empty sm">读取中…</div></div>'
        + '</div></div>'
        + '</div>';
      loadCalib(labId, lab, host);
      wireLabAdmin(labId, lab, arch, host);
      wireLabTabs(host, labId);
      wireCaptures(labId, lab, host);
      wireFiles(labId, lab, host);
    }).catch(function (e) {
      host.innerHTML = '<div class="empty sm">实验页读不出来：' + esc(e.message) + '</div>';
    });
  }

  /* 实验一/二 在 lab 表里用 tags 区分（['lab1'] / ['lab2']），名字是兜底。 */
  function pickLab(labId, labs) {
    var hit = null;
    (labs || []).forEach(function (l) {
      var tags = (l.tags || []).map(String);
      if (tags.indexOf(labId) >= 0) hit = l;
    });
    if (hit) return hit;
    var prefix = labId === 'lab1' ? '实验一' : '实验二';
    return (labs || []).filter(function (l) { return (l.name || '').indexOf(prefix) >= 0; })[0] || null;
  }

  function pickArchived(labId, rows) {
    var prefix = labId === 'lab1' ? '实验一' : '实验二';
    var hit = null;
    (rows || []).forEach(function (r) {
      var tags = (r.tags || '').toString();
      var nm = r.name || '';
      if (tags.indexOf(labId) >= 0 || nm.indexOf(prefix) >= 0) hit = r;
    });
    return hit;
  }

  function wireLabAdmin(labId, lab, arch, host) {
    var bNew = $('#lab-new-' + labId, host);
    if (bNew) bNew.addEventListener('click', function () {
      if (!window.openLab) { console.warn('openLab 未导出：app.js 没把 openLab 挂到 window'); return; }
      window.openLab(null, (lab && lab.part) || 'A');
      var tags = document.getElementById('f-tags');
      var name = document.getElementById('f-name');
      if (tags) tags.value = labId;
      if (name && !name.value) name.value = (labId === 'lab1' ? '实验一：' : '实验二：');
    });
    var bEdit = $('#lab-edit-' + labId, host);
    if (bEdit) bEdit.addEventListener('click', function () {
      if (!window.openLab) { console.warn('openLab 未导出：app.js 没把 openLab 挂到 window'); return; }
      window.openLab(lab, lab.part || 'A');
    });
    var bArch = $('#lab-arch-' + labId, host);
    if (bArch) bArch.addEventListener('click', function () {
      if (!window.confirm('把「' + lab.name + '」归档？\n归档后这条实验从列表消失，但可以在本页恢复。')) return;
      fetch('/api/labs/' + encodeURIComponent(lab.id), { method: 'DELETE' })
        .then(function (r) { return r.json(); })
        .then(function () {
          window.toast && window.toast('已归档，可在本页恢复', 'ok');
          renderLab(labId);
        }).catch(function (e) { window.toast && window.toast(String(e), 'err'); });
    });
    var bRes = $('#lab-restore-' + labId, host);
    if (bRes && arch) bRes.addEventListener('click', function () {
      fetch('/api/labs/' + encodeURIComponent(arch.id) + '/restore', { method: 'POST' })
        .then(function (r) { return r.json(); })
        .then(function () {
          window.toast && window.toast('已恢复', 'ok');
          renderLab(labId);
        }).catch(function (e) { window.toast && window.toast(String(e), 'err'); });
    });
  }

  function loadCaptures(labId, lab, host) {
    var box = $('#cap-list-' + labId, host);
    if (!box) return;
    if (!lab) { box.innerHTML = '<div class="empty sm">先建记录，再建照片文件夹</div>'; return; }
    fetch('/api/labs/' + encodeURIComponent(lab.id) + '/captures')
      .then(function (r) { return r.json(); })
      .then(function (rows) { box.innerHTML = capturesHTML(rows || []); })
      .catch(function () { box.innerHTML = '<div class="empty sm">照片分组读不出来</div>'; });
  }

  function wireCaptures(labId, lab, host) {
    loadCaptures(labId, lab, host);
    var b = $('#cap-new-' + labId, host);
    if (!b || !lab) return;
    b.addEventListener('click', function () {
      b.disabled = true;
      fetch('/api/labs/' + encodeURIComponent(lab.id) + '/captures', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}'
      }).then(function (r) { return r.json(); }).then(function (d) {
        b.disabled = false;
        window.toast && window.toast('已建好 ' + d.session + '_L / _R', 'ok');
        loadCaptures(labId, lab, host);
      }).catch(function (e) { b.disabled = false; window.toast && window.toast(String(e), 'err'); });
    });
    document.addEventListener('click', function (ev) {
      var op = ev.target.closest ? ev.target.closest('[data-copen]') : null;
      if (!op) return;
      fetch('/api/labs/captures/' + encodeURIComponent(op.getAttribute('data-copen')) + '/open', { method: 'POST' })
        .then(function (r) { return r.json(); })
        .then(function (d) { window.toast && window.toast('已打开 ' + (d.opened || ''), 'ok'); })
        .catch(function (e) { window.toast && window.toast(String(e), 'err'); });
    });
  }

  function loadFiles(lab, host, labId) {
    var box = $('#lab-file-list-' + labId, host);
    if (!box) return;
    if (!lab) { box.innerHTML = '<div class="empty sm">先建记录，再传方案</div>'; return; }
    fetch('/api/labs/' + encodeURIComponent(lab.id) + '/files')
      .then(function (r) { return r.json(); })
      .then(function (rows) { box.innerHTML = filesHTML(rows || []); })
      .catch(function () { box.innerHTML = '<div class="empty sm">方案列表读不出来</div>'; });
  }

  function wireFiles(labId, lab, host) {
    loadFiles(lab, host, labId);
    var inp = $('#lab-file-in-' + labId, host);
    if (!inp || !lab) return;
    /* 一次选择里可能有多个文件：按顺序一个个传。
       2026-11-29 实测踩过：原来只传第一个、还去重置 inp.files，结果同一个文件被传了两遍。 */
    var busy = false;
    inp.addEventListener('change', function () {
      if (busy) return;
      var files = Array.prototype.slice.call(inp.files || []);
      if (!files.length) return;
      busy = true;
      inp.disabled = true;
      var msg = $('#lab-file-msg-' + labId, host);
      var i = 0;
      var next = function () {
        if (i >= files.length) {
          busy = false;
          inp.disabled = false;
          inp.value = '';
          loadFiles(lab, host, labId);
          return;
        }
        var one = files[i++];
        var body = new FormData();
        body.append('file', one);
        if (msg) msg.textContent = '上传 ' + one.name + '（' + i + '/' + files.length + '）…';
        fetch('/api/labs/' + encodeURIComponent(lab.id) + '/files', { method: 'POST', body: body })
          .then(function (r) { return r.json(); })
          .then(function (d) {
            if (msg) {
              msg.textContent = d.ok ? ('已上传 ' + d.name)
                : ((d.detail && d.detail.error) || '上传失败');
            }
            next();
          })
          .catch(function (e) {
            if (msg) msg.textContent = '上传失败：' + e;
            next();
          });
      };
      next();
    });
    document.addEventListener('click', function (ev) {
      var del = ev.target.closest ? ev.target.closest('[data-fdel]') : null;
      if (!del) return;
      fetch('/api/lab-files/' + encodeURIComponent(del.getAttribute('data-fdel')), { method: 'DELETE' })
        .then(function (r) { return r.json(); })
        .then(function () { loadFiles(lab, host, labId); })
        .catch(function (e) { window.toast && window.toast(String(e), 'err'); });
    });
  }

  /* ---------------- 对外 ---------------- */
  function show(view, anchor) {
    if (view === 'handout') return renderHandout(anchor || HD.cur.hand);
    if (view === 'algebra') return renderAlgebra(anchor || HD.cur.alg);
    if (view === 'lab1') return renderLab('lab1');
    if (view === 'lab2') return renderLab('lab2');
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
