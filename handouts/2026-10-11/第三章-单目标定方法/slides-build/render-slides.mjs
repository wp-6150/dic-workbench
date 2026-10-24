#!/usr/bin/env node
// render-slides.mjs <input.md> <output.html> [--check] [--pdf]
// 单文件离线幻灯片渲染器：Markdown 子集 + 7 版式 + 图片 base64 内联 + 逐页备注 + KaTeX 内嵌。
// 主题样式外置在 theme-a.css，渲染时读入并内联；底稿不许自带 <style>。
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
import { execFileSync } from 'node:child_process';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const THEME_FILE = path.join(HERE, 'theme-a.css');
const KATEX_DIR = process.env.KATEX_DIR || 'D:/DSH/.dsh/profiles/desktop/node_modules/katex';
const EDGE = process.env.EDGE_PATH || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const require = createRequire(import.meta.url);
const katex = require(path.join(KATEX_DIR, 'dist', 'katex.js'));

const BT = '\u0060';
const FENCE = BT + BT + BT;
const LAYOUTS = ['cover', 'process', 'formula', 'bullets', 'figure', 'table', 'closing'];
const MIME = { '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.gif': 'image/gif' };

let WARN = [];
function warn(msg) { WARN.push(msg); console.error('warn: ' + msg); }

