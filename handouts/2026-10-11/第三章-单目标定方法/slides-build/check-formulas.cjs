#!/usr/bin/env node
// check-formulas.cjs —— 逐个公式块丢给 KaTeX 真渲染，抓「渲染成源码」的坏公式
// 用法: node slides-build/check-formulas.cjs [pages/_deck.md]
//
// 为什么需要它：渲染器用 throwOnError:false，KaTeX 遇到语法错误不抛异常，而是把原文
// 原样输出成 <span class="katex-error"> —— 投影出来就是一大坨 LaTeX 源码。附录 A-4
// 曾因为一个多余的 \right 整块变成乱码而所有闸门都没响，故单独立一道闸。
const fs = require('fs');
const path = require('path');
const katex = require(process.env.KATEX_DIR || 'D:/DSH/.dsh/profiles/desktop/node_modules/katex');

const file = process.argv[2] || 'pages/_deck.md';
const text = fs.readFileSync(file, 'utf8');
const re = /\$\$([\s\S]*?)\$\$/g;
let m, i = 0, bad = 0;
while ((m = re.exec(text))) {
  i++;
  let html;
  try {
    html = katex.renderToString(m[1], { displayMode: true, throwOnError: false, strict: 'ignore', output: 'html' });
  } catch (e) {
    bad++; console.log('FAIL #' + i + ' ' + e.message.slice(0, 90)); continue;
  }
  if (/katex-error/.test(html)) {
    bad++;
    console.log('FAIL #' + i + ' ' + m[1].replace(/\s+/g, ' ').slice(0, 90));
  }
}
console.log('formula blocks: ' + i + ' | failures: ' + bad + (bad ? '' : '  OK'));
process.exit(bad ? 1 : 0);
