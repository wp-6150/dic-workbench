
const fs = require('fs');
const h = fs.readFileSync(process.argv[2], 'utf8');
const s = h.match(/<section class="slide[\s\S]*?<\/section>/g) || [];
const coverH1 = (s[0].match(/<h1/g) || []).length;
const allH1 = s.map(x => (x.match(/<h1/g) || []).length).reduce((a, b) => a + b, 0);
console.log('pages', s.length, '| coverH1', coverH1, '| allH1', allH1, coverH1 === 1 ? 'OK' : '!!');