function esc(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

// 允许保留的简单内联标签（<small> <br> <b> <i> ...）
// 不含 <div>/<span>：SLIDES-SPEC §12.10 禁止拿它们手工排版，这里也不放行，
// 否则会出现「文档禁止但能跑」的底稿。
function restoreTags(s) {
  return s.replace(/&lt;(\/?)(small|br|b|i|em|strong|sub|sup|u|mark|abbr|code)([^&<>]*)&gt;/gi, '<$1$2$3>');
}

function tex(src, display) {
  let html;
  try {
    html = katex.renderToString(src, { displayMode: !!display, throwOnError: false, strict: 'ignore', output: 'html' });
  } catch (e) {
    warn('公式渲染失败：' + src);
    return '<code class="math-err">' + esc(src) + '</code>';
  }
  // 块公式与行内公式都要查：KaTeX 在 throwOnError:false 下不会抛异常，
  // 而是把原文塞进 <span class="katex-error"> 里原样输出 —— 屏幕上就是一坨 LaTeX 源码。
  // 之前只查了行内，附录 A-4 整块公式因为一个多余的 \right 变成乱码却一路绿灯（已踩过）。
  if (/katex-error/.test(html)) {
    warn('公式有语法错误（KaTeX 拒绝渲染，会原样印出 LaTeX 源码）：' + String(src).replace(/\s+/g, ' ').slice(0, 120));
  }
  if (display && html.indexOf('katex-tag') >= 0) html = html.replace('class="katex-display"', 'class="katex-display has-tag"');
  return html;
}

// 行内：行内代码 -> 行内公式 -> 转义 -> 白名单标签 -> 粗体/斜体
function inline(text) {
  const slots = [];
  const stash = (html) => { slots.push(html); return '\u0000' + (slots.length - 1) + '\u0000'; };
  let s = String(text);
  s = s.replace(new RegExp(BT + '([^' + BT + ']+)' + BT, 'g'), (m, c) => stash('<code>' + esc(c) + '</code>'));
  s = s.replace(/(^|[^\\$])\$([^$\n]+?)\$/g, (m, pre, expr) => pre + stash(tex(expr.trim(), false)));
  s = esc(s);
  s = restoreTags(s);
  s = s.replace(/\*\*([^*]+?)\*\*/g, '<strong>$1</strong>');
  s = s.replace(/(^|[^*\w])\*([^*\n]+?)\*/g, '$1<em>$2</em>');
  return s.replace(/\u0000(\d+)\u0000/g, (m, i) => slots[+i]);
}

function isTableSep(line) {
  return /^\s*\|?(\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$/.test(line);
}

function splitRow(line) {
  let t = line.trim();
  if (t.charAt(0) === '|') t = t.slice(1);
  if (t.charAt(t.length - 1) === '|') t = t.slice(0, -1);
  return t.split('|').map((c) => c.trim());
}

const HEADING = /^(#{1,3})\s+(.+)$/;
const LIST_ITEM = /^[-*]\s+/;
const IMAGE_LINE = /^!\[([^\]]*)\]\(([^)\s]+)\)$/;

// ---- 图片：按底稿 md 所在目录解析，读成 base64 data URI（单文件离线）----
function inlineImage(src, mdDir) {
  const file = path.resolve(mdDir, src);
  if (!fs.existsSync(file)) throw new Error('图片不存在：' + src + '（解析为 ' + file + '）');
  const ext = path.extname(file).toLowerCase();
  const mime = MIME[ext];
  if (!mime) throw new Error('不支持的图片格式 ' + ext + '（' + file + '）；仅支持 png/jpg/jpeg/webp/gif');
  return 'data:' + mime + ';base64,' + fs.readFileSync(file).toString('base64');
}

// ---- 版式指令 / 备注：取自 HTML 注释 ----
function extractMeta(text) {
  const meta = { layout: '', appendix: false, notes: [], section: '' };
  const rest = text.replace(/<!--([\s\S]*?)-->/g, (m, body) => {
    const s = body.trim();
    const nl = /^(?:备注|NOTE|Notes)\s*[:：]\s*([\s\S]*)$/.exec(s);
    if (nl) {
      nl[1].split(/\n/).forEach((ln) => { if (ln.trim()) meta.notes.push(ln.trim()); });
      return '';
    }
    const lm = /^(?:layout|LAYOUT)\s*[:：]\s*([A-Za-z]+)$/.exec(s);
    if (lm) {
      const v = lm[1].toLowerCase();
      if (LAYOUTS.indexOf(v) < 0) warn('未知 layout「' + v + '」，已按 bullets 处理（可用：' + LAYOUTS.join('/') + '）');
      else meta.layout = v;
      return '';
    }
    const am = /^(?:appendix|APPENDIX)\s*[:：]\s*([01])$/.exec(s);
    if (am) { meta.appendix = am[1] === '1'; return ''; }
    const sm = /^(?:section|SECTION)\s*[:：]\s*(.+)$/.exec(s);
    if (sm) { meta.section = sm[1].trim(); return ''; }
    warn('忽略未识别的注释：' + s.slice(0, 40).replace(/\n/g, ' '));
    return '';
  });
  return { meta, text: rest };
}

// ---- 单页 md -> block 数组 ----
function parseBlocks(lines, mdDir) {
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const t = lines[i].trim();
    if (!t) { i++; continue; }

    if (t.indexOf(FENCE) === 0) {
      const buf = [];
      i++;
      while (i < lines.length && lines[i].trim().indexOf(FENCE) !== 0) { buf.push(lines[i]); i++; }
      i++;
      out.push({ t: 'pre', html: '<pre><code>' + esc(buf.join('\n')) + '</code></pre>' });
      continue;
    }

    if (t.indexOf('$$') === 0) {
      if (t.length > 4 && t.slice(-2) === '$$') {
        out.push({ t: 'display', html: tex(t.slice(2, -2).trim(), true) });
        i++;
        continue;
      }
      const buf = [];
      i++;
      while (i < lines.length) {
        const l = lines[i].trim();
        if (l.slice(-2) === '$$') { buf.push(l.slice(0, -2)); i++; break; }
        buf.push(lines[i]); i++;
      }
      out.push({ t: 'display', html: tex(buf.join('\n').trim(), true) });
      continue;
    }

    const im = IMAGE_LINE.exec(t);
    if (im) {
      const uri = inlineImage(im[2], mdDir);
      out.push({
        t: 'figure',
        html: '<figure><img src="' + uri + '" alt="' + esc(im[1]).replace(/"/g, '&quot;') + '">' +
          (im[1] ? '<figcaption>' + inline(im[1]) + '</figcaption>' : '') + '</figure>'
      });
      i++;
      continue;
    }

    const hm = HEADING.exec(t);
    if (hm) {
      const lv = hm[1].length;
      out.push({ t: 'h' + lv, inline: inline(hm[2]) });
      i++;
      continue;
    }

    if (t.charAt(0) === '>') {
      const buf = [];
      while (i < lines.length && lines[i].trim().charAt(0) === '>') {
        buf.push(lines[i].trim().replace(/^>\s?/, ''));
        i++;
      }
      out.push({ t: 'quote', html: inline(buf.join(' ')) });
      continue;
    }

    if (LIST_ITEM.test(t)) {
      const items = [];
      while (i < lines.length && LIST_ITEM.test(lines[i].trim())) {
        items.push(inline(lines[i].trim().replace(LIST_ITEM, '')));
        i++;
      }
      out.push({ t: 'ul', items: items });
      continue;
    }

    if (t.indexOf('|') >= 0 && i + 1 < lines.length && isTableSep(lines[i + 1])) {
      const head = splitRow(lines[i]);
      i += 2;
      const rows = [];
      while (i < lines.length && lines[i].trim().indexOf('|') >= 0) { rows.push(splitRow(lines[i])); i++; }
      let html = '<table><thead><tr>' + head.map((c) => '<th>' + inline(c) + '</th>').join('') + '</tr></thead><tbody>';
      rows.forEach((r) => { html += '<tr>' + r.map((c) => '<td>' + inline(c) + '</td>').join('') + '</tr>'; });
      out.push({ t: 'table', html: html + '</tbody></table>' });
      continue;
    }

    const buf = [];
    while (i < lines.length) {
      const u = lines[i].trim();
      if (!u || u === '---' || u.indexOf(FENCE) === 0 || u.indexOf('$$') === 0) break;
      if (u.charAt(0) === '>' || LIST_ITEM.test(u) || HEADING.test(u) || IMAGE_LINE.test(u)) break;
      if (u.indexOf('|') >= 0 && i + 1 < lines.length && isTableSep(lines[i + 1])) break;
      buf.push(u); i++;
    }
    const text = buf.join(' ');
    if (!text) continue;
    // cover 版式要「一行一段」（副标题与说明行分别排版），故记住原始行；
    // 其余版式照旧把它们合并成一段。
    out.push({ t: 'para', lines: buf.slice(), html: inline(text),
      foot: /^<small>[\s\S]*<\/small>$/.test(text) });
  }
  return out;
}

function renderBlock(b) {
  if (b.t === 'h1' || b.t === 'h2' || b.t === 'h3') return '<' + b.t + '>' + b.inline + '</' + b.t + '>';
  if (b.t === 'para') return '<p' + (b.foot ? ' class="foot"' : '') + '>' + b.html + '</p>';
  if (b.t === 'display') return b.html;
  if (b.t === 'quote') return '<div class="note">' + b.html + '</div>';
  if (b.t === 'ul') return '<ul data-n="' + b.items.length + '">' + b.items.map((x) => '<li>' + x + '</li>').join('') + '</ul>';
  if (b.t === 'table' || b.t === 'pre' || b.t === 'figure') return b.html;
  return '';
}

function pad2(n) { return (n < 10 ? '0' : '') + n; }

// 页标题纯文本（底部栏左端用）：第一个 h1/h2/h3，剥标签取文字
function pageTitle(blocks) {
  const b = blocks.find((x) => x.t === 'h1' || x.t === 'h2' || x.t === 'h3');
  if (!b) return '';
  return String(b.inline).replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim();
}

// ---- 版式合成：每种版式 = 有序部件表 ----
const PARTS = {
  cover: ['h1title', 'rule', 'sub', 'note', 'restNotPara'],
  process: ['head', 'para', 'proc', 'restNotParaUl'],
  formula: ['head', 'stack', 'ul', 'para', 'quote'],
  figure: ['head', 'fig', 'ul', 'para', 'quote'],
  table: ['head', 'table', 'para', 'ul', 'quote'],
  closing: ['head', 'drule', 'ul', 'para', 'quote', 'display', 'back'],
  bullets: ['head', 'restAll']
};

function compose(layout, blocks) {
  let title = null;
  const rest = [];
  blocks.forEach((b) => { if (!title && (b.t === 'h1' || b.t === 'h2')) title = b; else rest.push(b); });
  const of = (k) => rest.filter((b) => b.t === k);
  const T = title ? title.inline : '';
  const HEAD = [];   // 标题留 section 顶部，不参与 .body 的空白分配
  const O = [];
  const dump = (a) => a.forEach((b) => O.push(renderBlock(b)));

  (PARTS[layout] || PARTS.bullets).forEach((part) => {
    if (part === 'all') return dump(blocks);
    if (part === 'restAll') return dump(rest);
    if (part === 'head') return void (title && HEAD.push('<h2>' + T + '</h2>'));
    if (part === 'h1title') return void HEAD.push('<h1 class="cover-title">' + T + '</h1>');
    if (part === 'rule') return void O.push('<div class="cover-rule"></div>');
    if (part === 'drule') return void O.push('<div class="close-rule"></div>');
    if (part === 'back') return void O.push('<div class="close-back">回到开篇</div>');
    if (part === 'sub' || part === 'note') {
      // 封面两行（副标题 / 说明行）各自成段，不合并：合并会把两句粘成一句
      const flat = [];
      of('para').forEach((b) => (b.lines || [b.html]).forEach((ln) => flat.push(inline(ln))));
      const html = flat[part === 'sub' ? 0 : 1];
      return void (html && O.push('<p class="cover-' + part + '">' + html + '</p>'));
    }
    if (part === 'restNotPara') return dump(rest.filter((b) => b.t !== 'para'));
    if (part === 'restNotParaUl') return dump(rest.filter((b) => b.t !== 'para' && b.t !== 'ul'));
    if (part === 'para') return dump(of('para'));
    if (part === 'quote') return dump(of('quote'));
    if (part === 'display') return dump(of('display'));
    if (part === 'ul') { const ul = of('ul')[0]; return void (ul && O.push(renderBlock(ul))); }
    if (part === 'table') { const tb = of('table')[0]; return void (tb && O.push(tb.html)); }
    if (part === 'stack' || part === 'fig') {
      const bs = of(part === 'stack' ? 'display' : 'figure');
      if (!bs.length) return;
      const cls = part === 'stack' ? 'math-stack' : 'fig-wrap';
      return void O.push('<div class="' + cls + '">' + bs.map((b) => b.html).join('') + '</div>');
    }
    if (part === 'proc') {
      const ul = of('ul')[0];
      if (!ul) return;
      let row = '<div class="proc-row">';
      ul.items.forEach((it, k) => {
        const p = it.split('｜');
        if (k) row += '<div class="proc-arrow"></div>';
        row += '<div class="proc-node"><span class="proc-idx">' + pad2(k + 1) + '</span>' +
          '<div class="proc-t">' + p[0] + '</div>' +
          (p.length > 1 ? '<div class="proc-d">' + p.slice(1).join('｜') + '</div>' : '') + '</div>';
      });
      O.push(row + '</div>');
    }
  });
  // 按「块种类」核对：某种块在底稿里有、但该版式的部件表消费不到，就是「写了却不显示」。
  // 必须大声报，否则会被静默吞掉（附录的适用前提引用块就这样丢过一次）。
  const TYPES = ['h', 'para', 'ul', 'table', 'display', 'quote', 'figure', 'pre'];
  const has = {};
  // 标题块的 t 是 h1/h2/h3，统一归到 'h'
  blocks.forEach((b) => { const k = /^h[1-3]$/.test(b.t) ? 'h' : b.t; has[k] = (has[k] || 0) + 1; });
  const takes = {
    h: PARTS[layout].some((x) => ['head', 'h1title', 'all', 'restAll', 'restNotPara', 'restNotParaUl'].includes(x)),
    para: PARTS[layout].some((x) => ['para', 'sub', 'note', 'all', 'restAll', 'restNotParaUl'].includes(x)),
    ul: (() => {
      // proc 版式拿第一个 ul 当流程节点；'ul' 部件消费第二个；restAll 消费全部。
      let cap = 0;
      if (PARTS[layout].includes('proc')) cap += 1;
      if (PARTS[layout].includes('ul')) cap += 1;
      const canAll = PARTS[layout].some((x) => ['all', 'restAll'].includes(x));
      return canAll ? true : cap >= (has.ul || 0);
    })(),
    table: PARTS[layout].some((x) => ['table', 'all', 'restAll', 'restNotPara', 'restNotParaUl'].includes(x)),
    display: PARTS[layout].some((x) => ['stack', 'display', 'all', 'restAll', 'restNotPara', 'restNotParaUl'].includes(x)),
    // 'quote' 部件只消费第一个引用块；多个引用块时后面的会丢
    quote: (() => {
      if (PARTS[layout].some((x) => ['all', 'restAll', 'restNotPara', 'restNotParaUl'].includes(x))) return true;
      const cap = PARTS[layout].includes('quote') ? 1 : 0;
      return cap >= (has.quote || 0);
    })(),
    figure: PARTS[layout].some((x) => ['fig', 'all', 'restAll', 'restNotPara', 'restNotParaUl'].includes(x)),
    pre: PARTS[layout].some((x) => ['all', 'restAll', 'restNotPara', 'restNotParaUl'].includes(x))
  };
  const dropped = TYPES.filter((t) => has[t] && !takes[t]);
  if (process.env.DEBUG_BLOCKS) console.error('DBG layout=' + layout + ' has=' + JSON.stringify(has) + ' dropped=' + JSON.stringify(dropped));
  if (dropped.length) {
    warn('版式 ' + layout + ' 丢掉了这些块（底稿写了但页面不显示）：'
      + dropped.map((t) => t + '×' + has[t]).join(', '));
  }
  return { head: HEAD.join('\n'), body: O.join('\n') };
}

// ---- 切页（复刻旧版语义：首个非空行是 front-matter 时跳过，--- 为分页符）----
function parseSlides(lines) {
  const slides = [];
  let out = [];
  const flush = () => { slides.push(out.join('\n')); out = []; };
  let i = 0;
  for (let k = 0; k < lines.length; k++) {
    if (lines[k].trim() === '') continue;
    if (lines[k].trim() === '---') {
      let closed = -1;
      for (let j = k + 1; j < lines.length; j++) {
        if (lines[j].trim() === '---') { closed = j; break; }
      }
      if (closed > 0) i = closed + 1;
    }
    break;
  }
  while (i < lines.length) {
    const t = lines[i].trim();
    if (!t) { i++; continue; }
    if (t === '---') { flush(); i++; continue; }
    out.push(lines[i]);
    i++;
  }
  flush();
  return slides.filter((s) => s.trim() !== '');
}

// ---- 内嵌 KaTeX：CSS 内联 + 字体转 base64（只保留 woff2）----
function katexCss() {
  const css = fs.readFileSync(path.join(KATEX_DIR, 'dist', 'katex.min.css'), 'utf8');
  return css.replace(/@font-face\{[^}]*\}/g, (block) => {
    const m = /fonts\/([A-Za-z0-9_-]+)\.woff2/.exec(block);
    if (!m) return '';
    const file = path.join(KATEX_DIR, 'dist', 'fonts', m[1] + '.woff2');
    if (!fs.existsSync(file)) return '';
    const b64 = fs.readFileSync(file).toString('base64');
    return block
      .replace(/url\(fonts\/[A-Za-z0-9_-]+\.woff2\)/, 'url(data:font/woff2;base64,' + b64 + ')')
      .replace(/,url\(fonts\/[A-Za-z0-9_-]+\.woff\) format\("woff"\)/g, '')
      .replace(/,url\(fonts\/[A-Za-z0-9_-]+\.ttf\) format\("truetype"\)/g, '');
  });
}

