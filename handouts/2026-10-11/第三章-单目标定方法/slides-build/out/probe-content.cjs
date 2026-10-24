
const { Jimp } = require('D:/DSH/.dsh/profiles/desktop/node_modules/jimp');
const fs = require('fs'), path = require('path');
(async () => {
  const dir = process.argv[2];
  const cutCss = Number(process.argv[3] || 60);
  const rows = [];
  for (const f of fs.readdirSync(dir).filter(x => x.endsWith('.png')).sort()) {
    const img = await Jimp.read(path.join(dir, f));
    const W = img.bitmap.width, H = img.bitmap.height, d = img.bitmap.data;
    const luma = (x, y) => { const i = (y * W + x) * 4; return 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]; };
    const scale = H / 720;
    const cut = Math.round(cutCss * scale);
    let yLast = -1;
    for (let y = 0; y < H - cut; y++) {
      let rowInk = false;
      for (let x = 0; x < W; x++) if (luma(x, y) < 240) { rowInk = true; break; }
      if (rowInk) yLast = y;
    }
    rows.push({ f, blank: +(1 - yLast / H).toFixed(3), lastCss: Math.round(yLast / scale) });
  }
  rows.sort((a, b) => a.blank - b.blank);
  const m = rows.length % 2 ? rows[(rows.length - 1) / 2].blank : +(((rows[rows.length / 2 - 1].blank + rows[rows.length / 2].blank) / 2).toFixed(3));
  console.log('cut ' + cutCss + 'css  median blank = ' + m);
  rows.forEach(r => console.log('  ' + r.f.padEnd(13) + ' blank=' + r.blank + '  lastInkCss=' + r.lastCss));
})();
