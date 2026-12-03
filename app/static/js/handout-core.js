'use strict';
/* handout.js 拆分第 1/6 片（原文件第 1–148 行，逐字节搬过来）：数据 / 目录树 / 缺图占位（含 IIFE 外壳与共享状态 HD）。
   外壳仍是一个 IIFE —— 拆前这些名字都在同一个闭包里，拆后经 window.HDINT 一片递一片。 */
/* ==========================================================================
   handout.js —— 讲义 / 线性代数 / 实验页（2026-11-28 重构新增）
   数据源：/api/handout（content/讲义/*.html → scripts/build_handout_content.py）
           /api/algebra（content/线性代数/*.html，同一脚本装配）
   为什么单独一个文件：这三页的渲染逻辑与老的单页 app.js 无关（老页面在 A/B/C 三块上），
   写在一起会把 app.js 撑得更大；这里只对外暴露 window.HDVIEW。
   ========================================================================== */
(function () {
  'use strict';
  /* 分片口子（拆分新加）：本片定义的名字从这里交出去，后面的片再取回同名变量。 */
  var I = window.HDINT || (window.HDINT = {});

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

  /* 交出本片定义的名字。 */
  Object.assign(I, {
    $: $, esc: esc, HD: HD, fetchHandout: fetchHandout,
    fetchAlg: fetchAlg, chaptersOf: chaptersOf, findSection: findSection, badgeOf: badgeOf,
    treeHTML: treeHTML, fixFigures: fixFigures, wireImages: wireImages
  });
})();
