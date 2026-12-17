'use strict';

/* ============================================================ 讲义与资料（迭代10，只读） */
/* 学生侧第一次有了「老师发的文件在哪」的答案。数据全部复用 bootstrap 里的 handouts
   —— **不新增接口、不新增表**；附件是真落盘文件，按类型分流打开，不引任何外部阅读器。 */

function docFileRow(f) {
  const url = '/' + String(f.rel || '').replace(/\\/g, '/');
  const ext = (String(f.name || '').split('.').pop() || '').toLowerCase();
  const size = f.size
    ? (f.size >= 1048576 ? (f.size / 1048576).toFixed(1) + ' MB'
      : Math.max(1, Math.round(f.size / 1024)) + ' KB')
    : '';
  const isPdf = ext === 'pdf';
  const isImg = ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp'].indexOf(ext) >= 0;
  let view = '';
  let hint = '';
  if (isPdf) {
    /* 浏览器内置 PDF 阅读器：零第三方资产（vendor pdf.js 要整体搬 ~3MB，另开一轮评估） */
    view = `<div class="doc-view"><iframe class="doc-pdf" src="${esc(url)}" title="${esc(f.name)}" loading="lazy"></iframe></div>`;
  } else if (isImg) {
    view = `<div class="doc-view"><img class="doc-img" src="${esc(url)}" alt="${esc(f.name)}" loading="lazy"></div>`;
  } else if (ext === 'doc' || ext === 'docx') {
    hint = `<span class="doc-hint">Word 文档不内嵌预览（不引第三方解析库）—— 下载后用 Word 打开；要让学生直接读，把要点写成 Markdown 正文。</span>`;
  } else if (ext === 'md' || ext === 'markdown' || ext === 'txt') {
    hint = `<span class="doc-hint">纯文本 / Markdown 会由浏览器直接呈现，不在这里内联抓取。</span>`;
  } else {
    hint = `<span class="doc-hint">这类文件不内嵌预览，请下载后在本机打开。</span>`;
  }
  return `<div class="doc-file">
    <span class="badge ghost mono">${esc(ext || 'file')}</span>
    <span class="nm">${esc(f.name)}</span>
    ${size ? `<span class="tiny muted mono num">${size}</span>` : ''}
    <span class="spacer"></span>
    <a class="btn sm" href="${esc(url)}" target="_blank" rel="noopener noreferrer"
       title="在新标签页打开">打开</a>
    <a class="btn sm" href="${esc(url)}" download="${esc(f.name)}" title="下载到本机">下载</a>
    ${hint}
  </div>${view}`;
}

function docCard(h) {
  const files = h.files || [];
  const body = String(h.body || '').trim();
  return `<article class="doc" data-doc="${esc(h.id)}">
    <div class="doc-h">
      <span class="badge">${esc(h.part || 'A')} 部分</span>
      <span class="t">${esc(h.title)}</span>
      <span class="spacer"></span>
      <span class="tiny muted">${esc(h.author || '')} · ${esc(String(h.updated_at || '').slice(0, 16))}</span>
    </div>
    <div class="doc-b md">${body ? MD.render(body)
      : '<div class="empty sm">这份讲义只上传了附件，没有正文。</div>'}</div>
    ${files.length ? `<div class="doc-files">${files.map(docFileRow).join('')}</div>`
      : '<div class="doc-files"><div class="tiny muted">没有附件。</div></div>'}
  </article>`;
}

/* ============================================================ 讲义配图 + 放大（迭代11） */
/* 图来自老师的讲义 docx（scripts/extract_figures.py 抽出 → data/figures.json，资料层）。
   两条交互：① #figures 页按章节浏览、点开放大；② 名词卡底下挂上相关配图，与动画对照。
   放大层只用原生 DOM 与现有 CSS，**不引任何第三方查看器**（红线：不许发出外部请求）。 */

function allFigures() { return (STATE.figures && STATE.figures.items) || []; }

/* 一张图可以挂在多张名词卡下 —— 关联写在 data/figures.json 的 terms 字段里 */
function figuresFor(termId) {
  return allFigures().filter(f => (f.terms || []).indexOf(termId) >= 0);
}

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
    /* f.src 是讲义正文自己的插图（assets/img/*.webp）；没有 src 的才是 data/figures.json 里那批 */
    img.src = f.src || ('/static/figures/' + f.file);
    img.alt = (f.label ? f.label + ' ' : '') + (f.caption || '');
    $('#lb-cap').textContent =
      `${f.label ? f.label + ' ' : ''}${f.caption || ''}　·　${this.idx + 1} / ${this.list.length}`;
    const many = this.list.length > 1;
    $('#lb-prev').hidden = !many;
    $('#lb-next').hidden = !many;
  },
};

