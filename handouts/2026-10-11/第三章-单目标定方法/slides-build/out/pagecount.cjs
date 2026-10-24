
const fs = require('fs'), path = require('path');
const dir = process.argv[2];
const files = fs.readdirSync(dir).filter(f => f.endsWith('.md') && f.startsWith('seg-')).sort();
let total = 0;
for (const f of files) {
  const raw = fs.readFileSync(path.join(dir, f), 'utf8');
  const chunks = raw.split(/^---$/m).map(s => s.trim()).filter(Boolean);
  console.log(f.padEnd(24), 'pages=' + chunks.length, ' headings:', chunks.map(c => (c.match(/^#+\s*(.+)$/m) || [, '?'])[1].slice(0, 26)).join(' | '));
  total += chunks.length;
}
console.log('TOTAL body pages =', total);
