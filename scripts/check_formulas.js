/* 临时冒烟测试：跑通 terms.json 全部公式 + 无残留命令检查
   用法：node scripts/check_formulas.js   （相对本脚本定位，换目录不用改） */
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..');
require(path.join(ROOT, 'app/static/js/latex.js'));
const terms = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/terms.json'), 'utf8'));
let fail = 0;
for (const t of terms) {
  try {
    const h = LTX.render(t.formula);
    // 严格检查：剥掉所有标签后，正文里不允许残留任何反斜杠（未知命令会以 \name 形式露出）
    const text = h.replace(/<[^>]+>/g, '');
    if (/\\/.test(text)) { fail++; console.log('[FAIL·残留命令]', t.id, t.term, '\n  →', text); }
    else console.log('[ok]', t.id, t.term, '→', text.slice(0, 60));
  } catch (e) { fail++; console.log('[FAIL·异常]', t.id, t.term, e.message); }
}
// rich 测试
const r = LTX.rich('`cv2.calibrateCamera` 返回的**第 2 个**值');
console.log('[rich]', r);
if (fail) { console.log('\n共 ' + fail + ' 条失败'); process.exit(1); }
console.log('\n全部 ' + terms.length + ' 条通过');
