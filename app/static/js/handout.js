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
    /* 2026-11-29：附录不再与章并列 —— 折成书名下的一个可折叠子分组（用户决策 7）。
       阅读时也不进附录（决策 4，见 nextSection/prevSection 的同 kind 规则）。 */
    var main = [], ap = [];
    chs.forEach(function (ch) { (ch.kind === 'appendix' ? ap : main).push(ch); });
    var html = main.map(rowHTML).join('');
    if (ap.length) {
      html += '<div class="hd-grp' + (HD.apOpen ? ' open' : '') + '" data-grp="ap">'
        + '<span class="caret">▸</span>附录（' + ap.length + ' 篇）</div>'
        + '<div class="hd-apbox' + (HD.apOpen ? '' : ' closed') + '">' + ap.map(rowHTML).join('') + '</div>';
    }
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

  /* 整章一次渲染（2026-11-29，决策 1）：一个人读一章要能连着滚。
     每节一个 <section id="sec-N.M">，标题由这里补（生成数据里的 html 不含 h2），
     锚点仍然是 sec-N.M，所以 §引用 / 术语卡 / 附录入口的老跳法全部照旧。 */
  function chapterHTML(doc, ch, curSecId) {
    var secs = ch.sections || [];
    var miss = doc.missing_images || [];
    var onBack = HD.back && HD.back.secId === ch.id;
    var back = onBack ? '<a class="hd-back" data-back="1">← 返回 ' + esc(HD.back.label) + '</a>' : '';
    if (HD.back && !onBack) HD.back = null;
    var head = back + '<div class="hd-crumb"><b>' + esc(ch.title) + '</b></div>';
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
      + '<div class="hd-end" data-end="' + esc(lastId) + '">本章读完了 —— 继续往下滚会翻到下一章</div>';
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
      main.scrollTop = 0;
      requestAnimationFrame(function () {
        if (Date.now() < (HD.endUntil || 0)) { window.scrollTo(0, document.documentElement.scrollHeight); return; }
        var parts = main.querySelectorAll('.hd-part');
        if (parts.length && parts[0].id === hit.sec.id) window.scrollTo(0, 0);
        else scrollToSec(hit.sec.id, false);
      });
      var stat = doc.stats || {};
      var sub = $('#vsub');
      if (sub) sub.textContent = stat.chapters + ' 章 · ' + stat.sections + ' 节 · 正文 '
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
      var owner = findSectionByMarkup('id="' + id + '"');
      if (!owner) { window.toast && window.toast('这张名词卡还在原讲义 HTML 里，工作台没解析到', 'warn'); return; }
      location.hash = '#handout!' + owner.id;
      renderHandout(owner.id).then(function () {
        var el = document.getElementById(id);
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });
    }
  }

  /* ---------------- 实验页 ----------------
     两件事：① 记录（走已有的 /api/labs，实验一/二用 tags 区分）；
             ② 启动采集（起 pair_capture_v8.py 子进程，日志与会话目录回流）。 */
  function labRecordHTML(lab) {
    if (!lab) {
      return '<div class="card"><div class="card-b"><div class="empty sm">'
        + '这条实验记录还没建 —— 跑一次 <span class="mono">scripts/seed_labs.py</span>' 
        + '或重启服务，会按 decisions 里的口径种下实验一/实验二</div></div></div>';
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
      + '<div class="k">流程</div><div class="v">' + (steps || '<span class="muted">待填</span>') + '</div>'
      + '<div class="k">实验数据</div><div class="v">' + (data || '<span class="muted">待填</span>') + '</div>'
      + '<div class="k">结果与判定</div><div class="v">' + (res || '<span class="muted">待填</span>') + '</div>'
      + '</div></div></div>';
  }

  function capturePanelHTML() {
    return '<div class="card"><div class="card-h"><h2>启动采集</h2>'
      + '<span class="spacer"></span><span class="badge muted" id="cap-badge">未启动</span></div>'
      + '<div class="card-b">'
      + '<div class="cap-grid">'
      + '<div><label>左相机编号</label><input id="cap-left" value="1" inputmode="numeric"></div>'
      + '<div><label>右相机编号</label><input id="cap-right" value="2" inputmode="numeric"></div>'
      + '<div><label>连拍对数</label><input id="cap-pairs" value="15" inputmode="numeric"></div>'
      + '<div><label>间隔（秒）</label><input id="cap-interval" value="1.0"></div>'
      + '<div><label>备注</label><input id="cap-note" value=""></div>'
      + '</div>'
      + '<div class="row mt3"><button class="btn primary" id="cap-start">开始采集</button>'
      + '<button class="btn" id="cap-stop">停止</button>'
      + '<span class="tiny muted">会弹出一个 OpenCV 预览窗口；在里面按 q 可提前结束。采集过程中别动机位。</span></div>'
      + '<div class="cap-stat mt3"><span id="cap-state">读配置中…</span></div>'
      + '<div class="cap-log" id="cap-log">（采集输出会出现在这里）</div>'
      + '</div></div>';
  }

  function sessionsHTML(items) {
    if (!items || !items.length) {
      return '<div class="empty sm">还没有采集会话 —— 上面点「开始采集」，或到 05_标定方案\\data\\runs 下放已有照片</div>';
    }
    return '<div class="cap-sessions">' + items.map(function (s) {
      var when = s.meta && s.meta.created_at ? String(s.meta.created_at).replace('T', ' ') : '';
      return '<div class="cap-sess"><div class="id">' + esc(s.id) + '</div>'
        + '<div class="n">' + s.pairs + ' 对 / ' + s.photos + ' 张</div>'
        + (when ? '<div class="tiny muted">' + esc(when) + '</div>' : '')
        + '<div class="tiny muted" style="word-break:break-all">' + esc(s.dir) + '</div></div>';
    }).join('') + '</div>';
  }

  function renderLab(labId) {
    var host = document.querySelector('.lab-wrap[data-lab="' + labId + '"]');
    if (!host) return Promise.resolve();
    var title = labId === 'lab1' ? '实验一 · 单目标定' : '实验二 · 双目标定';
    host.innerHTML = '<div class="lab-head"><h2>' + title + '</h2>'
      + '<span class="badge muted">记录 + 采集</span>'
      + '<span class="spacer"></span><span class="tiny muted">标定计算在外部跑（MATLAB / OpenCV），本轮只留接口位</span></div>'
      + '<div id="lab-rec-' + labId + '"><div class="empty sm">读取中…</div></div>'
      + capturePanelHTML()
      + '<div class="sec-t"><h2>采集会话</h2><span class="hint">读自拍图程序写出的会话目录</span></div>'
      + '<div class="card"><div class="card-b" id="cap-sessions-' + labId + '"><div class="empty sm">读取中…</div></div></div>';

    // 记录：bootstrap 还没回来时（首屏就是 #lab1）要自己问一次接口，
    // 否则这一块会一直是「还没建」——实测踩过。
    var labs = (window.STATE && window.STATE.labs) || [];
    if (!labs.length) {
      window.API.labs.list().then(function (rows) {
        if (window.STATE) window.STATE.labs = rows;
        var h = document.getElementById('lab-rec-' + labId);
        if (h) h.innerHTML = labRecordHTML(pickLab(labId, rows));
      }).catch(function () { /* 读不到就保持空态 */ });
    }
    var pick = pickLab(labId, labs);
    var recHost = document.getElementById('lab-rec-' + labId);
    if (recHost) recHost.innerHTML = labRecordHTML(pick);

    wireCapture(labId);
    refreshSessions(labId);
    return Promise.resolve();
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

  function wireCapture(labId) {
    var start = document.getElementById('cap-start');
    var stop = document.getElementById('cap-stop');
    if (!start || start.dataset.wired) return;
    start.dataset.wired = '1';
    start.addEventListener('click', function () {
      var body = {
        left: ($('#cap-left') || {}).value,
        right: ($('#cap-right') || {}).value,
        pairs: ($('#cap-pairs') || {}).value,
        interval: ($('#cap-interval') || {}).value,
        note: ($('#cap-note') || {}).value,
      };
      window.API.post('/api/capture/start', body).then(function () {
        window.toast && window.toast('已启动采集 —— 看弹出的预览窗口', 'ok');
        pollCapture(labId, true);
      }).catch(function (e) {
        window.toast && window.toast(e.message, 'err');
      });
    });
    stop.addEventListener('click', function () {
      window.API.post('/api/capture/stop', {}).then(function () {
        window.toast && window.toast('已要求停止', 'ok');
      }).catch(function (e) { window.toast && window.toast(e.message, 'err'); });
    });
    pollCapture(labId, false);
  }

  function paintCap(st) {
    var badge = $('#cap-badge');
    var state = $('#cap-state');
    var log = $('#cap-log');
    if (badge) {
      badge.textContent = st.running ? ('采集中 · ' + st.elapsed + 's') : (st.exit_code == null ? '未启动' : ('已结束（退出码 ' + st.exit_code + '）'));
      badge.className = 'badge ' + (st.running ? 'warn' : (st.exit_code === 0 ? 'ok' : 'muted'));
    }
    if (state) {
      state.textContent = st.config
        ? ('程序：' + st.config.script + (st.script_exists ? '' : '（找不到！）')
           + ' · 输出：' + st.config.out + (st.session ? ' · 本次会话：' + st.session : ''))
        : '';
    }
    if (log) {
      var atBottom = log.scrollTop + log.clientHeight >= log.scrollHeight - 20;
      log.textContent = (st.lines && st.lines.length) ? st.lines.join('\n') : '（采集输出会出现在这里）';
      if (atBottom) log.scrollTop = log.scrollHeight;
    }
  }

  function pollCapture(labId, immediate) {
    if (HD.capTimer) { clearTimeout(HD.capTimer); HD.capTimer = null; }
    var tick = function () {
      window.API.get('/api/capture/state').then(function (st) {
        paintCap(st);
        if (st.running) { HD.capTimer = setTimeout(tick, 1500); }
        else { refreshSessions(labId); }
      }).catch(function () { /* 采集状态读不到不影响页面 */ });
    };
    if (immediate) tick(); else tick();
  }

  function refreshSessions(labId) {
    var host = document.getElementById('cap-sessions-' + labId);
    if (!host) return;
    window.API.get('/api/capture/sessions?limit=12').then(function (d) {
      host.innerHTML = sessionsHTML(d.items || []);
    }).catch(function () {
      host.innerHTML = '<div class="empty sm">会话列表读不出来</div>';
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
    // 目录树：附录分组头只折叠，不导航
    var grp = ev.target.closest ? ev.target.closest('.hd-grp') : null;
    if (grp) {
      HD.apOpen = !HD.apOpen;
      var box = document.getElementById(grp.closest('#alg-tree') ? 'alg-tree' : 'hd-tree');
      var doc = grp.closest('#alg-tree') ? HD.alg : HD.hand;
      if (box) box.innerHTML = treeHTML(doc, grp.closest('#alg-tree') ? HD.cur.alg : HD.cur.hand);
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
