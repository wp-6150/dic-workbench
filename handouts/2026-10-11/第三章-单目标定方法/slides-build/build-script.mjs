#!/usr/bin/env node
// build-script.mjs —— 从产物 HTML 抽出每页 class="notes" 生成可打印 md 讲稿
// 用法: node slides-build/build-script.mjs 第三章-放映版.html 讲稿.md
import fs from 'node:fs';
import { countHan, HAN_PER_MIN, minutesOf } from './wordcount.mjs';

const [htmlFile, outFile] = process.argv.slice(2);
if (!htmlFile || !outFile) {
  console.error('用法: node slides-build/build-script.mjs <deck.html> <out.md>');
  process.exit(2);
}
const html = fs.readFileSync(htmlFile, 'utf8');
const sections = html.match(/<section class="slide[\s\S]*?<\/section>/g) || [];
// 公式还原：KaTeX 把 $x$ 渲染成一堆 span，直接剥标签会得到 "1+k1r2" 这种失真文本。
// 每个公式里 KaTeX 都留了一份 <annotation encoding="application/x-tex">原式</annotation>，
// 先把它们换成 $原式$，再剥其余标签，讲稿里的公式才是能再读的 TeX。
const dec = (s) => String(s)
  .replace(/<annotation[^>]*encoding="application\/x-tex"[^>]*>([\s\S]*?)<\/annotation>/g, (m, tex) => ' $' + tex + '$ ')
  .replace(/<[^>]+>/g, '').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
  .replace(/&quot;/g, '"').replace(/&#39;/g, "'")
  .replace(/[\u200b\u200c\u200d\ufeff]/g, '')
  .replace(/\s+/g, ' ').trim();

const rows = [];
sections.forEach((sec, i) => {
  const n = i + 1;
  const titleM = sec.match(/<h([12])[^>]*>([\s\S]*?)<\/h\1>/);
  const title = titleM ? dec(titleM[2]) : '(无标题)';
  const layoutM = sec.match(/class="slide layout-([a-z]+)/);
  const layout = layoutM ? layoutM[1] : '?';
  const appendix = /class="slide[^"]*appendix/.test(sec);
  // 优先用 data-md（原始 markdown，公式是原样 TeX）；退路才是从渲染结果里剥标签
  const mdAttr = sec.match(/<aside class="notes"[^>]*data-md="([^"]*)"/);
  let noteParas = [];
  if (mdAttr) {
    const unesc = (s) => s.replace(/&quot;/g, '"').replace(/&#39;/g, "'")
      .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
    try { noteParas = JSON.parse(unesc(mdAttr[1])) || []; } catch (e) { noteParas = []; }
  }
  if (!noteParas.length) {
    const notesM = sec.match(/<aside class="notes">([\s\S]*?)<\/aside>/);
    noteParas = notesM ? (notesM[1].match(/<p>[\s\S]*?<\/p>/g) || []).map(dec) : [];
  }
  rows.push({ n, title, layout, appendix, paras: noteParas });
});

const bad = rows.filter((r) => r.paras.length === 0);
const lines = [];
lines.push('# 第三章 单目标定方法 · 放映版讲稿');
lines.push('');
lines.push('配套幻灯片：`第三章-放映版.html` / `第三章-放映版.pdf`（30 页）。');
// 先占位，等正文拼完再统计——统计对象必须与 script-stats.cjs 数的东西是同一份文本，
// 否则同一份讲稿会报出两个数（本文件吃过这个亏）。
const statLine = '口播总量：**@HAN@ 个汉字**，按每分钟 ' + HAN_PER_MIN + ' 汉字计约 **@MIN@ 分钟**。';
lines.push(statLine);
lines.push('');
lines.push('> 字数口径：只数汉字。公式里的字母与下标、标点、空白都不计入——它们不开口念，算进去会虚高。');
lines.push('');
lines.push('> 本讲稿由脚本从幻灯片内嵌备注直接抽取，与幻灯片逐页一致（同一份数据源，不可能两边不一致）。');
lines.push('> 重出幻灯片后请重跑 `node slides-build/build-script.mjs 第三章-放映版.html 讲稿.md`。');
lines.push('');
rows.forEach((r) => {
  const tag = r.appendix ? '（附录）' : '';
  lines.push('## 第 ' + String(r.n).padStart(2, '0') + ' 页　' + r.title + tag);
  lines.push('');
  lines.push('*版式：' + r.layout + '*');
  lines.push('');
  if (r.paras.length === 0) lines.push('> ⚠ 本页没有备注（需要补）。');
  else r.paras.forEach((p) => { lines.push('- ' + p); });
  lines.push('');
});

let md = lines.join('\n');
const bodyOnly = md.split(/^## 第 01 页/m)[1] || md;
const han = countHan(bodyOnly);
md = md.replace('@HAN@', String(han)).replace('@MIN@', String(minutesOf(han)));
fs.writeFileSync(outFile, md, 'utf8');
console.log('pages: ' + rows.length + ' | 有备注: ' + (rows.length - bad.length) + ' | 缺备注: ' + bad.length
  + (bad.length ? ' -> ' + bad.map((b) => 'p' + b.n).join(',') : ''));
console.log('out: ' + outFile);
if (bad.length) process.exitCode = 1;
