/* 冒烟测试：md.js 的公式转义（迭代20 修复的回归闸）
   用法：node scripts/check_md_math.js   （相对本脚本定位，换目录不用改）

   背景：MD.render 走的是「先 esc 再 inline」，而 LTX.render 内部还会再 esc 一次，
   于是 `&` 变成 `&amp;` 再被转成可见的 `amp;` —— 讲义里 55 个矩阵全中招，
   而名词卡（renderFormula 直接给 LTX 原始 TeX）看不出问题，很容易漏掉。
   这个检查专门盯 MD.render 这条路，check_formulas.js 盯不到它。
*/
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..');
require(path.join(ROOT, 'app/static/js/latex.js'));
global.window = global;
require(path.join(ROOT, 'app/static/js/md.js'));

let fail = 0;
const vis = (h) => String(h).replace(/<[^>]+>/g, '');
/* 判据：**双重**转义，不是「出现实体」。
   浏览器解析 HTML 实体时是「一遍过」的，`&amp;lt;` 会显示成字面量 `lt;`
   而 `&lt;` 才显示成 `<`。所以：
     - 合法的单层输出 → 文本里是 `&lt;`（& 开头），放过；
     - 出 bug 时 → 文本里是光秃秃的 `lt;` / `amp;`，且**前面没有 &**。
   `(^|[^&])` 捕获的就是这个区别 —— 最初写成「解一层再找实体」是错的，
   因为 `&amp;lt;` 解一层正好得到 `&lt;`，会被误判成合法的单层。 */
const corrupted = (html) => /(^|[^&])(amp|lt|gt|quot|#39);/.test(vis(html));

/* 用例 0：负对照 —— 先证明这个检查**抓得到** bug，否则它只是个摆设。
   修复前的行为等于「把 esc 过的文本直接喂给 LTX」，这里手工复现那一路径。 */
{
  let caught = 0;
  for (const src of ['$$a & b$$', '$$a < b$$', '$$a > b$$', '$$f"x$$', "$$t'$$"]) {
    const oldWay = '<span class="fx-wrap">' + LTX.render(MD.esc(src).slice(2, -2)) + '</span>';
    if (corrupted(oldWay)) caught++;
  }
  if (caught < 5) {
    fail++; console.log('[FAIL·负对照] 修复前的路径只被判出 ' + caught + '/5，闸门抓不全');
  } else {
    console.log('[ok] 负对照：修复前的路径 5/5 被判为双重转义（闸门有效）');
  }
}

/* 用例 1：带 & 的矩阵 —— 这是当初真正出问题的形状 */
const CASES = [
  ['矩阵', '$$K=\\left[ \\begin{array}{ccc} {f}_{x} & 0 & {c}_{x} \\\\ 0 & {f}_{y} & {c}_{y} \\end{array} \\right]$$'],
  ['行内公式带 &', '行内 $a & b$ 收尾'],
  ['小于号', '约束 $x < y$ 成立'],
  ['引号', '记 $f"{x}$ 为'],
  ['撇号', "记 $t'$ 为"],
];
for (const [name, src] of CASES) {
  const html = MD.render(src);
  if (corrupted(html)) {
    fail++; console.log('[FAIL·双重转义]', name, '\n  →', vis(html).replace(/\s+/g, ' ').trim().slice(0, 90));
  } else {
    console.log('[ok]', name, '→', vis(html).replace(/\s+/g, ' ').trim().slice(0, 70));
  }
}

/* 用例 2：真实讲义正文整体过一遍，确认没有片段再露出 amp; */
function walk(dir, acc) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p, acc);
    else if (e.name.endsWith('.md')) acc.push(p);
  }
  return acc;
}
const HANDOUTS = path.join(ROOT, 'handouts');
const mds = fs.existsSync(HANDOUTS) ? walk(HANDOUTS, []) : [];
if (mds.length) {
  const RE = /\$\$([^$]+)\$\$|\$([^$\n]+)\$/g;
  let total = 0, bad = 0;
  for (const f of mds) {
    const txt = fs.readFileSync(f, 'utf8');
    let m;
    while ((m = RE.exec(txt)) !== null) {
      total++;
      if (corrupted(MD.render(m[0]))) bad++;
    }
  }
  if (bad) { fail++; console.log('[FAIL·讲义]', bad + '/' + total, '个公式片段仍有双重转义'); }
  else console.log('[ok] 讲义 ' + mds.length + ' 个文件 / ' + total + ' 个公式片段全部干净');
} else {
  console.log('[skip] handouts/ 下还没有讲义 markdown');
}

console.log(fail ? '\n失败 ' + fail + ' 项' : '\n全部通过');
process.exit(fail ? 1 : 0);
