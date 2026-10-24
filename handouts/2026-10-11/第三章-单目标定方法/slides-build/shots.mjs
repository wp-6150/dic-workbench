/**
 * shots.mjs — 用无头 Edge 批量给 deck HTML 逐页截图
 *
 * 用法：
 *   node slides-build/shots.mjs --html <deck.html> --pages 30 --out <png目录> [--dpr 2]
 *                               [--page 1280x720] [--timeout 30000] [--quiet]
 *
 * 每页 p-NN.png（零填充按总页数位数），URL file:///<html>#<i>，i 是 1-based。
 * （渲染器 render-slides.mjs:297-299 读 location.hash 后 show(h-1)，故 hash 从 1 开始）
 * 顺序执行；单页失败重试 1 次；结束打印 "ok N/N"。
 */
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const EDGE_CANDIDATES = [
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
];

function parseArgs(argv) {
  const a = {
    html: null, pages: null, out: null, dpr: 2,
    page: '1280x720', timeout: 30000, quiet: false, profileDir: null,
  };
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    const next = () => { const v = argv[++i]; if (v === undefined) throw new Error('missing value for ' + k); return v; };
    if (k === '--html') a.html = next();
    else if (k === '--pages') a.pages = Number(next());
    else if (k === '--out') a.out = next();
    else if (k === '--dpr') a.dpr = Number(next());
    else if (k === '--page') a.page = next();
    else if (k === '--timeout') a.timeout = Number(next());
    else if (k === '--profile-dir') a.profileDir = next();
    else if (k === '--quiet') a.quiet = true;
    else if (k === '--help' || k === '-h') a.help = true;
    else throw new Error('unknown arg: ' + k);
  }
  return a;
}

function findEdge() {
  for (const c of EDGE_CANDIDATES) if (fs.existsSync(c)) return c;
  throw new Error('Edge not found; tried:\n  ' + EDGE_CANDIDATES.join('\n  '));
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function shotOnce({ edge, html, idx, outPath, dpr, pageW, pageH, timeout, profileDir }) {
  // Edge 静默丢弃相对的 --screenshot 路径（exit 0 但不写文件），必须绝对路径。
  const absOut = path.resolve(outPath);
  const url = pathToFileURL(path.resolve(html)).href + '#' + idx;
  const args = [
    '--headless=new',
    '--disable-gpu',
    '--hide-scrollbars',
    '--no-first-run',
    '--disable-extensions',
    '--force-device-scale-factor=' + dpr,
    '--window-size=' + pageW + ',' + pageH,
    '--virtual-time-budget=5000',
    '--user-data-dir=' + profileDir,
    '--screenshot=' + absOut,
    url,
  ];
  const r = spawnSync(edge, args, { timeout, windowsHide: true, encoding: 'utf8' });
  if (r.error && r.error.code === 'ETIMEDOUT') return { ok: false, reason: 'timeout' };
  if (!fs.existsSync(outPath)) return { ok: false, reason: 'no png (exit ' + r.status + ')' };
  const size = fs.statSync(outPath).size;
  if (size < 1024) return { ok: false, reason: 'tiny png ' + size };
  return { ok: true, bytes: size };
}

// ---------- main ----------
const a = parseArgs(process.argv.slice(2));
if (a.help || !a.html || !a.pages || !a.out) {
  console.log('usage: node slides-build/shots.mjs --html <deck.html> --pages 30 --out <png目录> [--dpr 2] [--page 1280x720] [--timeout 30000] [--quiet]');
  process.exit(a.help ? 0 : 1);
}
const m = /^(\d+)x(\d+)$/.exec(a.page);
if (!m) throw new Error('--page must look like 1280x720');
const pageW = Number(m[1]), pageH = Number(m[2]);
const html = path.resolve(a.html);
if (!fs.existsSync(html)) throw new Error('html not found: ' + html);

// --pages 必须与 HTML 实际页数一致。以前不核对：给多了会把末页 clamp 后重复截图，
// 照样打印 ok N/N 且退出 0 —— 「页数不符静默通过」正是最该拦住的地方。
const declared = (fs.readFileSync(html, 'utf8').match(/<section class="slide/g) || []).length;
if (declared !== Number(a.pages)) {
  console.error('页数不符：HTML 里 ' + declared + ' 页，--pages 给的是 ' + a.pages
    + '。请按实际页数传参，否则会重复截末页而看着像成功。');
  process.exit(1);
}

const edge = findEdge();
fs.mkdirSync(a.out, { recursive: true });
const pad = String(a.pages).length;
const nameOf = (i) => 'p-' + String(i).padStart(Math.max(2, pad), '0') + '.png';

// 独立 profile 目录：并发的其他 Edge 实例不会争锁
const profileDir = a.profileDir || path.join(os.tmpdir(), 'shots-edge-' + process.pid);
fs.mkdirSync(profileDir, { recursive: true });

const t0 = Date.now();
let ok = 0;
const rows = [];
for (let i = 1; i <= a.pages; i++) {
  const outPath = path.join(a.out, nameOf(i));
  try { if (fs.existsSync(outPath)) fs.unlinkSync(outPath); } catch { /* ignore */ }
  let res = await shotOnce({ edge, html, idx: i, outPath, dpr: a.dpr, pageW, pageH, timeout: a.timeout, profileDir });
  if (!res.ok) {
    await sleep(250);
    res = await shotOnce({ edge, html, idx: i, outPath, dpr: a.dpr, pageW, pageH, timeout: a.timeout, profileDir });
  }
  rows.push({ page: i, file: nameOf(i), ok: res.ok, bytes: res.bytes || 0, reason: res.reason || null });
  if (res.ok) ok++;
  if (!a.quiet) process.stderr.write((res.ok ? 'ok   ' : 'FAIL ') + nameOf(i) + ' ' + (res.bytes || res.reason) + '\n');
}

const secs = ((Date.now() - t0) / 1000).toFixed(1);
if (!a.quiet) {
  const bytes = rows.map((r) => r.bytes);
  const uniq = new Set(bytes.filter((b) => b > 0)).size;
  console.log('distinct byte sizes: ' + uniq + ' / ' + rows.filter((r) => r.ok).length + ' (pages ' + a.pages + ', dpr ' + a.dpr + ', ' + secs + 's)');
  const failed = rows.filter((r) => !r.ok);
  if (failed.length) console.log('failed: ' + failed.map((r) => r.file + '(' + r.reason + ')').join(', '));
}
console.log('ok ' + ok + '/' + a.pages);
process.exit(ok === a.pages ? 0 : 1);
