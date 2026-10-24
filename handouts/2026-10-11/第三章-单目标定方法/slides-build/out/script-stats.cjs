#!/usr/bin/env node
// script-stats.cjs —— 讲稿逐页字数与总口播时长
// 用法: node slides-build/out/script-stats.cjs 讲稿.md
// 用来回答：每页备注够不够长、全片讲多久。口径与 build-script.mjs 一致（只数汉字）。
const fs = require('fs');
const path = require('path');
const { countHan, minutesOf } = require(path.join(__dirname, '..', 'wordcount.mjs'));

const file = process.argv[2];
if (!file) { console.error('用法: node slides-build/out/script-stats.cjs <讲稿.md>'); process.exit(2); }
const t = fs.readFileSync(file, 'utf8');
const blocks = t.split(/^## 第 /m).slice(1);
let total = 0;
blocks.forEach((b) => {
  const n = b.slice(0, 2);
  const han = countHan(b);
  total += han;
  console.log('p' + n + '  ' + han + ' 汉字  ≈' + (han / 220).toFixed(1) + ' 分钟');
});
// 与 build-script.mjs 同一口径：数「## 第 01 页」之后的整段正文（含每页标题行）
const bodyOnly = t.split(/^## 第 01 页/m)[1] || t;
const bodyHan = countHan(bodyOnly);
console.log('---');
console.log('逐页累加 ' + total + ' 汉字（每块不含页标题行）');
console.log('正文口径 ' + bodyHan + ' 汉字 ≈ ' + minutesOf(bodyHan) + ' 分钟（220 汉字/分钟）—— 与讲稿头一致');
