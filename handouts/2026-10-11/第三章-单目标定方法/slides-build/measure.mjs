/**
 * measure.mjs — 单张/一批 PNG 幻灯片的像素量测（CLI）
 *
 * 用法：
 *   node slides-build/measure.mjs --dir <png目录> [--page 1280x720] [--content-right 1184]
 *                                 [--ink 245] [--out x.json] [--quiet]
 *
 * 每张图一趟像素遍历取全部统计：
 *   ink     亮度 luma = 0.299R+0.587G+0.114B < ink 阈值
 *   xMax    最右墨迹列；clipped = xMax >= W-3；xMaxCss = xMax / (W/pageW)；
 *           oversafe = xMaxCss > content-right
 *   yLast   最低墨迹行 → blankRaw = 1 - yLastRaw/H
 *           bottomMask=round(H*0.95) 遮掉底部 5% 高横带后 → blankMasked（验收用）
 *   sig     3 列 x 3 行 9 格墨迹占比量化 0/1/2（<0.5% / 0.5%-8% / >8%）
 *           + 'F'/'-'（存在宽>35%W 且高>20%H 的连通墨迹块）
 *           + 'T'/'-'（存在长度>60%W 的近水平线，按行内连续墨迹游程判定）
 *
 * 连通块用「行游程 + 并查集」做，不重复扫全图。
 */
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';

const require = createRequire(import.meta.url);
const JIMP_PATHS = [
  'D:/DSH/.dsh/profiles/desktop/node_modules/jimp',
  'jimp',
];
function loadJimp() {
  for (const p of JIMP_PATHS) {
    try { return require(p); } catch { /* next */ }
  }
  throw new Error('cannot load jimp');
}
const { Jimp } = loadJimp();

// ---------- args ----------
function parseArgs(argv) {
  const a = { page: '1280x720', contentRight: null, ink: 245, out: null, quiet: false, dir: null };
  for (let i = 0; i < argv.length; i++) {
    const k = argv[i];
    const next = () => { const v = argv[++i]; if (v === undefined) throw new Error('missing value for ' + k); return v; };
    if (k === '--dir') a.dir = next();
    else if (k === '--page') a.page = next();
    else if (k === '--content-right') a.contentRight = Number(next());
    else if (k === '--ink') a.ink = Number(next());
    else if (k === '--out') a.out = next();
    else if (k === '--quiet') a.quiet = true;
    else if (k === '--help' || k === '-h') { a.help = true; }
    else throw new Error('unknown arg: ' + k);
  }
  if (a.help) return a;
  if (!a.dir) throw new Error('--dir is required');
  const m = /^(\d+)x(\d+)$/.exec(a.page);
  if (!m) throw new Error('--page must look like 1280x720');
  a.pageW = Number(m[1]);
  a.pageH = Number(m[2]);
  return a;
}

// ---------- core measure ----------
const SIG_EDGES = [0.005, 0.08]; // 0 / 1 / 2 分档

