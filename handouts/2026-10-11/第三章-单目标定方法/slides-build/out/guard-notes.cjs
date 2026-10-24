
const fs = require('fs');
const A = fs.readFileSync(process.argv[2], 'utf8');
const B = fs.readFileSync(process.argv[3], 'utf8');
const grab = (h) => {
  const s = h.match(/<section class="slide[\s\S]*?<\/section>/g) || [];
  return s.map(x => {
    const t = x.match(/<h([12])[^>]*>([\s\S]*?)<\/h\1>/);
    const l = x.match(/class="slide layout-([a-z]+)/);
    const noNotes = x.replace(/<aside class="notes">[\s\S]*?<\/aside>/g, '');
    return (l ? l[1] : '?') + '|' + (t ? t[2].replace(/<[^>]+>/g, '').trim() : '') + '|len=' + noNotes.length;
  });
};
const a = grab(A), b = grab(B);
console.log('before', a.length, 'now', b.length);
let diff = 0;
a.forEach((x, i) => { if (x !== b[i]) { diff++; console.log('DIFF p' + (i + 1) + '  ' + x + '  ->  ' + b[i]); } });
console.log('差异页数 =', diff);