function figCard(f, i) {
  const alt = esc(f.label + ' ' + f.caption);
  return `<button class="figcard" type="button" data-fig="${esc(f.id)}" data-i="${i}" title="${alt}">
    <span class="figbox"><img src="/static/figures/${esc(f.file)}" alt="${alt}" loading="lazy"></span>
    <span class="figmeta"><b>${esc(f.label)}</b> ${esc(f.caption)}</span>
  </button>`;
}

/* 挂在名词卡下面的一条缩略图（点开走同一套放大层，列表是全量，好左右翻） */
function figStrip(termId) {
  const figs = figuresFor(termId);
  if (!figs.length) return '';
  const all = allFigures();
  return `<div class="figstrip">
    <div class="figstrip-h">讲义配图<span class="tiny muted">点开放大 —— 和上面那张能拖的图对照着看</span></div>
    <div class="figstrip-b">${figs.map(f => {
      const alt = esc(f.label + ' ' + f.caption);
      return `<button class="figthumb" type="button" data-fig="${esc(f.id)}" data-i="${all.indexOf(f)}" title="${alt}">
        <img src="/static/figures/${esc(f.file)}" alt="${alt}" loading="lazy">
        <span class="cap">${esc(f.label)} ${esc(f.caption)}</span>
      </button>`;
    }).join('')}</div>
  </div>`;
}

/* ============================================================ 分栏对照（§3.4） */
function renderDock(part) {
  const dock = $(`#flow-dock-${part}`);
  if (!dock) return;
  const p = (STATE.course || { parts: [] }).parts.find(x => x.id === part) || {};
  const steps = STATE.flows[part] || [];
  const blocked = steps.filter(s => s.state === 'blocked');
  const terms = STATE.terms.filter(t => (t.part || 'A') === part);
  const labs = STATE.labs.filter(l => (l.part || 'A') === part);
  const ov = STATE.overview && STATE.overview.parts ? STATE.overview.parts[part] : null;
  const OV = STATE.overview || {};
  // 本部分的待验收项（总览的 reviews 是全量的，分栏只该显示自己那部分）
  const mine = (OV.reviews || []).filter(r => (r.part || '') === part);
  const nextStep = OV.next_step
    ? steps.find(s => s.id === OV.next_step.step_id) || steps.find(s => s.state !== 'done')
    : steps.find(s => s.state !== 'done');

  dock.innerHTML = `
    <div class="card"><div class="card-b">
      <div class="dock-h"><span>本部分对照</span><span class="spacer"></span><span class="mono">${esc(part)}</span></div>
      <div class="dock-b">
        <div class="dock-row"><span class="k">进度</span><span class="v mono">${ov ? `${ov.steps_done}/${ov.steps_total} 步` : '—'}${ov && ov.steps_doing ? ` · ${ov.steps_doing} 步进行中` : ''}</span></div>
        <div class="dock-row"><span class="k">受阻</span><span class="v">${blocked.length ? esc(blocked.map(s => s.name).join('、')) : '无'}</span></div>
        <div class="dock-row"><span class="k">实验</span><span class="v">${labs.length ? `${labs.length} 条（完成 ${labs.filter(l => l.status === 'done').length}）` : '待添加'}</span></div>
        <div class="dock-row"><span class="k">名词卡</span><span class="v">${terms.length} 张</span></div>
        <div class="dock-row"><span class="k">模块</span><span class="v mono">${esc(p.modules || '—')}</span></div>
        <div class="dock-row"><span class="k">关键库</span><span class="v mono">${esc(p.libs || '—')}</span></div>
      </div>
      ${nextStep ? `<div class="hr"></div>
        <div class="dock-h"><span>我现在该干什么</span></div>
        <div class="dock-b">
          <div class="dock-row"><span class="k">${esc(nextStep.id.toUpperCase())}</span>
            <span class="v">${esc(nextStep.name)}</span></div>
          <div class="dock-row"><span class="k">验收线</span><span class="v">${rich(nextStep.accept)}</span></div>
          <div class="dock-row"><span class="k">坑</span><span class="v">${rich(nextStep.trap)}</span></div>
          <div class="row mt2"><button class="btn sm ghost" data-dock-lab="${esc(part)}">就这一步开实验 ▸</button></div>
        </div>` : ''}
      ${mine.length ? `<div class="hr"></div>
        <div class="dock-h"><span>待验收 · ${mine.length}</span></div>
        <div class="dock-b">${mine.map(r => `<div class="dock-row ovlist-i rev-i">
          <span class="what">${esc(r.label)}</span><span class="who">${esc(r.who)}</span></div>`).join('')}</div>` : ''}
      ${(OV.activity || []).length ? `<div class="hr"></div>
        <div class="dock-h"><span>最近动静</span></div>
        <div class="dock-b">${OV.activity.slice(0, 4).map(a => `<div class="dock-row ovlist-i">
          <span class="who">${esc(a.who)}</span><span class="what">${esc(a.what)}</span></div>`).join('')}</div>` : ''}
    </div></div>`;
}