const SCRIPT = `
(function () {
  var deck = document.getElementById("deck");
  var slides = Array.prototype.slice.call(document.querySelectorAll(".slide"));
  if (!slides.length) return;
  var idx = 0;
  function fitFormulas() {
    slides.forEach(function (s) {
      Array.prototype.slice.call(s.querySelectorAll(".katex-display")).forEach(function (el) {
        var size = parseFloat(getComputedStyle(el).fontSize) || 30, guard = 0;
        el.style.fontSize = size + "px";
        while (guard++ < 60 && el.scrollWidth > el.clientWidth + 1 && size > 11) {
          size -= 1; el.style.fontSize = size + "px";
        }
      });
    });
  }
  function show(n) {
    idx = Math.max(0, Math.min(slides.length - 1, n));
    slides.forEach(function (s, k) { s.classList.toggle("active", k === idx); });
  }
  function fit() {
    var s = Math.min(window.innerWidth / 1280, window.innerHeight / 720) * 0.96;
    deck.style.transform = "scale(" + s + ")";
  }
  if (/[?&]notes=1/.test(location.search)) document.body.classList.add("notes-on");
  if (/[?&]shot=1/.test(location.search)) document.body.classList.add("shot-on");
  document.addEventListener("keydown", function (e) {
    var k = e.key;
    if (k === "ArrowRight" || k === "ArrowDown" || k === " " || k === "PageDown" || k === "Enter") { e.preventDefault(); show(idx + 1); }
    else if (k === "ArrowLeft" || k === "ArrowUp" || k === "PageUp" || k === "Backspace") { e.preventDefault(); show(idx - 1); }
    else if (k === "Home") { e.preventDefault(); show(0); }
    else if (k === "End") { e.preventDefault(); show(slides.length - 1); }
    else if (k === "f" || k === "F") { e.preventDefault(); if (!document.fullscreenElement) document.documentElement.requestFullscreen(); else document.exitFullscreen(); }
    else if (k === "g" || k === "G") {
      e.preventDefault();
      var v = window.prompt("\u8df3\u8f6c\u5230\u7b2c\u51e0\u9875\uff081-" + slides.length + "\uff09", String(idx + 1));
      var n = parseInt(v, 10);
      if (!isNaN(n)) show(n - 1);
    }
  });
  window.addEventListener("resize", fit);
  var h = parseInt((location.hash || "").replace("#", ""), 10);
  fit(); show(isNaN(h) ? 0 : h - 1);
  fitFormulas();
  window.addEventListener("load", function () { setTimeout(fitFormulas, 50); });
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { fitFormulas(); });
})();
`;

