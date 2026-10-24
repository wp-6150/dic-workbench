#!/usr/bin/env node
// build-deck.mjs —— 把 pages/seg-*.md 按 PAGE-PLAN 的顺序合成一份底稿，再交给 render-slides.mjs
// 用法: node slides-build/build-deck.mjs <输出.md> [--render <输出.html>]
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DECK = path.resolve(HERE, '..');

// 顺序即页码：段落文件 -> 期望页数（与 PAGE-PLAN.md 的硬账一致）
export const SEGMENTS = [
  ['seg-00-opening.md',     4,  1,  '开篇：封面 / 路线图 / 第二章链条 / 线代速通'],
  ['seg-3.1-dlt.md',        4,  5,  '3.1 DLT'],
  ['seg-3.2-decompose.md',  3,  9,  '3.2 分解'],
  ['seg-3.3-zhang.md',      6, 12,  '3.3 张正友主线'],
  ['seg-3.3-capture.md',    2, 18,  '3.3 采集实操'],
  ['seg-3.4-distortion.md', 3, 20,  '3.4 畸变'],
  ['seg-3.5-matlab.md',     3, 23,  '3.5 代码对照'],
  ['seg-close.md',          2, 26,  '收口：小结 + 互动问题'],
  ['seg-appendix.md',       3, 28,  '附录'],
];

function pagesOf(md) {
  return md.split(/^---$/m).map((s) => s.trim()).filter(Boolean);
}

const outFile = process.argv[2];
if (!outFile) {
  console.error('用法: node slides-build/build-deck.mjs <输出.md> [--render <输出.html>]');
  process.exit(2);
}

const problems = [];
const chunks = [];
let cursor = 1;
for (const [file, expect, firstPage, label] of SEGMENTS) {
  const p = path.join(DECK, 'pages', file);
  if (!fs.existsSync(p)) { problems.push('缺文件: ' + file + '（应占第 ' + firstPage + '–' + (firstPage + expect - 1) + ' 页）'); continue; }
  if (firstPage !== cursor) problems.push(file + ' 的起页 ' + firstPage + ' 与累计页 ' + cursor + ' 不一致');
  const md = fs.readFileSync(p, 'utf8').replace(/\r\n?/g, '\n').trim();
  const pages = pagesOf(md);
  if (pages.length !== expect) problems.push(file + ' 页数 ' + pages.length + ' ≠ 期望 ' + expect + '（' + label + '）');
  chunks.push(...pages);
  cursor += pages.length;
}

const total = chunks.length;
if (total !== 30) problems.push('正文合计 ' + total + ' 页 ≠ 30 页');

// 每页必须有 layout 指令；每页必须有备注（封面除外？不 —— 本项目要求每页都有）
chunks.forEach((c, i) => {
  const n = i + 1;
  if (!/<!--\s*layout\s*:/.test(c)) problems.push('第 ' + n + ' 页缺 <!-- layout: --> 指令');
  if (!/<!--\s*备注\s*:/.test(c)) problems.push('第 ' + n + ' 页缺 <!-- 备注: --> （讲稿会缺这一页）');
});

// 不加整册大标题：封面页自带 # 第三章，再拼一次会让封面出现两个 h1（已踩过）
const body = chunks.join('\n\n---\n\n') + '\n';
fs.writeFileSync(outFile, body, 'utf8');

console.log('pages: ' + total);
console.log('out: ' + outFile + ' (' + (Buffer.byteLength(body) / 1024).toFixed(0) + ' KB)');
if (problems.length) {
  console.log('problems: ' + problems.length);
  problems.forEach((p) => console.log('  - ' + p));
  process.exitCode = 1;
} else {
  console.log('problems: 0');
}

const ri = process.argv.indexOf('--render');
if (ri > 0) {
  const html = process.argv[ri + 1];
  const r = execFileSync(process.execPath, [path.join(HERE, 'render-slides.mjs'), outFile, html, '--check'], {
    encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'],
  });
  console.log(r.trim());
}
