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
  /* 注意：HD.hand / HD.alg 里必须存**解析后的数据**，不能存 Promise ——
     findSection / nextSection / 返回条都直接读它，存 Promise 的话它们拿到的是空对象，
     表现是「返回条写成了 sec-3.5 这种 id」、「自动续读不触发」这类静默错误。 */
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
    m = id.match(/^ap([A-D])$/i);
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
    return chs.map(function (ch) {
      var open = HD.open[ch.id] ? ' open' : '';
      var secs = (ch.sections || []).map(function (s) {
        return '<a class="hd-sec' + (s.id === curSec ? ' on' : '') + '" data-sec="' + esc(s.id)
          + '" data-ch="' + esc(ch.id) + '">' + esc(s.title) + '</a>';
      }).join('');
      var badge = '<span class="no">' + esc(badgeOf(ch)) + '</span>';
      return '<div class="hd-ch' + open + '" data-ch="' + esc(ch.id) + '">' + badge
        + '<span>' + esc(ch.title) + '</span></div><div class="hd-secs">' + secs + '</div>';
    }).join('');
  }

  /* ---------------- 缺图占位 + 图锚点 ----------------
     32 张图的实体文件不在本机（01_讲义\assets 不存在）。这里不偷偷换图，
     只把图号与图注显示出来 —— 补图后把文件放进 app/static/figures/ 就会自动出现。 */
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
  function bodyHTML(ch, sec, missing) {
    var subs = (sec.subs || []);
    var subnav = subs.length
      ? '<div class="hd-subnav">' + subs.map(function (x) {
          return '<a data-sub="' + esc(x.id) + '">' + esc(x.title) + '</a>';
        }).join('') + '</div>'
      : '';
    var html = fixFigures(sec.html || '', missing);
    var back = HD.back
      ? '<a class="hd-back" data-back="1">← 返回 ' + esc(HD.back.label) + '</a>'
      : '';
    return back + '<div class="hd-crumb">' + esc(ch.title) + ' / <b>' + esc(sec.title) + '</b></div>'
      + subnav + '<div class="hd-body">' + html + '</div>' + termsBlock(sec)
      + '<div class="hd-end" data-end="' + esc(sec.id) + '">本节到底了 —— 继续往下滚会翻到下一节</div>';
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
      HD.cur.hand = hit.sec.id;
      host.innerHTML = treeHTML(doc, HD.cur.hand);
      main.innerHTML = bodyHTML(hit.ch, hit.sec, doc.missing_images);
      wireImages(main);
      HD.shownAt = Date.now();
      HD.autoFor = '';
      main.scrollTop = 0;
      window.scrollTo(0, 0);
      var stat = doc.stats || {};
      var sub = $('#vsub');
      if (sub) sub.textContent = stat.chapters + ' 章 · ' + stat.sections + ' 节 · 正文 '
        + (stat.chars || 0).toLocaleString() + ' 字';
    }).catch(function (e) {
      main.innerHTML = '<div class="empty sm">讲义读不出来：' + esc(e.message) + '</div>';
    });
  }

  /* 下一节：章内顺序向后找；到章尾就进下一章第一节。没有下一节返回 null。 */
  function nextSection(doc, secId) {
    var chs = chaptersOf(doc);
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

  /* 记住「从哪跳来的」，好给一条返回路径。跨册跳转（讲义 ⇄ 线代）才记。 */
  function rememberBack(targetView) {
    var fromView = (location.hash || '#handout').slice(1).split('!')[0];
    if (fromView === targetView) return;
    var doc = fromView === 'algebra' ? HD.alg : HD.hand;
    var id = fromView === 'algebra' ? HD.cur.alg : HD.cur.hand;
    var hit = doc && id ? findSection(doc, id) : null;
    HD.back = {
      view: fromView,
      anchor: id,
      label: (fromView === 'algebra' ? '线代 · ' : '讲义 · ') + (hit ? hit.sec.title : id),
    };
  }

  /* 滚到底就翻下一节。为什么加 1.2 秒的停留判据：短节一渲染就在底部，
     不加判据会一口气连翻好几节（实测过）。 */
  var scrollTimer = null;
  function onScroll() {
    if (scrollTimer) return;
    scrollTimer = setTimeout(function () {
      scrollTimer = null;
      var v = (location.hash || '').slice(1).split('!')[0];
      if (v !== 'handout' && v !== 'algebra') return;
      if (Date.now() - (HD.shownAt || 0) < 1200) return;
      if (window.innerHeight + window.scrollY < document.body.scrollHeight - 80) return;
      var doc = v === 'handout' ? HD.hand : HD.alg;
      var cur = v === 'handout' ? HD.cur.hand : HD.cur.alg;
      if (!doc || !cur || HD.autoFor === cur) return;
      var nxt = nextSection(doc, cur);
      if (!nxt) return;
      HD.autoFor = cur;
      location.hash = '#' + v + '!' + nxt.sec.id;
      if (v === 'handout') renderHandout(nxt.sec.id); else renderAlgebra(nxt.sec.id);
      window.toast && window.toast('已翻到下一节：' + nxt.sec.title, 'ok');
    }, 260);
  }
  window.addEventListener('scroll', onScroll, { passive: true });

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
      HD.cur.alg = hit.sec.id;
      host.innerHTML = treeHTML(doc, HD.cur.alg);
      main.innerHTML = bodyHTML(hit.ch, hit.sec, []);
      wireImages(main);
      HD.shownAt = Date.now();
      HD.autoFor = '';
      window.scrollTo(0, 0);
    }).catch(function (e) {
      main.innerHTML = '<div class="empty sm">线代读不出来：' + esc(e.message) + '</div>';
    });
  }

  /* ---------------- 交叉引用跳转 ----------------
     §3.2 / 图2.1 / L07 在生成阶段已经落成 <a href="#sec-3-2"> 这类锚点。
     单页应用里 location.hash 被路由占用，所以这里拦截点击、自己翻页。 */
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
      rememberBack(hit.doc === HD.hand ? 'handout' : 'algebra');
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
      rememberBack('algebra');
      location.hash = '#algebra!' + id;
      renderAlgebra(id);
      return;
    }

    // 术语卡之间的交叉引用（讲义原文里 <a class="termref" href="#term-N35">）：
    // 目标卡片可能在**另一章**的文件里（分片后跨文件），所以要全量找一遍再翻章过去。
    if (/^term-/.test(id)) {
      ev.preventDefault();
      var owner = findSectionByMarkup('#handout', '"' + id + '"');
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

  /* ---------------- 工具页 ---------------- */
  function renderTools() {
    var host = $('#tools-checks');
    if (!host || host.dataset.done) return;
    host.dataset.done = '1';
    var rows = [
      ['手写层格式闸', '.venv/Scripts/python.exe scripts/check_content.py'],
      ['讲义装配', '.venv/Scripts/python.exe scripts/build_handout_content.py --check'],
      ['公式渲染', 'node scripts/check_formulas.js'],
      ['讲义 markdown 公式', 'node scripts/check_md_math.js'],
      ['语法', '.venv/Scripts/python.exe -m py_compile app/*.py scripts/*.py'],
      ['前端语法', 'node --check app/static/js/*.js'],
    ];
    host.innerHTML = '<table class="tbl"><thead><tr><th>检查</th><th>命令</th></tr></thead><tbody>'
      + rows.map(function (r) {
        return '<tr><td>' + esc(r[0]) + '</td><td class="mono tiny">' + esc(r[1]) + '</td></tr>';
      }).join('') + '</tbody></table>';
    var d = $('#tools-dossier');
    if (d) d.addEventListener('click', function () { location.href = '/api/export/dossier'; });
  }

  /* ---------------- 对外 ---------------- */
  function show(view, anchor) {
    if (view === 'handout') return renderHandout(anchor || HD.cur.hand);
    if (view === 'algebra') return renderAlgebra(anchor || HD.cur.alg);
    if (view === 'lab1') return renderLab('lab1');
    if (view === 'lab2') return renderLab('lab2');
    if (view === 'tools') { renderTools(); return Promise.resolve(); }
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
    // 目录树：点章展开/收起，点节翻到那一节
    var ch = ev.target.closest ? ev.target.closest('.hd-ch') : null;
    if (ch) {
      var id = ch.getAttribute('data-ch');
      HD.open[id] = !HD.open[id];
      var isAlg = !!ch.closest('#alg-tree');
      if (isAlg) renderAlgebra(HD.cur.alg); else renderHandout(HD.cur.hand);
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
  };
})();