// ---- 溢出检查：无头 Edge 量 scrollHeight vs clientHeight，另量公式横向溢出 ----
function edgeArgs(extra) {
  return ['--headless=new', '--disable-gpu', '--hide-scrollbars', '--no-first-run',
    '--user-data-dir=' + path.join(os.tmpdir(), 'slides-render-edge-profile'),
    '--window-size=1280,720', '--force-device-scale-factor=1'].concat(extra);
}

function runEdge(args, label) {
  try {
    return execFileSync(EDGE, args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], timeout: 120000, maxBuffer: 64 << 20 });
  } catch (e) {
    throw new Error(label + ' 失败（' + EDGE + '）：' + (e.stderr || e.message));
  }
}

function toUrl(p) { return pathToFileURL(path.resolve(p)).href; }

const MEASURE_SCRIPT = `<script>
window.addEventListener("load", function () {
  setTimeout(function () {
    var res = [];
    document.querySelectorAll(".slide").forEach(function (s, i) {
      s.classList.add("active");
      var fx = 0;
      s.querySelectorAll(".katex-display").forEach(function (el) {
        var d = el.scrollWidth - el.clientWidth; if (d > fx) fx = d;
      });
      res.push([i + 1, s.scrollHeight, s.clientHeight, fx]);
      s.classList.remove("active");
    });
    document.body.setAttribute("data-measure", JSON.stringify(res));
  }, 400);
});
</script>`;