async function measureOne(file, opts) {
  const img = await Jimp.read(file);
  const W = img.bitmap.width;
  const H = img.bitmap.height;
  const d = img.bitmap.data;
  const inkL = opts.ink;

  const cols = 3, rows = 3;
  const cellW = W / cols, cellH = H / rows;
  const cellInk = new Array(cols * rows).fill(0);

  const maskFrom = Math.round(H * 0.95); // 底部 5% 横带
  const hLineMin = 0.6 * W;

  // xMax/xMaxAll：xMax 排除底部页码带（与 blankMasked 同一遮罩），xMaxAll 为全图最右墨迹
  let inkCount = 0, xMax = -1, xMaxAll = -1, yLastRaw = -1, yLastMasked = -1, hasHLine = false;

  // run-based CCL（并查集）
  const parent = [];
  const compBox = []; // 每个 run 形成的节点: {x0,x1,y0,y1,root}
  const find = (i) => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i]; } return i; };
  const union = (i, j) => { const a = find(i), b = find(j); if (a !== b) parent[b] = a; };
  let prevRuns = []; // [{x0,x1,node}]

  for (let y = 0; y < H; y++) {
    const rowBase = y * W * 4;
    const rowCell = Math.min(rows - 1, Math.floor(y / cellH));
    const curRuns = [];
    let x = 0;
    while (x < W) {
      // skip non-ink quickly
      let i = rowBase + x * 4;
      let luma = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
      if (luma >= inkL) { x++; continue; }
      const x0 = x;
      // count ink pixels of this run into 3 cells
      let lastCellIdx = -1;
      while (x < W) {
        i = rowBase + x * 4;
        luma = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
        if (luma >= inkL) break;
        const c = Math.min(cols - 1, Math.floor(x / cellW));
        const ci = rowCell * cols + c;
        if (ci !== lastCellIdx) { lastCellIdx = ci; }
        cellInk[ci]++;
        x++;
      }
      const x1 = x - 1;
      inkCount += x1 - x0 + 1;
      if (x1 > xMaxAll) xMaxAll = x1;
      if (y < maskFrom && x1 > xMax) xMax = x1;
      if (y > yLastRaw) yLastRaw = y;
      if (y < maskFrom && y > yLastMasked) yLastMasked = y;
      if (x1 - x0 + 1 > hLineMin) hasHLine = true;

      const node = compBox.length;
      parent.push(node);
      compBox.push({ x0, x1, y0: y, y1: y, node });
      curRuns.push({ x0, x1, node });
      x = x1 + 1;
    }
    // link to previous row (8-connected-ish: allow 1px touch)
    if (prevRuns.length && curRuns.length) {
      let pi = 0, ci = 0;
      while (pi < prevRuns.length && ci < curRuns.length) {
        const p = prevRuns[pi], c = curRuns[ci];
        if (p.x1 + 1 < c.x0) { pi++; continue; }
        if (c.x1 + 1 < p.x0) { ci++; continue; }
        union(p.node, c.node);
        if (c.x1 < p.x1) ci++; else pi++;
      }
    }
    prevRuns = curRuns;
  }

  // 汇总连通块 bbox
  const bbox = new Map();
  for (const cb of compBox) {
    const r = find(cb.node);
    let b = bbox.get(r);
    if (!b) { b = { x0: cb.x0, x1: cb.x1, y0: cb.y0, y1: cb.y1 }; bbox.set(r, b); }
    else {
      if (cb.x0 < b.x0) b.x0 = cb.x0;
      if (cb.x1 > b.x1) b.x1 = cb.x1;
      if (cb.y1 > b.y1) b.y1 = cb.y1;
    }
  }
  let hasFigure = false;
  let bigBlocks = 0;
  for (const b of bbox.values()) {
    const bw = b.x1 - b.x0 + 1, bh = b.y1 - b.y0 + 1;
    if (bw > 0.35 * W && bh > 0.20 * H) { hasFigure = true; bigBlocks++; }
  }

  // sig
  let sig = '';
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const cellArea = Math.ceil((r + 1) * cellH) - Math.floor(r * cellH) <= 0
        ? 1 : (Math.min(H, Math.ceil((r + 1) * cellH)) - Math.floor(r * cellH)) *
              (Math.min(W, Math.ceil((c + 1) * cellW)) - Math.floor(c * cellW));
      const ratio = inkCount > 0 ? cellInk[r * cols + c] / cellArea : 0;
      sig += ratio < SIG_EDGES[0] ? '0' : ratio < SIG_EDGES[1] ? '1' : '2';
    }
  }
  sig += hasFigure ? 'F' : '-';
  sig += hasHLine ? 'T' : '-';

  const blankRaw = yLastRaw < 0 ? 1 : 1 - yLastRaw / H;
  const blankMasked = yLastMasked < 0 ? 1 : 1 - yLastMasked / H;
  const scale = W / opts.pageW;
  const xMaxCss = xMax < 0 ? 0 : +(xMax / scale).toFixed(2);

  const rec = {
    file: path.basename(file),
    w: W,
    h: H,
    xMax,
    xMaxAll,
    clipped: xMax >= W - 3,
    yLast: yLastMasked,
    blankRaw: +blankRaw.toFixed(4),
    blankMasked: +blankMasked.toFixed(4),
    sig,
  };
  if (opts.contentRight != null) {
    rec.xMaxCss = xMaxCss;
    rec.oversafe = xMaxCss > opts.contentRight;
  }
  rec._ink = inkCount;
  return rec;
}

// ---------- helpers ----------
const r4 = (v) => +v.toFixed(4);
function median(arr) {
  if (!arr.length) return 0;
  const s = arr.slice().sort((a, b) => a - b);
  const n = s.length;
  return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2;
}

// ---------- main ----------
const t0 = Date.now();
const a = parseArgs(process.argv.slice(2));
if (a.help) {
  console.log('usage: node slides-build/measure.mjs --dir <png目录> [--page 1280x720] [--content-right 1184] [--ink 245] [--out x.json] [--quiet]');
  process.exit(0);
}
const files = fs.readdirSync(a.dir)
  .filter((f) => /\.png$/i.test(f))
  .sort()
  .map((f) => path.join(a.dir, f));
if (!files.length) throw new Error('no .png in ' + a.dir);

const images = [];
for (const f of files) images.push(await measureOne(f, a));

const clippedPages = images.filter((i) => i.clipped).map((i) => i.file);
const oversafePages = images.filter((i) => i.oversafe).map((i) => i.file);
let changed = 0;
for (let i = 1; i < images.length; i++) if (images[i].sig !== images[i - 1].sig) changed++;
const pairs = Math.max(0, images.length - 1);
const distinctSigCount = new Set(images.map((i) => i.sig)).size;

const out = {
  page: { w: a.pageW, h: a.pageH },
  ink: a.ink,
  images: images.map(({ _ink, ...rest }) => rest),
  summary: {
    count: images.length,
    clippedPages,
    oversafePages,
    blankMedianRaw: r4(median(images.map((i) => i.blankRaw))),
    blankMedianMasked: r4(median(images.map((i) => i.blankMasked))),
    adjacentSigChange: pairs ? r4(changed / pairs) : 0,
    distinctSigCount,
  },
};

if (a.out) {
  fs.mkdirSync(path.dirname(path.resolve(a.out)), { recursive: true });
  fs.writeFileSync(a.out, JSON.stringify(out, null, 2) + '\n', 'utf8');
}

if (!a.quiet) {
  const s = out.summary;
  console.log('pages: ' + s.count);
  console.log('clipped: ' + (s.clippedPages.length ? s.clippedPages.join(',') : 'none'));
  console.log('oversafe: ' + (s.oversafePages.length ? s.oversafePages.join(',') : 'none'));
  console.log('blankMedianMasked: ' + s.blankMedianMasked);
  console.log('blankMedianRaw: ' + s.blankMedianRaw);
  console.log('adjacentSigChange: ' + s.adjacentSigChange + ' (distinctSig=' + s.distinctSigCount + ')');
}
process.stderr.write('elapsed: ' + ((Date.now() - t0) / 1000).toFixed(2) + 's\n');
