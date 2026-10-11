/* ==========================================================================
   md.js —— 极简 Markdown 渲染（迭代10）

   为什么自己写：本项目的红线是「不许引入构建链 / 不许发出任何外部请求」，
   marked.js / markdown-it 就算能用也得额外搬资产；而这里只需要讲义正文用的那个子集。
   与 latex.js 的分工：**md.js 负责块与行内语法，$公式$ 交给 LTX**（讲义正文两者混写）。

   支持：标题 / 无序与有序列表 / 引用 / 围栏代码 / 表格 / 分隔线 / 粗体 / 斜体 / 行内代码 / 链接
   不支持（刻意）：HTML 透传（安全）、脚注、嵌套列表两层的缩进语义、任务清单
   ========================================================================== */
window.MD = (function () {
  'use strict';

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  /* 反向转义：把 esc() 过一遍的文本还原成原始字符。
     踩过的坑（迭代20）：inline() 的输入是**已经 esc 过**的文本，而 $…$ 里的 TeX
     要交给 LTX.render，它内部**还会再 esc 一次**。于是 `&` 变成 `&amp;` 再被 LTX
     转成 `&amp;amp;`，矩阵在页面上就显示成 `fx amp; 0  0 amp; fy`。
     只有走 MD.render 这条路才出错：renderFormula() 直接把原始 TeX 交给 LTX，所以
     名词卡里的公式一直是对的 —— 缺陷只在讲义正文里，很容易被漏掉。
     讲义 346 个公式片段里有 56 个受影响，其中 55 个是带 & 的矩阵。 */
  function unesc(s) {
    return String(s == null ? '' : s)
      .replace(/&lt;/g, '<').replace(/&gt;/g, '>')
      .replace(/&quot;/g, '"').replace(/&#39;/g, "'")
      .replace(/&amp;/g, '&');   /* &amp; 必须最后还原，否则 &amp;lt; 会被错解成 < */
  }

  /* 行内：输入是「已经 esc 过」的纯文本 */
  function inline(s) {
    /* 公式：**必须一次扫描、用或分支 `$$…$$|$…$`**。
       踩过的坑（迭代12）：先后跑两条正则（先 $$ 再 $）会出事 ——
       `$f$${x}_{c}$${y}_{c}$` 这种"几个公式紧挨着、中间没有文字"的写法，
       第一遍会把相邻公式的 `$` **误配成 `$$`**；把生成的 <span> 插回字符串后，
       第二遍 `$…$` 又跨过它配对，**把我刚插进去的 HTML 当成公式内容**，
       LTX 一转义就变成页面上可见的一串 `<span class="fx-wrap …">`。
       一次扫描时正则在同一位置先试 `$$` 分支、失败再试 `$` 分支，就不会互相干扰。
       两者都套 `.fx-wrap`：分式/矩阵/根号的样式规则全部写在该作用域里，
       而 LTX.render 只返回裸 span —— 不套就没有样式。 */
    s = s.replace(/\$\$([^$]+)\$\$|\$([^$\n]+)\$/g, function (m, block, inl) {
      const tex = unesc(block !== undefined ? block : inl);
      const html = (window.LTX && window.LTX.render) ? window.LTX.render(tex) : esc(tex);
      return block !== undefined
        ? '<span class="fx-wrap fx-block">' + html + '</span>'
        : '<span class="fx-wrap">' + html + '</span>';
    });
    s = s.replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>');
    s = s.replace(/(^|[^*\w])\*([^*\n]+)\*/g, '$1<i>$2</i>');
    s = s.replace(/`([^`\n]+)`/g, '<code class="t">$1</code>');
    /* 插图：**必须排在链接替换之前** —— 否则 `![alt](src)` 会被链接规则先吃掉，
       正文里就剩下一个孤零零的 `!` 加一条链接。讲义正文的插图靠这条渲染。 */
    s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, function (m, alt, src) {
      if (!/^(https?:\/\/|\/)/i.test(src)) return alt;
      return '<img class="md-img" src="' + esc(src) + '" alt="' + alt + '" loading="lazy">';
    });
    s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, function (m, t, href) {
      /* 只放行 http(s) / 站内相对 / 锚点；javascript: 之类一律降级成纯文本 */
      if (!/^(https?:\/\/|#|\/)/i.test(href)) return t;
      return '<a class="link" href="' + esc(href) + '" target="_blank" rel="noopener noreferrer">' + t + '</a>';
    });
    return s;
  }

  function cells(line) {
    return line.replace(/^\s*\|/, '').replace(/\|\s*$/, '').split('|')
      .map(function (c) { return c.trim(); });
  }

  function block(src) {
    var lines = String(src == null ? '' : src).replace(/\r\n?/g, '\n').split('\n');
    var out = [], list = null, i = 0, m;

    function closeList() { if (list) { out.push('</' + list + '>'); list = null; } }

    while (i < lines.length) {
      var ln = lines[i];

      /* 围栏代码 */
      if (/^\s*```/.test(ln)) {
        var buf = []; i++;
        while (i < lines.length && !/^\s*```/.test(lines[i])) { buf.push(lines[i]); i++; }
        i++; closeList();
        out.push('<pre class="md-pre"><code>' + esc(buf.join('\n')) + '</code></pre>');
        continue;
      }

      if (/^\s*$/.test(ln)) { closeList(); i++; continue; }

      /* 标题：整体下沉一级（页面里已有 h1 页头，正文从 h2 起） */
      if ((m = ln.match(/^(#{1,6})\s+(.*)$/))) {
        closeList();
        var lv = Math.min(m[1].length + 1, 6);
        out.push('<h' + lv + ' class="md-h">' + inline(esc(m[2])) + '</h' + lv + '>');
        i++; continue;
      }

      /* 分隔线 */
      if (/^\s*(-{3,}|\*{3,})\s*$/.test(ln)) { closeList(); out.push('<hr class="md-hr">'); i++; continue; }

      /* 引用 */
      if (/^\s*>/.test(ln)) {
        closeList();
        var q = [];
        while (i < lines.length && /^\s*>/.test(lines[i])) {
          q.push(lines[i].replace(/^\s*>\s?/, '')); i++;
        }
        out.push('<blockquote class="md-q">' + inline(esc(q.join('\n'))).replace(/\n/g, '<br>') + '</blockquote>');
        continue;
      }

      /* 表格：本行含 |，下一行是 |---| 分隔行 */
      if (ln.indexOf('|') >= 0 && i + 1 < lines.length &&
          /^\s*\|?[\s:|-]*-[\s:|-]*\|[\s:|-]*$/.test(lines[i + 1])) {
        var head = cells(ln);
        i += 2;
        var rows = [];
        while (i < lines.length && lines[i].indexOf('|') >= 0 && !/^\s*$/.test(lines[i])) {
          rows.push(cells(lines[i])); i++;
        }
        closeList();
        out.push('<div class="tbl-wrap md-tblwrap"><table class="tbl md-tbl"><thead><tr>' +
          head.map(function (h) { return '<th>' + inline(esc(h)) + '</th>'; }).join('') +
          '</tr></thead><tbody>' +
          rows.map(function (r) {
            return '<tr>' + head.map(function (_, k) {
              return '<td>' + inline(esc(r[k] || '')) + '</td>';
            }).join('') + '</tr>';
          }).join('') + '</tbody></table></div>');
        continue;
      }

      /* 无序 / 有序列表 */
      if ((m = ln.match(/^\s*[-*+]\s+(.*)$/))) {
        if (list !== 'ul') { closeList(); out.push('<ul class="md-ul">'); list = 'ul'; }
        out.push('<li>' + inline(esc(m[1])) + '</li>'); i++; continue;
      }
      if ((m = ln.match(/^\s*\d+[.)]\s+(.*)$/))) {
        if (list !== 'ol') { closeList(); out.push('<ol class="md-ol">'); list = 'ol'; }
        out.push('<li>' + inline(esc(m[1])) + '</li>'); i++; continue;
      }

      closeList();
      out.push('<p class="md-p">' + inline(esc(ln)) + '</p>');
      i++;
    }
    closeList();
    return out.join('');
  }

  return { render: block, inline: inline, esc: esc };
})();