function checkOverflow(html, outFile, pageCount) {
  const tmp = path.join(os.tmpdir(), 'slides-render-check');
  fs.mkdirSync(tmp, { recursive: true });
  const aux = path.join(tmp, 'measure-' + process.pid + '.html');
  fs.writeFileSync(aux, html.replace('</body>', MEASURE_SCRIPT + '\n</body>'), 'utf8');
  const dom = runEdge(edgeArgs(['--dump-dom', '--virtual-time-budget=15000', toUrl(aux)]), 'Edge --dump-dom');
  fs.unlinkSync(aux);
  const m = /data-measure="([^"]*)"/.exec(dom);
  if (!m) throw new Error('Edge 未返回测量结果（data-measure 缺失），无法判定溢出');
  const rows = JSON.parse(m[1].replace(/&quot;/g, '"'));
  const tall = rows.filter((r) => r[1] > r[2]);
  const wide = rows.filter((r) => r[3] > 1);
  console.log('pages: ' + pageCount);
  console.log('overflow: ' + tall.length);
  tall.forEach((r) => console.log('  -> p' + r[0] + ' 高度 ' + r[1] + ' > 720'));
  console.log('formula-overflow: ' + wide.length);
  wide.forEach((r) => console.log('  -> p' + r[0] + ' 公式超宽 ' + r[3] + 'px'));
  return (tall.length || wide.length) ? 1 : 0;
}

