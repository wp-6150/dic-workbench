'use strict';

/* 讲义配图放大层：讲义 / 线代正文里的 <figure><img> 点开走这里（左右翻、Esc 关）。
   放大层只用原生 DOM 与现有 CSS，不引任何第三方查看器（红线：不许发出外部请求）。 */
const LIGHT = {
  list: [], idx: 0,
  open(figs, i) {
    this.list = figs || [];
    if (!this.list.length) return;
    const n = Number(i);
    this.idx = isNaN(n) ? 0 : Math.max(0, Math.min(n, this.list.length - 1));
    this.paint();
    $('#lightbox').hidden = false;
    document.body.classList.add('lb-on');
    $('#lb-close').focus();
  },
  close() {
    $('#lightbox').hidden = true;
    document.body.classList.remove('lb-on');
  },
  step(d) {
    if (this.list.length < 2) return;
    this.idx = (this.idx + d + this.list.length) % this.list.length;
    this.paint();
  },
  isOpen() { return !$('#lightbox').hidden; },
  paint() {
    const f = this.list[this.idx];
    if (!f) return;
    const img = $('#lb-img');
    img.src = f.src;
    img.alt = f.caption || '';
    $('#lb-cap').textContent = `${f.caption || ''}　·　${this.idx + 1} / ${this.list.length}`;
    const many = this.list.length > 1;
    $('#lb-prev').hidden = !many;
    $('#lb-next').hidden = !many;
  },
};
