
const fs = require('fs');
const t = fs.readFileSync(process.argv[2], 'utf8');
const pages = t.split(/^---$/m);
const rows = [];
pages.forEach((p, i) => {
  const m = p.match(/\\tag\{([^}]*)\}/g);
  if (m) rows.push((i + 1) + ' -> ' + m.map(x => x.slice(5, -1)).join(','));
});
console.log('页 -> 编号:');
rows.forEach(r => console.log('  p' + r));
// 递增检查（只看 3-x 正文）
const seq = [];
rows.forEach(r => { const n = r.split('->')[1].trim().split(','); n.forEach(x => { if (/^3-/.test(x)) seq.push(+x.slice(2)); }); });
const sorted = seq.every((v, i, a) => i === 0 || v > a[i - 1]);
console.log('正文编号出现顺序: ' + seq.join(',') + '  严格递增=' + sorted);
