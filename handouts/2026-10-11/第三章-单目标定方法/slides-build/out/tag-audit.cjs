
const fs = require('fs'), path = require('path');
const dir = process.argv[2];
const files = fs.readdirSync(dir).filter(f => f.endsWith('.md')).sort();
const map = {};
for (const f of files) {
  const t = fs.readFileSync(path.join(dir, f), 'utf8');
  const re = /\\tag\{([^}]*)\}/g;
  let m;
  while ((m = re.exec(t))) (map[m[1]] = map[m[1]] || []).push(f);
}
for (const k of Object.keys(map).sort()) {
  const list = map[k];
  console.log(k + ' x' + list.length + '  ' + list.join(' , '));
}
