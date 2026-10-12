/* 公式渲染冒烟闸：跑通 terms.json + code_refs.json 全部公式 + 残留检查
   用法：node scripts/check_formulas.js   （相对本脚本定位，换目录不用改）

   检查两样东西（缺一不可）：
     1. 剥掉标签后的正文里不许残留反斜杠 —— 未知命令会以 \name 形式露出
     2. 不许残留 `$` —— LTX.render 只吃裸 TeX，数据层若把 markdown 的 `$$…$$`
        一起交进来，页面上就会明晃晃地显示两个美元符号。
        踩过的坑（迭代21）：原先只查反斜杠，而 `$$` 不含反斜杠，整条闸门看不见它，
        于是 54 张名词卡上一直挂着 `$$` 没人发现。 */
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..');
require(path.join(ROOT, 'app/static/js/latex.js'));

/* 与 app.js 的 renderFormula() 保持一致：先剥定界符，再交给 LTX.render */
function stripDelim(tex) {
  return String(tex == null ? '' : tex).trim()
    .replace(/^\$\$([\s\S]*)\$\$$/, '$1')
    .replace(/^\$([\s\S]*)\$$/, '$1');
}

function load(rel, pick) {
  const p = path.join(ROOT, rel);
  if (!fs.existsSync(p)) return [];
  const items = pick(JSON.parse(fs.readFileSync(p, 'utf8')));
  return items.map((it, i) => ({ id: it.id || it.name || ('#' + i), label: it.term || it.name || '', tex: it.formula || '' }));
}

const items = [
  ...load('data/terms.json', d => d),
  ...load('data/code_refs.json', d => d.items || []),
];

let fail = 0, checked = 0;
for (const t of items) {
  if (!t.tex) continue;
  checked++;
  try {
    const raw = stripDelim(t.tex);
    const h = LTX.render(raw);
    // 严格检查：剥掉所有标签后，正文里不允许残留反斜杠或 `$`
    const text = h.replace(/<[^>]+>/g, '');
    if (/\\/.test(text)) { fail++; console.log('[FAIL·残留命令]', t.id, t.label, '\n  →', text); }
    else if (/\$/.test(text)) { fail++; console.log('[FAIL·残留定界符]', t.id, t.label, '\n  →', text); }
    else console.log('[ok]', t.id, t.label, '→', text.slice(0, 60));
  } catch (e) { fail++; console.log('[FAIL·异常]', t.id, t.label, e.message); }
}

/* 反面用例：闸门必须真的能抓到 `$$` 残留（否则它只是个摆设） */
(function selfTest() {
  const bad = LTX.render('$$a=1$$').replace(/<[^>]+>/g, '');
  if (!/\$/.test(bad)) { fail++; console.log('[FAIL·闸门自检] `$$` 残留检测失效了'); }
  else console.log('[自检] 未剥定界符时确实会残留 $，检测有效');
})();

// rich 测试
const r = LTX.rich('`cv2.calibrateCamera` 返回的**第 2 个**值');
console.log('[rich]', r);
if (fail) { console.log('\n共 ' + fail + ' 条失败'); process.exit(1); }
console.log('\n全部 ' + checked + ' 条通过');
