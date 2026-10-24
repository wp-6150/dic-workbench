
const { Jimp } = require('D:/DSH/.dsh/profiles/desktop/node_modules/jimp');
const fs = require('fs'), path = require('path');
(async () => {
  const dir = process.argv[2];
  const out = [];
  for (const f of fs.readdirSync(dir).filter(x => /\.jpg$/i.test(x)).sort()) {
    const img = await Jimp.read(path.join(dir, f));
    const W = img.bitmap.width, H = img.bitmap.height, d = img.bitmap.data;
    // 棋盘格是纯黑块（luma<60），用它的包围盒定位标定板
    let minX = W, maxX = -1, minY = H, maxY = -1, n = 0;
    for (let y = 0; y < H; y += 2) for (let x = 0; x < W; x += 2) {
      const i = (y * W + x) * 4;
      const luma = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
      if (luma < 60) { n++; if (x < minX) minX = x; if (x > maxX) maxX = x; if (y < minY) minY = y; if (y > maxY) maxY = y; }
    }
    if (n < 500) { out.push({ f, note: 'no-checker', n }); continue; }
    // 用黑块四角的斜率估倾角：比较最上行的左右端点 y
    const area = (maxX - minX) * (maxY - minY) / (W * H);
    out.push({
      f, W, H, n,
      cx: +((minX + maxX) / 2 / W).toFixed(3), cy: +((minY + maxY) / 2 / H).toFixed(3),
      bw: +((maxX - minX) / W).toFixed(3), bh: +((maxY - minY) / H).toFixed(3),
      areaFrac: +area.toFixed(3),
      bbox: [minX, minY, maxX, maxY],
    });
  }
  out.forEach(r => console.log(JSON.stringify(r)));
})();