function main() {
  const argv = process.argv.slice(2);
  const flags = argv.filter((a) => a.indexOf('--') === 0);
  const [inFile, outFile] = argv.filter((a) => a.indexOf('--') !== 0);
  const wantCheck = flags.indexOf('--check') >= 0;
  const wantPdf = flags.indexOf('--pdf') >= 0;
  if (!inFile || !outFile) {
    console.error('用法: node render-slides.mjs <input.md> <output.html> [--check] [--pdf]');
    process.exit(2);
  }

  const mdDir = path.dirname(path.resolve(inFile));
  const raw = fs.readFileSync(inFile, 'utf8').replace(/\r\n?/g, '\n');
  let md = raw;

  // 底稿不许自带 <style>：判为错误，剥掉并报错
  if (/<style\b/i.test(md)) {
    const n = (md.match(/<style\b/gi) || []).length;
    warn('底稿含 <style> 块共 ' + n + ' 处 —— 样式必须由 theme-a.css 统一提供，已剥离');
  }
  md = md.replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, '\n');

  if (/https?:\/\//.test(md.replace(/<!--[\s\S]*?-->/g, ''))) {
    warn('底稿含 http(s) 外链 —— 产物必须单文件离线（src/href 与图片路径都要用本地相对路径）');
  }

  const themeCss = fs.readFileSync(THEME_FILE, 'utf8');
  const lines = md.split('\n');
  const slides = parseSlides(lines);
  const titleM = /^#\s+(.+)$/m.exec(md);
  const title = titleM ? titleM[1].trim() : path.basename(inFile, path.extname(inFile));

  const sections = slides.map((text, n) => {
    const { meta, text: body } = extractMeta(text);
    const layout = meta.layout || 'bullets';
    const blocks = parseBlocks(body.split('\n'), mdDir);
    const { head, body: inner } = compose(layout, blocks);
    const cls = ['slide', 'layout-' + layout];
    if (meta.appendix) cls.push('appendix');
    // cover/closing 是整体居中的版式：标题也进 .body，和其余内容一起居中
    const merged = layout === 'cover' || layout === 'closing';
    const secHead = [merged ? '' : head];
    const secBody = merged ? [head, inner].filter(Boolean).join('\n') : inner;
    const pageNo = layout === 'cover' ? '' : String(n + 1);
    const foot = '<div class="footbar"><span class="fb-sec">' + esc(meta.section || pageTitle(blocks) || path.basename(inFile, path.extname(inFile))) +
      '</span>' + (pageNo ? '<span class="fb-no">' + pageNo + '</span>' : '') + '</div>';
    // 备注两路输出：<p> 是屏幕上看到的渲染结果；data-md 存原始 markdown 行，
    // 供 build-script.mjs 抽讲稿——从渲染结果反推会把公式还原成 "1+k1r2" 这种失真文本。
    const notes = meta.notes.length
      ? '<aside class="notes" data-md="' + esc(JSON.stringify(meta.notes)).replace(/"/g, '&quot;') + '">'
        + meta.notes.map((x) => '<p>' + inline(x) + '</p>').join('') + '</aside>'
      : '';
    return '<section class="' + cls.join(' ') + '">\n' + secHead.filter(Boolean).join('\n') +
      '\n<div class="body">\n' + secBody + '\n</div>\n' + foot + notes + '\n</section>';
  });

  const html = [
    '<!DOCTYPE html>',
    '<html lang="zh-CN">',
    '<head>',
    '<meta charset="utf-8">',
    '<meta name="viewport" content="width=device-width, initial-scale=1">',
    '<title>' + esc(title) + '</title>',
    '<style>' + [katexCss(), themeCss].join('\n') + '</style>',
    '</head>',
    '<body>',
    '<div id="viewport"><div id="deck">',
    sections.join('\n'),
    '</div></div>',
    '<script>' + SCRIPT + '<\/script>',
    '</body>',
    '</html>',
    ''
  ].join('\n')
    // 命名空间标识不发起请求，但会让离线自检的网络引用计数变正：去掉
    .replace(/ xmlns="http:\/\/www\.w3\.org\/2000\/svg"/g, '');

  fs.mkdirSync(path.dirname(path.resolve(outFile)), { recursive: true });
  fs.writeFileSync(outFile, html, 'utf8');
  const notesCount = (html.match(/class="notes"/g) || []).length;
  console.log('slides: ' + slides.length + ' | notes: ' + notesCount + ' | ' + outFile + ' | ' + (Buffer.byteLength(html) / 1024).toFixed(0) + ' KB');

  if (wantPdf) {
    const pdf = outFile.replace(/\.html?$/i, '') + '.pdf';
    fs.mkdirSync(path.dirname(path.resolve(pdf)), { recursive: true });
    runEdge(edgeArgs(['--no-pdf-header-footer', '--print-to-pdf=' + path.resolve(pdf), '--virtual-time-budget=15000', toUrl(outFile)]), 'Edge --print-to-pdf');
    console.log('pdf: ' + pdf + ' | ' + (fs.statSync(pdf).size / 1024).toFixed(0) + ' KB');
  }
  if (wantCheck) {
    const overflowCode = checkOverflow(html, outFile, slides.length);
    exitWith(WARN.length ? 1 : overflowCode);
    return;
  }
  exitWith(WARN.length ? 1 : 0);
}

// WARN 必须影响退出码：底稿写了 <style>、layout 名写错、引了外链，
// 都只打一行 stderr 而 exit 0 的话，CI 与自检都会放过（本仓 check_content.py 的风格是大声报错）。
// 想「只看警告不阻断」请显式加 --allow-warn。
function exitWith(code) {
  if (code && process.argv.includes('--allow-warn')) {
    console.log('warnings: ' + WARN.length + '（--allow-warn，不阻断）');
    process.exit(0);
  }
  if (WARN.length && code) console.error('warnings: ' + WARN.length + ' —— 有警告即视为失败（如确认无碍请加 --allow-warn）');
  process.exit(code);
}

main();
