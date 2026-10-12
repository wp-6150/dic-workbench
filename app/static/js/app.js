/* ==========================================================================
   app.js —— DIC 课设工作台前端（原生 JS，无依赖）
   信息架构：总览（整个课设）→ A / B / C 三部分（各含 流程 / 名词 / 实验）→ 工具
   ========================================================================== */
(function () {
'use strict';

/* ------------------------------------------------------------- 小工具 */
const $  = (s, r) => (r || document).querySelector(s);
const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
const esc = (s) => String(s == null ? '' : s)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
const nl2br = (s) => esc(s).replace(/\n/g, '<br>');
/* 分数显示：0.667 → 0.67，1 → 1，缺失 → ''（不在页面上留空框） */
const fmtScore = (v) => (typeof v === 'number' ? String(Math.round(v * 100) / 100) : (v == null ? '' : String(v)));
/* 富文本：有 LTX 用它的 rich（**粗体** / `代码`），没有就退回纯转义 */
const rich = (s) => (window.LTX ? LTX.rich(s) : nl2br(s));
/* 公式渲染：LTX 出错时退回 LaTeX 源码文本，保证内容永不丢 */
function renderFormula(tex) {
  if (!window.LTX) return esc(tex);
  /* 剥掉 $ 定界符：数据层两种写法都存在 —— data/terms.json 存 `$$…$$`（手写层
     照 markdown 习惯写的），data/code_refs.json 存裸 TeX。LTX.render 只吃 TeX，
     不剥的话页面上会明晃晃地显示 `$$`。踩过的坑（迭代21）：这个缺陷一直存在，
     但 check_formulas.js 只查「剥掉标签后有没有残留反斜杠」，`$$` 不含反斜杠，
     整条闸门看不见它。 */
  const raw = String(tex == null ? '' : tex).trim()
    .replace(/^\$\$([\s\S]*)\$\$$/, '$1')
    .replace(/^\$([\s\S]*)\$$/, '$1');
  try { return LTX.render(raw); }
  catch (e) { console.warn('公式渲染失败，退回源码：', e); return esc(raw); }
}

function toast(msg, kind) {
  const w = $('#toast-wrap');
  const d = document.createElement('div');
  d.className = 'toast ' + (kind || '');
  d.textContent = msg;
  w.appendChild(d);
  setTimeout(() => { d.style.opacity = '0'; d.style.transition = 'opacity .3s'; }, 2400);
  setTimeout(() => d.remove(), 2800);
}

/* 复制一段文本（迭代09 · UX-09-02）。
   为什么不能直接用 navigator.clipboard：同学用的是 http://10.161.x.x:8770，
   **非安全上下文**下 navigator.clipboard 直接是 undefined —— 恰恰在最需要它的手机上会静默失效。
   所以先试新 API，再退到临时 textarea + execCommand；两条都不行就说清楚"请长按地址复制"。 */
function copyText(text, btn) {
  const done = () => toast('已复制：' + text, 'ok');
  const fallback = () => {
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.cssText = 'position:fixed;left:-9999px;top:0';
      document.body.appendChild(ta);
      ta.select();
      ta.setSelectionRange(0, text.length);
      const ok = document.execCommand('copy');
      ta.remove();
      ok ? done() : toast('这个浏览器不让自动复制 —— 请长按上面的地址复制', 'warn');
    } catch (e) {
      toast('这个浏览器不让自动复制 —— 请长按上面的地址复制', 'warn');
    }
  };
  if (btn) { btn.disabled = true; setTimeout(() => { btn.disabled = false; }, 900); }
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(done).catch(fallback);
  } else {
    fallback();
  }
}

/* ------------------------------------------------------------- 状态 */
const PARTS = ['A', 'B', 'C'];
const STATE = {
  course: null, flows: {}, terms: [], upload_types: [],
  labs: [], uploads: [], conflicts: [], syncs: [],
  handouts: [], drafts: [], tasks: [], audit: [],
  labFilter: {}, labQuery: {}, termGroup: {},
  /* 升级描述 §3.4 / §3.1 新增：总览实时状态 + 复述 */
  overview: null, recite: {}, reciteMastery: {}, reciteStats: null,
  reciteMode: false, navFold: false,
  /* 迭代10：名词解释的离线交互动画规格（资料层，走 bootstrap 出口）+ 讲义筛选态 */
  animations: null, docsFilter: 'all',
  /* 迭代11：讲义配图（资料层）+ 配图筛选态 */
  figures: { items: [] }, figFilter: 'all',
  /* 迭代15：真人反馈（不在 bootstrap 里，按需拉） */
  feedback: [],
  /* 「我的实验」页的筛选态（跨部分，所以不放进 labFilter/labQuery） */
  mineQuery: '', mineOnly: 'all', mineView: false,
};

/* 复述四问 —— 与服务端 app/learn.py 的 QUESTIONS 一一对应，改一处要改两处 */
const RECITE_QS = [
  ['q1', '它解决什么问题', '针对什么困难、不用它行不行'],
  ['q2', '它怎样工作', '别人按你说的能自己推一遍'],
  ['q3', '它什么时候会失败', '条件、边界、什么情况下不成立'],
  ['q4', '它怎样迁移到你的课设任务', '挂到你自己的实验 / 数据 / 记录上'],
];

const PART_LABEL = {
  A: '立体视觉标定与三维重建',
  B: '2D-DIC 图像匹配引擎',
  C: '变形后处理与系统封装',
};
const PART_SHORT = { A: '标定与三维重建', B: '2D-DIC 引擎', C: '后处理与封装' };

const VIEWS = {
  guide: ['毕业设计指导', '三个章节 —— 章节一已有讲义（第1~4章 · 25 节），章节二/三等老师发布'],
  overview: ['总览', '整个课设的进度 —— 三部分 + 数据接口链'],
  docs: ['讲义与资料', '老师放的讲义正文与附件（Word / Markdown / PDF）—— 只读'],
  figures: ['讲义配图', '从讲义 docx 抽出的插图 —— 点开放大，可与名词卡里的动画对照着看'],
  'a-flow': ['A · 总览流程', PART_LABEL.A],
  'a-terms': ['A · 名词解释', '① 定义 ② 通俗化解释 —— 公式与代码落点收在「展开看细节」里'],
  'a-labs': ['A · 实验', '板块初始为空 —— 项目名称 / 流程 / 实验数据 / 结果 由你自己添加'],
  'b-flow': ['B · 总览流程', PART_LABEL.B],
  'b-terms': ['B · 名词解释', '① 定义 ② 通俗化解释'],
  'b-labs': ['B · 实验', '内容后续开发 —— 现在也可以先建占位条目'],
  'c-flow': ['C · 总览流程', PART_LABEL.C],
  'c-terms': ['C · 名词解释', '① 定义 ② 通俗化解释'],
  'c-labs': ['C · 实验', '内容后续开发 —— 现在也可以先建占位条目'],
  upload: ['结果上传', '按实验类型 + 用户自动归档'],
  mine: ['我的实验', '三个部分的实验汇总 —— 含你自己新建的（名称 / 流程 / 数据 / 结果）'],
  sync: ['协同同步', 'SMB 共享目录 + 内网 Git'],
  teacher: ['讲课台', '老师：放讲义 → 自动生成名词解释 → 审阅发布 → 布置任务与实验'],
};

const STATUS_LABEL = {
  planned: '未开展', running: '进行中', done: '已完成',
  blocked: '受阻', dropped: '已放弃',
};
const STATUS_BADGE = {
  planned: 'muted', running: 'warn', done: 'ok', blocked: 'danger', dropped: 'muted',
};
const STEP_STATE = {
  todo: ['待办', 'muted'], doing: ['进行中', 'warn'],
  done: ['已完成', 'ok'], blocked: ['受阻', 'danger'], na: ['不适用', 'muted'],
};

/* A 部分的验收线：工作台与毕设标准的唯一接口 */
const ACCEPT_LINES = [
  ['重投影误差 RMS',  'rms_px < 0.3',       '内参质量底线'],
  ['fx 与 fy 一致性', '|fx−fy|/fx < 1%',    '像元方形度'],
  ['单张图突刺',       '< 2× 均值',          '剔除异常图'],
  ['角点抖动',        '< 0.05 px',          '亚像素稳定性'],
  ['标定板覆盖度',     '多帧累计 > 90%',     '口径为累计覆盖，非单帧面积占比'],
  ['fx 重复性',       'σ_fx < 0.5%',        '多次标定的一致度'],
  ['Python ↔ MATLAB', '内参差 < 1%',        '双实现对标'],
  ['三角化 3D 点误差', '< 0.001 m',          'A 子系统验收指标'],
];

/* ============================================================ 路由 */
function route() {
  let v = (location.hash || '#guide').slice(1);
  if (!VIEWS[v]) v = 'guide';
  $$('.nav-i').forEach(n => n.classList.toggle('on', n.dataset.v === v));
  $$('.view').forEach(s => s.classList.toggle('on', s.id === 'v-' + v));
  $('#vtitle').textContent = VIEWS[v][0];
  $('#vsub').textContent = VIEWS[v][1];
  $('#body').scrollTop = 0;
  window.scrollTo(0, 0);
  if (v === 'guide') renderGuide();
  if (v === 'overview') renderOverview();
  if (v === 'docs') renderDocs();
  if (v === 'figures') renderFigures();
  if (v === 'mine') renderMine();
  if (v === 'teacher') loadAudit();
  /* 切到名词解释页时必须显式重画一次画布（迭代10 智能审查发现的真问题）：
     boot() 的顺序是 route() → load()，所以从默认的 #overview 进来时，renderTerms 是在
     display:none 里跑的 —— canvas.clientWidth 为 0，paint() 直接 return，整块画布会是空白，
     只有刷新到 #a-terms 才画得出来。放在 rAF 里是因为要等 .on 类生效、拿到真实宽度。 */
  if (window.ANIM) requestAnimationFrame(() => ANIM.repaint());
}
window.addEventListener('hashchange', route);

/* ==================================================== 加载与刷新 */
async function load() {
  try {
    const d = await API.bootstrap();
    Object.assign(STATE, {
      course: d.course, flows: d.flows || {}, terms: d.terms || [],
      upload_types: d.upload_types || [],
      labs: d.labs || [], uploads: d.uploads || [],
      conflicts: d.conflicts || [], syncs: d.syncs || [],
      handouts: d.handouts || [], drafts: d.drafts || [], tasks: d.tasks || [],
      animations: d.animations || null,
      figures: d.figures || { items: [] },
      codeRefs: (d.code_refs && d.code_refs.items) || [],
    });
    /* 动画规格交给播放器（本地代码，不发任何请求） */
    if (window.ANIM) ANIM.setData(STATE.animations);
    $('#nav-course').textContent = STATE.course ? STATE.course.title : '';
    $('#db-stat').textContent = `${STATE.labs.length} 实验 · ${STATE.uploads.length} 上传`;
    renderAll();
    loadParamRefs();
    loadGuide();        // 毕业设计指导页：讲义目录树 + 我的阅读进度
    loadOverview();     // 实时状态卡墙：只读聚合，失败不影响页面其余部分
    loadRecite();       // 复述记录：读不到就一句「不可读」，不假装有数据
  } catch (e) {
    $('#db-stat').textContent = '未连接';
    toast('无法连接本地服务：' + e.message + '（请确认已双击 启动.bat）', 'err');
  }
}

/* 总览实时状态：单一接口，失败静默降级 */
async function loadOverview() {
  try {
    STATE.overview = await API.overview();
  } catch (e) {
    STATE.overview = null;
  }
  renderOverviewStatus();
  PARTS.forEach(p => renderDock(p));
}

function renderAll() {
  renderGuide();
  renderOverview();
  renderDocs();
  renderFigures();
  PARTS.forEach(p => { renderFlow(p); renderDock(p); renderTerms(p); renderLabs(p); });
  renderMine();
  renderUploadForm();
  renderUploads();
  renderSync();
  renderTeacher();
}

/* ==================================================== 毕业设计指导页
   结构：dic 入口标记 + 三行章节标题（都可点）→ 展开后是「第N章 → N.N 节 → 正文」。
   讲义树来自 data/guide.json（生成层），阅读状态来自 section_read 表（记录层）——
   两者不能混：前者是老师给的内容，后者是"我学到哪了"（进程展示）。
   章节二/三老师还没发讲义，展开后只有 B/C 的三栏入口 + 「待发布」。
============================================================================ */

/* 展开状态放在 STATE 里而不是 DOM 里：renderGuide 会整块重画，
   靠 DOM 记状态的话每标一次阅读进度就会把所有折叠面板弹回原位 */
function guideOpen() {
  if (!STATE.guideOpen) STATE.guideOpen = { chap: 'ch1', sections: {}, books: {} };
  return STATE.guideOpen;
}

function renderGuideChaps() {
  const host = $('#guide-chaps');
  if (!host) return;
  const g = STATE.guide || { chapters: [] };
  const open = guideOpen();
  if (!g.chapters || !g.chapters.length) {
    host.innerHTML = '<div class="empty sm">讲义目录还没生成 —— 跑一次 '
      + '<span class="mono">scripts/build_guide.py</span> 就有了</div>';
    return;
  }
  host.innerHTML = g.chapters.map(ch => {
    const on = open.chap === ch.id;
    const has = ch.books && ch.books.length;
    const badge = has
      ? `<span class="badge ${ch.percent >= 100 ? 'ok' : ''}">${ch.done}/${ch.total} 节</span>`
      : '<span class="badge muted">待发布</span>';
    const bar = has
      ? `<div class="gbar"><i style="width:${ch.percent}%"></i></div>`
      : '';
    return `<div class="gchap ${on ? 'on' : ''}" data-gchap="${esc(ch.id)}">
      <span class="t">${esc(ch.title)}</span>
      <span class="g-tail">${bar}${badge}<span class="arw">${on ? '▾' : '▸'}</span></span></div>`;
  }).join('');
}

function renderGuideBody() {
  const host = $('#guide-body');
  if (!host) return;
  const g = STATE.guide || { chapters: [] };
  const open = guideOpen();
  const ch = (g.chapters || []).find(c => c.id === open.chap);
  if (!ch) { host.innerHTML = '<div class="empty sm">上面选一个章节</div>'; return; }

  // 章节二/三：老师还没发讲义。按 R7-Q1 的结论，**入口保留、内容留空** ——
  // 学生能看见"这一章将来会有 B1/B2/B3"，而不是一片空白。
  if (!ch.books || !ch.books.length) {
    host.innerHTML = `
      <div class="card"><div class="card-h"><h2>${esc(ch.title)}</h2>
        <span class="spacer"></span><span class="badge muted">讲义待发布</span></div>
      <div class="card-b">
        <div class="callout warn"><span class="ic"></span><div>
          <b>老师尚未发布这一章的讲义。</b>
          按毕业设计指导的划分，它对应 <b>${esc(ch.part)} 部分</b>；
          讲义到位后这一页会自动长出来，不需要改代码。
        </div></div>
        <div class="row mt3">
          ${partEntries(ch.part)}
        </div>
      </div></div>`;
    return;
  }

  const bySection = termsBySection();
  const byRef = codeRefsBySection();
  const books = ch.books.map(bk => {
    const bkey = ch.id + '/' + (bk.no == null ? 'ref' : bk.no);
    const bon = open.books[bkey] !== false;   // 默认展开
    const inner = (bk.sections || []).map(s => {
      const son = !!open.sections[s.id];
      /* 用 s.title 而不是 s.section 取名词 —— 目录树里的节对象**没有 section 字段**
         （keys 只有 body/figures/id/num/subs/title），而 title 与 data/terms.json 的
         section 值逐字相同（实测 22/22 全中）。写成 s.section 的话永远是 undefined，
         页面会静默地一个名词都挂不上 —— 这个坑踩过一次。 */
      const terms = bySection[sectionKey(s)] || [];
      const refs = byRef[sectionKey(s)] || [];
      return `<div class="gsec">
        <div class="gsec-h" data-gsec="${esc(s.id)}">
          <span class="arw">${son ? '▾' : '▸'}</span>
          <span class="t">${esc(s.title)}</span>
          <span class="g-tail">
            ${terms.length ? `<span class="badge muted">${terms.length} 名词</span>` : ''}
            ${refs.length ? `<span class="badge muted">${refs.length} 代码对照</span>` : ''}
            ${readStat(s)}
          </span>
        </div>
        ${son ? `<div class="gsec-b">${sectionBody(s.body)}${codeBlock(refs)}${termsBlock(terms)}</div>` : ''}
      </div>`;
    }).join('');
    const intro = bk.intro
      ? `<div class="gsec"><div class="gsec-b gsec-b-flat">${MD.render(bk.intro)}</div></div>`
      : '';
    return `<div class="gbook">
      <div class="gbook-h" data-gbook="${esc(bkey)}">
        <span class="arw">${bon ? '▾' : '▸'}</span>
        <span class="t">${esc(bk.title)}</span>
        <span class="g-tail"><span class="tiny muted">${bk.done || 0}/${bk.total || 0} 已懂</span></span>
      </div>
      <div class="gbook-b ${bon ? '' : 'hide'}">${intro}${inner || '<div class="empty sm">这一章还没有小节</div>'}</div>
    </div>`;
  }).join('');
  host.innerHTML = books;
}

/* 「进程展示」：三档阅读状态。分母是讲义真正解析出的小节数（见 build_guide.py），
   不是写死的常数 —— 老师多发一章，进度条自己就变长了。 */
function readStat(s) {
  const cur = s.status || '未读';
  const btns = ['未读', '在读', '已懂'].map(v =>
    `<button data-read="${esc(s.id)}" data-to="${v}" class="${v === cur ? 'on' : ''}">${v}</button>`
  ).join('');
  return `<span class="gstat" onclick="event.stopPropagation()">${btns}</span>`;
}

/* 讲义正文里混着 markdown（标题 / 图 / 表格 / 公式），必须过 MD.render 才不至于
   把 `![图1.1 …](…)` 原样显示出来。这也是修 md.js 双重转义那条路线的真实用户。 */
function sectionBody(body) {
  if (!body) return '<div class="empty sm">这一节没有正文</div>';
  return window.MD ? `<div class="doc-b md">${MD.render(body)}</div>` : nl2br(body);
}

/* 挂在节下的名词解释：只列「这个词在这一节出现过」，完整卡片仍在名词解释页 */
function termsBlock(terms) {
  if (!terms.length) return '';
  return `<div class="gterms"><div class="gt-t">本节名词解释（${terms.length}）</div>`
    + terms.map(t => `<div class="gterm"><span class="gt-n">${esc(t.term)}</span>`
        + (t.en ? ` <span class="tiny muted">${esc(t.en)}</span>` : '')
        + `<div class="mt1 small">${rich(t.def || '')}</div></div>`).join('')
    + `</div>`;
}

/* 代码对照卡（用户 m00663 只选了这一种形态）：函数 → 作用 → 对应公式 → 对应数据文件。
   按 section 挂在讲义小节下，和名词解释并列 —— 讲义的 §1.6/§2.7/§3.5/§4.7
   本来就是「代码对照」小节，卡片上那四行就是它的正文结构。 */
function codeBlock(refs) {
  if (!refs.length) return '';
  const cards = refs.map(r => {
    const fx = r.formula ? `<div class="cr-fx">${renderFormula(r.formula)}</div>` : '';
    const code = r.code
      ? `<div class="cr-code"><span class="tiny muted">代码</span><pre class="mono">${esc(r.code)}</pre></div>` : '';
    return `<div class="cr">
      <div class="cr-h"><span class="cr-n">${esc(r.name)}</span>`
        + (r.func ? `<span class="cr-f tiny mono muted">${esc(r.func)}</span>` : '') + `</div>
      <div class="cr-b">
        <div class="cr-w"><span class="tiny muted">作用</span><div class="small">${rich(r.what)}</div></div>
        ${fx}
        <div class="cr-file"><span class="tiny muted">数据文件</span> <span class="mono small">${esc(r.file)}</span></div>
        ${code}
        ${r.src ? `<div class="tiny dim mt1">出处：${esc(r.src)}</div>` : ''}
      </div></div>`;
  }).join('');
  return `<div class="gcode"><div class="gt-t">代码对照（${refs.length}）</div>${cards}</div>`;
}

/* 按小节标题索引，与 termsBySection 同一个键约定 */
function codeRefsBySection() {
  if (STATE._codeBySection) return STATE._codeBySection;
  const out = {};
  (STATE.codeRefs || []).forEach(r => {
    const k = (r.section || '').trim();
    if (!k) return;
    (out[k] = out[k] || []).push(r);
  });
  STATE._codeBySection = out;
  return out;
}

/* 目录树的节 → 名词卡的 section 键。两者都是「N.N 小节名」这一个字符串，
   拿 title 直接查表即可；单独抽成函数是为了把这个约定写在一处。 */
function sectionKey(s) {
  return (s.title || '').trim();
}

function termsBySection() {
  if (STATE._termsBySection) return STATE._termsBySection;
  const out = {};
  (STATE.terms || []).forEach(t => {
    const k = (t.section || '').trim();
    if (!k) return;
    (out[k] = out[k] || []).push(t);
  });
  STATE._termsBySection = out;
  return out;
}

/* 章节二/三的"入口保留、内容留空"：把 B/C 的三栏入口摆出来（R7-Q1） */
function partEntries(part) {
  const p = String(part || '').toLowerCase();
  return [['flow', '总览流程'], ['terms', '名词解释'], ['labs', '实验']].map(([k, label]) =>
    `<a class="btn sm ghost" href="#${p}-${k}">${label} →</a>`).join(' ');
}

async function loadGuide() {
  const host = $('#guide-body');
  try {
    /* 服务端返回的是信封 {guide, rows, stats} —— 只取 guide 那一层。
       直接存整个信封的话 STATE.guide.chapters 是 undefined，页面会一直停在
       「讲义目录还没生成」，而接口其实一切正常（这个坑踩过一次）。 */
    const d = await API.guide.get('');
    STATE.guide = d.guide || { chapters: [] };
    STATE.guideRows = d.rows || [];
  } catch (e) {
    if (host) host.innerHTML = `<div class="empty sm">讲义目录读不出来：${esc(e.message)}</div>`;
    return;
  }
  renderGuide();
}

function renderGuide() {
  renderGuideChaps();
  renderGuideBody();
}

/* ============================================================ 总览 */
function partProgress(pid) {
  const steps = (STATE.flows[pid] || []);
  const done = steps.filter(s => s.state === 'done').length;
  const labs = STATE.labs.filter(l => (l.part || 'A') === pid);
  const labsDone = labs.filter(l => l.status === 'done').length;
  const pct = steps.length ? Math.round(done / steps.length * 100) : 0;
  return { steps, done, total: steps.length, pct, labs: labs.length, labsDone };
}

function renderOverview() {
  const c = STATE.course || { title: '', final: '', parts: [], interfaces: [] };
  $('#ov-final').textContent = '最终交付：' + (c.final || '');

  $('#ov-parts').innerHTML = (c.parts && c.parts.length ? c.parts : PARTS.map(id => ({ id, name: PART_LABEL[id] })))
    .map(p => {
      const pr = partProgress(p.id);
      return `<div class="card"><div class="card-b">
        <div class="row">
          <span class="badge lg">${esc(p.id)}</span>
          <b style="font-size:var(--fs-15)">${esc(p.name)}</b>
          <span class="spacer"></span>
          <span class="mono tiny muted">${pr.done}/${pr.total} 步</span>
        </div>
        <p class="dim small mt3">${esc(p.desc || '')}</p>
        <div class="mt4"><div class="bar"><i style="width:${pr.pct}%"></i></div>
          <div class="row mt2">
            <span class="tiny muted">${pr.labs ? `${pr.labs} 条实验（完成 ${pr.labsDone}）` : '实验待添加'}</span>
            <span class="spacer"></span><span class="tiny mono">${pr.pct}%</span>
          </div></div>
        <div class="tiny muted mt3 mono">${esc(p.modules || '')}</div>
      </div></div>`;
    }).join('');

  $('#ov-interfaces').innerHTML =
    `<thead><tr><th>接口</th><th>生产者</th><th>消费者</th><th>格式</th></tr></thead><tbody>` +
    (c.interfaces || []).map(i =>
      `<tr><td>${esc(i.name)}</td>
        <td><span class="badge">${esc(i.from)}</span></td>
        <td class="dim">${esc(i.to)}</td>
        <td class="mono small">${esc(i.fmt)}</td></tr>`).join('') + '</tbody>';

  /* 今日三件事：跨三部分取 */
  const todos = [];
  const seen = new Set();
  const add = (t, d, st) => { if (!seen.has(t)) { seen.add(t); todos.push([t, d, st]); } };
  for (const pid of PARTS) {
    const next = (STATE.flows[pid] || []).find(s => s.state === 'todo' || s.state === 'doing');
    if (next) { add(`${next.id.toUpperCase()} ${next.name}`, next.accept, next.state); break; }
  }
  if (!STATE.labs.length)
    add('实验板块填写', 'A/B/C 各部分的实验 —— 项目名称 / 流程 / 实验数据 / 结果，由你自己添加', 'todo');
  const blocked = [];
  for (const pid of PARTS)
    for (const s of (STATE.flows[pid] || []))
      if (s.state === 'blocked') blocked.push(s);
  if (blocked.length)
    add(`${blocked[0].id.toUpperCase()} ${blocked[0].name}（受阻）`, blocked[0].trap, 'blocked');
  else
    add('上传一条 DIC 结果', '参数引用必填，归档路径自动拼接', 'todo');
  todos.length = Math.min(todos.length, 3);

  $('#ov-todo').innerHTML = todos.length ? todos.map(([t, d, st], i) => {
    const [lab, cls] = STEP_STATE[st] || STEP_STATE.todo;
    return `<div class="step">
      <div class="no">${i + 1}</div>
      <div><h3>${esc(t)}<span class="badge ${cls}">${lab}</span></h3>
        <div class="dim small">${esc(d)}</div></div>
    </div>`;
  }).join('') : `<div class="card-b dim small">三个部分的流程全部完成。</div>`;

  renderOverviewTeacher();
  renderOverviewStatus();
}

/* 实时状态卡墙（§3.4）。数据全部来自既有表 —— 单一只读接口 /api/overview，
   没有新表、没有第二个接口。取不到就显示一句「读取不到」，不编数字。 */
function renderOverviewStatus() {
  const host = $('#ov-status');
  if (!host) return;
  // 这一段会被调用两次：boot 时 renderOverview() 先跑一次（此时 /api/overview
  // 还没回来，显示「读不到」），随后 loadOverview() 拿到数据再跑一次。
  // 所以必须把**所有**同名节点清掉：`$('#ov-status2')` 只取第一个，第二个会留下
  // 变成重复 id（同样的卡看两遍）。用 querySelectorAll 逐个 remove 才是幂等的。
  document.querySelectorAll('#ov-status2').forEach(el => el.remove());
  const OV = STATE.overview;
  if (!OV || !OV.capabilities) {
    host.innerHTML = `<div class="empty sm">读不到实时状态 —— 双击 启动.bat 后刷新页面</div>`;
    return;
  }
  const C = OV.capabilities;
  const cards = [
    { v: C.lab_total, l: '实验总数', x: `进行中 ${C.lab_doing} · 受阻 ${C.lab_blocked}`, acc: !!C.lab_doing },
    { v: C.upload_total, l: '已上传结果', x: '含归档路径与参数引用' },
    { v: C.task_open + C.task_doing, l: '老师布置未完成', x: `进行中 ${C.task_doing}` },
    { v: C.conflict_open, l: '未解决冲突', x: C.conflict_open ? '冲突不许静默覆盖' : '三方口径一致', warn: !!C.conflict_open },
    { v: C.draft_pending, l: '待审阅名词草稿', x: C.draft_pending ? '审阅后才进名词页' : '没有积压' },
    { v: C.sample_active, l: '原始采集记录', x: '采样台账（刻意为空）' },
  ];
  host.innerHTML = cards.map(c => `<div class="card"><div class="card-b">
    <div class="stat">
      <span class="stat-v ${c.acc ? 'acc' : ''}" style="${c.warn ? 'color:var(--danger)' : ''}">${c.v}</span>
      <span class="stat-l">${esc(c.l)}</span>
      <span class="stat-x">${esc(c.x)}</span>
    </div>
  </div></div>`).join('');

  const next = OV.next_step;
  const revs = OV.reviews || [];
  const acts = OV.activity || [];
  const owners = Object.entries(OV.owners || {}).sort((a, b) => b[1] - a[1]);
  host.insertAdjacentHTML('afterend', `
    <div class="grid g3 mt3" id="ov-status2">
      <div class="card"><div class="card-b">
        <div class="dock-h"><span>下一步</span></div>
        ${next ? `<div class="ovlist-i"><span class="badge warn">${esc(next.status)}</span>
          <span class="who">${esc(next.step_id.toUpperCase())}</span></div>` : '—'}
        <div class="mt2"><span class="link small" data-goview="a-flow">去流程页改状态 ▸</span></div>
      </div></div>
      <div class="card"><div class="card-b">
        <div class="dock-h"><span>待验收 ${revs.length}</span></div>
        <div class="ovlist">${revs.length ? revs.map(r => `<div class="ovlist-i rev-i ${r.kind === 'lab' ? 'ok' : ''}">
          <span class="badge">${esc(r.part || '-')}</span>
          <span class="what">${esc(r.label)}</span>
          <span class="when">${esc(r.who || '')}</span></div>`).join('')
          : '<span class="tiny muted">没有待验收项</span>'}</div>
      </div></div>
      <div class="card"><div class="card-b">
        <div class="dock-h"><span>最近动静</span></div>
        <div class="ovlist">${acts.length ? acts.map(a => `<div class="ovlist-i">
          <span class="who">${esc(a.who)}</span>
          <span class="what">${esc(a.what)}</span>
          <span class="when">${esc((a.when || '').slice(5, 16))}</span></div>`).join('')
          : '<span class="tiny muted">还没有上传或发布记录</span>'}</div>
        ${owners.length ? `<div class="hr"></div><div class="dock-h"><span>参与人</span></div>
          <div class="dock-b">${owners.map(([w, n]) => `<div class="dock-row">
            <span class="k">${esc(w || '未署名')}</span><span class="v mono">${n} 条实验</span></div>`).join('')}</div>` : ''}
      </div></div>
    </div>`);
}

/* ============================================================ 流程 */
function renderFlow(part) {
  const p = (STATE.course.parts || []).find(x => x.id === part) || {};
  const head = $(`#flow-head-${part}`);
  if (head) head.innerHTML = `<div class="card mt2"><div class="card-b">
      <div class="row"><span class="badge lg">${esc(part)}</span>
        <b style="font-size:var(--fs-17)">${esc(p.name || PART_LABEL[part])}</b></div>
      <p class="dim small mt3">${esc(p.desc || '')}</p>
      <div class="row mt3">
        <span class="tiny muted mono">${esc(p.modules || '')}</span>
      </div>
      <div class="tiny muted mt2">关键库：${esc(p.libs || '')}</div>
    </div></div>`;

  const CHOICES = [['todo', '待办'], ['doing', '进行中'], ['done', '已完成'], ['blocked', '受阻']];
  const steps = STATE.flows[part] || [];
  const box = $(`#flow-steps-${part}`);
  if (box) box.innerHTML = steps.map(s => {
    const [lab, cls] = STEP_STATE[s.state] || STEP_STATE.todo;
    return `<div class="step ${s.state}">
      <div class="no">${s.no}</div>
      <div>
        <h3>${esc(s.name)}<span class="badge ${cls}">${lab}</span>
          <span class="spacer"></span>
          <span class="row tight" style="gap:4px">${CHOICES.map(([k, t]) =>
            `<span class="chip ${s.state === k ? 'on' : ''}" data-step="${esc(s.id)}" data-st="${k}">${t}</span>`
          ).join('')}</span>
        </h3>
        <dl class="kv">
          <dt>输入</dt><dd>${rich(s.in)}</dd>
          <dt>输出</dt><dd><span class="mono">${rich(s.out)}</span></dd>
          <dt>关键调用</dt><dd><span class="mono">${rich(s.call)}</span></dd>
          <dt>验收线</dt><dd>${rich(s.accept)}</dd>
          <dt>坑</dt><dd>${rich(s.trap)}</dd>
        </dl>
      </div>
    </div>`;
  }).join('') || `<div class="card-b dim small">本部分流程待补充。</div>`;

  /* A 部分附验收线表 */
  const host = $(`#v-${part.toLowerCase()}-flow`);
  if (part === 'A' && host && !$('#accept-card')) {
    host.insertAdjacentHTML('beforeend',
      `<div class="sec-t"><h2>验收线</h2><span class="hint">工作台与毕设标准的唯一接口 —— 改标准只改这里</span></div>
       <div class="card" id="accept-card"><div class="card-b flush tbl-wrap"><table class="tbl">
        <thead><tr><th>验收项</th><th>标准</th><th>为什么卡这一条</th></tr></thead><tbody>` +
        ACCEPT_LINES.map(([a, b, c2]) =>
          `<tr><td>${esc(a)}</td><td class="num">${esc(b)}</td><td class="dim">${esc(c2)}</td></tr>`).join('') +
        `</tbody></table></div></div>`);
  }
}

/* ============================================================ 名词 */
function renderTerms(part) {
  const host = $(`#terms-${part}`);
  if (!host) return;
  const all = STATE.terms.filter(t => (t.part || 'A') === part);
  const groups = Array.from(new Set(all.map(t => t.group)));
  const cur = STATE.termGroup[part] || 'all';

  const chips = [`<span class="chip ${cur === 'all' ? 'on' : ''}" data-tg="all">全部 ${all.length}</span>`]
    .concat(groups.map(g => {
      const n = all.filter(t => t.group === g).length;
      return `<span class="chip ${cur === g ? 'on' : ''}" data-tg="${esc(g)}">${esc(g)} ${n}</span>`;
    })).join('');

  const list = cur === 'all' ? all : all.filter(t => t.group === cur);

  host.innerHTML = `
    <div class="callout mt2"><span class="ic"></span><div>
      <b>名词解释</b>：① <b>定义</b>（讲义原句）② <b>通俗化解释</b>（讲给没学过的人听）。
      公式与代码落点收在「展开看细节」里 —— 它们是核对用的细节，不是第一遍要背的东西。
      卡片右侧的<b>自测</b>只出一道题；想真正确认自己懂了，用下面的<b>复述</b>（四问 · 离线评分）。
    </div></div>
    <div class="row mt4">${chips}</div>
    <div class="mt4" style="display:flex;flex-direction:column;gap:16px">
      ${list.length ? list.map(t => {
        const tid = esc(t.id);
        const pre = (t.prereq || []).map(pid => {
          const p = STATE.terms.find(x => x.id === pid);
          return p ? `<span class="badge">前置 · ${esc(p.term)}</span>` : '';
        }).join('');
        const hasMore = !!(t.formula || t.code);
        return `<div class="term" data-tid="${tid}">
          <div class="term-h">
            <span class="t">${esc(t.term)}</span>
            <span class="en">${esc(t.en)}</span>
            <span class="badge">${esc(t.group)}</span>
            ${(t.source && t.source.from === 'teacher')
              ? `<span class="badge ok">老师讲义</span>` : ''}
            ${reciteBadge(t.id)}
            <span class="spacer"></span>${pre}
            ${t.quiz ? `<button class="btn sm ghost" data-term-quiz="${tid}"
              title="只出一道题 —— 想真正确认自己懂了，用下面的复述">自测 ▾</button>` : ''}
          </div>
          <div class="term-b">
            <div class="feyn"><div class="lab"><span class="n">①</span>定义</div>
              <div class="val">${rich(t.def)}</div></div>
            <div class="feyn"><div class="lab"><span class="n">②</span>通俗化解释</div>
              <div class="val">${rich(t.plain)}</div></div>
            ${hasMore ? `
            <div class="term-fold">
              <span class="link small" data-term-more="${tid}">展开看细节：公式 · 代码落点 ▾</span>
            </div>
            <div class="hide" id="more-${tid}">
              ${t.formula ? `<div class="feyn"><div class="lab"><span class="n">③</span>公式</div>
                <div class="val"><div class="formula fx-wrap">${renderFormula(t.formula)}</div></div></div>` : ''}
              ${t.code ? `<div class="feyn"><div class="lab"><span class="n">④</span>代码落点</div>
                <div class="val"><span class="code">${rich(t.code)}</span></div></div>` : ''}
            </div>` : ''}
            ${t.quiz ? `
            <div class="hide" id="quizbox-${tid}">
              <div class="feyn"><div class="lab"><span class="n">⑤</span>自测</div>
                <div class="val">${rich(t.quiz)}</div></div>
            </div>` : ''}
            ${(window.ANIM ? ANIM.html(t.id) : '')}
            ${figStrip(t.id)}
          </div>
          ${reciteSection(t)}
        </div>`;
      }).join('')
        : `<div class="empty"><div class="big">本部分还没有名词卡</div>
            <div class="sm">在 data/terms.json 里加一条（part 填 "${part}"）即可。</div></div>`}
    </div>`;

  host.classList.toggle('recite-mode', !!STATE.reciteMode);
  /* 挂交互动画：只对 data/animations.json 里登记过的术语生效，其余卡片照旧只有文字。
     mount 自带幂等（data-anim-on 标记），重复渲染不会重复绑定。 */
  if (window.ANIM) ANIM.mount(host);
  renderReciteStat();
}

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

function renderDocs() {
  const host = $('#docs-list');
  if (!host) return;
  const all = STATE.handouts || [];
  const cur = STATE.docsFilter || 'all';
  const parts = Array.from(new Set(all.map(h => h.part || 'A'))).sort();
  $('#docs-filter').innerHTML =
    [`<span class="chip ${cur === 'all' ? 'on' : ''}" data-df="all">全部 ${all.length}</span>`]
      .concat(parts.map(p => {
        const n = all.filter(h => (h.part || 'A') === p).length;
        return `<span class="chip ${cur === p ? 'on' : ''}" data-df="${esc(p)}">${esc(p)} 部分 ${n}</span>`;
      })).join('');

  const list = cur === 'all' ? all : all.filter(h => (h.part || 'A') === cur);
  if (!list.length) {
    host.innerHTML = `<div class="empty"><div class="big">还没有讲义</div>
      <div class="sm">讲义由老师在「讲课台 · ① 放讲义」发布：正文写 Markdown（支持 <span class="mono">$公式$</span>），
      原始 Word / PDF 作为附件一起落盘。发布后这一页立刻能看到 —— 学生不用再去问「文件在哪」。</div></div>`;
    return;
  }
  host.innerHTML = list.map(docCard).join('');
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
    img.src = '/static/figures/' + f.file;
    img.alt = f.label + ' ' + f.caption;
    $('#lb-cap').textContent =
      `${f.label} ${f.caption}　·　${this.idx + 1} / ${this.list.length}`;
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

function renderFigures() {
  const host = $('#fig-list');
  if (!host) return;
  const all = allFigures();
  const cur = STATE.figFilter || 'all';
  const chapters = Array.from(new Set(all.map(f => f.chapter || '未分章')));
  $('#fig-filter').innerHTML =
    [`<span class="chip ${cur === 'all' ? 'on' : ''}" data-ff="all">全部 ${all.length}</span>`]
      .concat(chapters.map(c => {
        const n = all.filter(f => (f.chapter || '未分章') === c).length;
        return `<span class="chip ${cur === c ? 'on' : ''}" data-ff="${esc(c)}">${esc(c)} ${n}</span>`;
      })).join('');

  if (!all.length) {
    host.innerHTML = `<div class="empty"><div class="big">还没有讲义配图</div>
      <div class="sm">配图是从老师的讲义 docx 里抽出来的。把 docx 路径传给
      <span class="mono">scripts/extract_figures.py</span> 重新生成
      <span class="mono">data/figures.json</span> 与 <span class="mono">app/static/figures/</span> 即可；
      抽出后名词卡会自动挂上相关的那几张。</div></div>`;
    return;
  }

  const show = cur === 'all' ? all : all.filter(f => (f.chapter || '未分章') === cur);
  const groups = Array.from(new Set(show.map(f => f.chapter || '未分章')));
  host.innerHTML = groups.map(g => {
    const items = show.filter(f => (f.chapter || '未分章') === g);
    return `<div class="sec-t"><h2>${esc(g)}</h2>
        <span class="hint">${items.length} 张 · 点开放大</span></div>
      <div class="figgrid">${items.map(f => figCard(f, all.indexOf(f))).join('')}</div>`;
  }).join('');
}

/* ============================================================ 复述（§3.1 教学闭环） */
/* 复述区是名词卡的**输出**部分：卡片负责讲，这里负责检验「你有没有真的讲得出来」。
   评分完全在服务端离线算（app/learn.py），前端只负责收集四问与显示结论。 */

function reciteBadge(tid) {
  const m = STATE.reciteMastery[tid];
  if (!m) return '';
  return m.mastered
    ? `<span class="badge ok">已掌握</span>`
    : `<span class="badge warn">未掌握 · 第 ${m.attempt} 次</span>`;
}

function reciteSection(t) {
  const r = STATE.recite[t.id] || {};
  const m = STATE.reciteMastery[t.id];
  const closed = STATE.reciteMode && !r.result;
  return `<div class="recite ${closed ? 'is-closed' : ''}" data-recite="${esc(t.id)}">
    <div class="recite-h">
      <b>复述一遍</b>
      <span class="tiny muted">四问都答完才评 —— 只有四项都过且有可复现证据，才会记「已掌握」</span>
      <span class="spacer"></span>
      ${m ? `<span class="tiny mono muted">已提交 ${m.attempt} 次${m.mastered ? ' · 已掌握' : ''}</span>` : ''}
    </div>
    ${(m && !r.result) ? `<div class="callout mt2"><span class="ic"></span><div>
      <b>上一次（第 ${m.attempt} 次）记的是「${esc(m.verdict || '')}」</b>
      <div class="mt2">当时指出的最关键缺口是：${esc(m.gap || '—')}</div>
      <div class="tiny muted mt2">四问的输入框是空的 —— 重讲就是重新写一遍，
      把上次那个缺口补上；历史明细在「讲课台 · 复述掌握情况」里查。</div>
    </div></div>` : ''}
    ${RECITE_QS.map(([qid, title, hint]) => `
      <div class="recite-q">
        <div class="qh"><b>${esc(title)}</b><i>${esc(hint)}</i></div>
        <textarea class="textarea" data-rq="${qid}" data-rt="${esc(t.id)}"
          placeholder="用自己的话写 —— 照抄卡片不算">${esc((r.answers || {})[qid] || '')}</textarea>
      </div>`).join('')}
    <div class="row mt2">
      <button class="btn sm primary" data-recite-go="${esc(t.id)}">提交复述 · 离线评分</button>
      <button class="btn sm ghost" data-recite-clear="${esc(t.id)}">清空</button>
      <span class="spacer"></span>
      <span class="recite-ans tiny muted">评分全在本机算，不发任何外部请求</span>
    </div>
    ${r.result ? reciteResult(t.id, r.result) : ''}
  </div>`;
}

function reciteResult(tid, res) {
  const names = ['准确性', '结构', '术语', '迁移'];
  const keys = ['accuracy', 'structure', 'terms', 'transfer'];
  // 走 POST 时 checks 是完整的四项（含「需多少」）；走历史记录
  // （/api/learn/records → _recite_row）时如果没有 checks，就退回用 scores
  // 画「名称 + 分数 + 是否达标」，**不留空框**。
  const checks = (res.checks && res.checks.length)
    ? res.checks
    : keys.map((k, i) => ({
        name: names[i], got: fmtScore((res.scores || {})[k]),
        need: '', passed: (res.scores || {})[k] >= 1
      }));
  const sc = checks.map(c => `
    <div class="sc ${c.passed ? 'pass' : 'fail'}">
      <span class="n">${esc(c.name)}</span>
      <span class="v">${esc(c.got != null ? String(c.got) : '')}</span>
      <span class="n">${c.need ? `需 ${esc(c.need)}` : ''}</span>
    </div>`).join('');
  const scs = res.shortcuts && res.shortcuts.length
    ? `<div class="callout danger mt2"><span class="ic"></span><div>
        <b>这次不算掌握：</b>${res.shortcuts.map(s => esc(s.detail)).join('；')}
      </div></div>` : '';
  return `<div class="recite-out">
    <div class="recite-scores">${sc}</div>
    <div class="gap-box">
      <b>最关键的一处缺口：${esc(res.criticalGap || res.gap || '')}</b>
      <div class="mt2">${esc(res.feedback || (res.detail && res.detail.feedback) || '')}</div>
    </div>
    ${scs}
    <div class="callout mt3"><span class="ic"></span><div>
      <b>下一次复习问题：</b>${esc(res.nextQuestion || '')}
    </div></div>
    <div class="row mt3">
      <span class="badge ${res.mastered ? 'ok' : 'warn'}">${esc(res.verdict || '')}</span>
      <span class="spacer"></span>
      <span class="link small" data-recite-canonical="${esc(tid)}">对照标准表述 ▾</span>
    </div>
    <div class="hide mt2" id="canon-${esc(tid)}">
      <pre class="code" style="white-space:pre-wrap">${esc(res.canonical || '')}</pre>
      <div class="tiny muted">上面是卡片的标准表述 —— 用来核对，不用背。</div>
    </div>
  </div>`;
}

function renderReciteStat() {
  const st = STATE.reciteStats;
  PARTS.forEach(p => {
    const el = $(`#recite-stat-${p}`);
    if (!el) return;
    if (!st) { el.textContent = '复述记录不可读'; return; }
    const mine = (STATE.reciteMastery || {});
    const inPart = STATE.terms.filter(t => (t.part || 'A') === p);
    const done = inPart.filter(t => mine[t.id] && mine[t.id].mastered).length;
    el.textContent = `本部分已掌握 ${done}/${inPart.length} 张 · 全部记录 ${st.total} 条`;
  });
}

async function loadRecite() {
  try {
    const d = await API.learn.records({});
    STATE.reciteStats = d.stats || null;
    STATE.reciteMastery = {};
    (d.mastery || []).forEach(m => { STATE.reciteMastery[m.term_id] = m; });
  } catch (e) {
    STATE.reciteStats = null;
  }
  PARTS.forEach(p => renderTerms(p));
  renderReciteRecords();
}

async function submitRecite(tid) {
  const box = document.querySelector(`.recite[data-recite="${tid}"]`);
  if (!box) return;
  const answers = {};
  RECITE_QS.forEach(([qid]) => {
    const ta = box.querySelector(`textarea[data-rq="${qid}"]`);
    answers[qid] = ta ? ta.value.trim() : '';
  });
  if (!Object.values(answers).some(v => v)) { toast('四问至少要答一问'); return; }
  const btn = box.querySelector(`[data-recite-go]`);
  if (btn) { btn.disabled = true; btn.textContent = '评分中…'; }
  try {
    const res = await API.learn.recite({ term_id: tid, answers });
    STATE.recite[tid] = { answers, result: res };
    toast(res.mastered ? '四项全过 —— 记为已掌握' : '未通过：' + (res.criticalGap || ''), res.mastered ? 'ok' : 'err');
    await loadRecite();
  } catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = '提交复述 · 离线评分'; }
    toast('提交失败：' + (e.message || ''));
  }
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

/* ============================================================ 实验 */
/* 一张实验卡。抽出成具名函数是因为「我的实验」页要复用它 ——
   那一页是跨部分的聚合视图，卡片本身不该和「A 部分」的筛选逻辑绑在一起。 */
function labCard(l) {
  const steps = l.steps || [], data = l.data || [], results = l.results || [];
  const pass = results.filter(r => r.verdict === 'pass').length;
  return `<div class="card" style="margin-bottom:16px">
    <div class="card-h">
      <span class="badge ${STATUS_BADGE[l.status]}">${STATUS_LABEL[l.status]}</span>
      ${l.origin === 'teacher' ? `<span class="badge warn">老师发布</span>` : ''}
      ${STATE.mineView ? `<span class="badge">${esc(l.part || 'A')}</span>` : ''}
      <h2>${esc(l.name)}</h2>
      <span class="mono tiny muted">${esc(l.id)}</span>
      ${l.owner ? `<span class="badge">${esc(l.owner)}</span>` : ''}
      <span class="spacer"></span>
      <span class="tiny muted">${steps.length} 步 · ${data.length} 数据 · ${results.length} 结果</span>
      <button class="btn sm" data-edit="${esc(l.id)}">编辑</button>
    </div>
    <div class="card-b">
      ${l.goal ? `<p class="dim small"><b class="mono tiny muted">目的</b>　${esc(l.goal)}</p>` : ''}
      ${l.method ? `<p class="dim small mt2"><b class="mono tiny muted">方法</b>　${esc(l.method)}</p>` : ''}
      ${(l.tags || []).length
        ? `<div class="row tight mt3">${l.tags.map(t => `<span class="badge">${esc(t)}</span>`).join('')}</div>` : ''}

      ${steps.length ? `<div class="sec-t"><h2 style="font-size:var(--fs-13)">流程</h2></div>
        <div class="rep">${steps.map((s, i) => `<div class="rep-row" style="grid-template-columns:26px 200px 1fr">
          <span class="n">${s.no || i + 1}</span>
          <b class="small">${esc(s.title || '')}</b>
          <span class="dim small">${esc(s.detail || '')}</span></div>`).join('')}</div>` : ''}

      ${data.length ? `<div class="sec-t"><h2 style="font-size:var(--fs-13)">实验数据</h2></div>
        <div class="tbl-wrap"><table class="tbl"><thead><tr>
          <th>名称</th><th class="num">值</th><th>单位</th><th>备注</th></tr></thead><tbody>
          ${data.map(d => `<tr><td>${esc(d.name || '')}</td>
            <td class="num">${esc(d.value || '')}</td><td class="small">${esc(d.unit || '')}</td>
            <td class="dim small">${esc(d.note || '')}</td></tr>`).join('')}
        </tbody></table></div>` : ''}

      ${results.length ? `<div class="sec-t"><h2 style="font-size:var(--fs-13)">结果</h2>
          <span class="hint">${pass}/${results.length} 判定通过</span></div>
        <div class="tbl-wrap"><table class="tbl"><thead><tr>
          <th>指标</th><th class="num">值</th><th>判定</th><th>备注</th></tr></thead><tbody>
          ${results.map(r => {
            const cls = r.verdict === 'pass' ? 'ok' : r.verdict === 'fail' ? 'danger' : 'muted';
            const t = r.verdict === 'pass' ? '通过' : r.verdict === 'fail' ? '未通过' : '未判定';
            return `<tr><td>${esc(r.key || '')}</td>
              <td class="num">${esc(r.value || '')}</td>
              <td><span class="badge ${cls}">${t}</span></td>
              <td class="dim small">${esc(r.note || '')}</td></tr>`;
          }).join('')}
        </tbody></table></div>` : ''}

      ${(!steps.length && !data.length && !results.length)
        ? `<div class="dim small">还没填流程 / 数据 / 结果。点右上角「编辑」补上。</div>` : ''}
    </div>
  </div>`;
}

/* 「我的实验」总览 —— 跨 A/B/C 的聚合视图（用户 m00663：最好可以有个人板块
   我们自己上传实验，名称，流程，数据，结果）。单部分的实验页仍各自保留。 */
function renderMine() {
  const host = $('#mine-host');
  if (!host) return;
  const q = (STATE.mineQuery || '').trim().toLowerCase();
  const only = STATE.mineOnly || 'all';         // all | mine | teacher
  const all = STATE.labs || [];
  const mine = all.filter(l => (l.origin || 'self') !== 'teacher');

  STATE.mineView = true;                        // 让 labCard 显示部分徽章
  const matched = all.filter(l => {
    if (only === 'mine' && (l.origin || 'self') === 'teacher') return false;
    if (only === 'teacher' && l.origin !== 'teacher') return false;
    if (!q) return true;
    const hay = [l.name, l.goal, l.method, (l.tags || []).join(' '), l.part].join(' ').toLowerCase();
    return hay.indexOf(q) >= 0;
  });

  const byPart = { A: 0, B: 0, C: 0 };
  all.forEach(l => { byPart[l.part || 'A'] = (byPart[l.part || 'A'] || 0) + 1; });
  const passN = all.reduce((n, l) => n + (l.results || []).filter(r => r.verdict === 'pass').length, 0);

  host.innerHTML = `
    <div class="callout mt2"><span class="ic"></span><div>
      这里汇总三个部分的实验，含<b>你自己新建的</b>。新建 / 编辑走各自部分页的
      「+ 新建实验」，或者在下面的卡片上直接点「编辑」。
      实验只存在本机 <span class="mono">dic.db</span> 里（数据库不进 Git），
      要带走或入库用下面的「导出」。
    </div></div>

    <div class="row mt3">
      <div class="field" style="flex:1;min-width:220px">
        <input class="input" data-mine-q="1" placeholder="搜索名称 / 目的 / 标签…" value="${esc(STATE.mineQuery || '')}">
      </div>
      <div class="row tight">
        <span class="chip ${only === 'all' ? 'on' : ''}" data-mine-only="all">全部 ${all.length}</span>
        <span class="chip ${only === 'mine' ? 'on' : ''}" data-mine-only="mine">我建的 ${mine.length}</span>
        <span class="chip ${only === 'teacher' ? 'on' : ''}" data-mine-only="teacher">老师发布 ${all.length - mine.length}</span>
      </div>
      <span class="spacer"></span>
      <button class="btn" data-mine-export="1">导出 labs.json</button>
      <button class="btn primary" data-new="1">+ 新建实验</button>
    </div>

    <div class="row tight mt3">
      ${['A', 'B', 'C'].map(p => `<span class="badge">${p} · ${PART_SHORT[p]} ${byPart[p] || 0}</span>`).join('')}
      <span class="badge ok">判定通过 ${passN} 条</span>
    </div>

    <div class="mt4">${matched.length
      ? matched.map(labCard).join('')
      : `<div class="empty"><div class="big">还没有实验</div>
         <div class="sm">点右上角「+ 新建实验」开始。每个实验填四样东西：
         项目名称 / 流程（分步）/ 实验数据（量·值·单位）/ 结果（指标·判定）。</div></div>`}</div>`;
  STATE.mineView = false;
}

function renderLabs(part) {
  const host = $(`#v-${part.toLowerCase()}-labs .lab-host`);
  if (!host) return;
  const all = STATE.labs.filter(l => (l.part || 'A') === part);
  const q = (STATE.labQuery[part] || '').trim().toLowerCase();
  const f = STATE.labFilter[part] || 'all';

  const counts = {};
  all.forEach(l => { counts[l.status] = (counts[l.status] || 0) + 1; });
  const chips = [['all', `全部 ${all.length}`]]
    .concat(Object.keys(STATUS_LABEL).filter(k => counts[k])
      .map(k => [k, `${STATUS_LABEL[k]} ${counts[k]}`]));

  const list = all.filter(l => {
    if (f !== 'all' && l.status !== f) return false;
    if (!q) return true;
    const hay = [l.name, l.goal, l.method, (l.tags || []).join(' ')].join(' ').toLowerCase();
    return hay.indexOf(q) >= 0;
  });

  let body;
  if (!all.length) {
    body = `<div class="empty">
      <div class="big">${part} 部分的实验板块是空的</div>
      <div class="sm">${part === 'A'
        ? '内容由你自己添加，工作台只提供结构和归档。点右上角「+ 新建实验」开始。'
        : '内容后续开发 —— 现在也可以先建占位条目，点右上角「+ 新建实验」。'}</div>
      <div class="box">每个实验要填四样东西：<br>
        ① 项目名称　② 流程（分步）<br>
        ③ 实验数据（量 / 值 / 单位）　④ 结果（指标 / 判定）<br><br>
        填完可导出 labs.json 进 Git，换台电脑 import 就能接着用。</div>
    </div>`;
  } else if (!list.length) {
    body = `<div class="empty"><div class="big">没有匹配的实验</div>
      <div class="sm">换个筛选条件或清空搜索</div></div>`;
  } else {
    body = list.map(labCard).join('');
  }

  host.innerHTML = `
    ${part !== 'A' ? `<div class="callout mt2"><span class="ic"></span><div>
        ${esc(PART_LABEL[part])}的实验内容<b>后续开发</b> —— 结构现在就有，可以先建占位条目。
      </div></div>` : ''}
    <div class="row mt2">
      <div class="field" style="flex:1;min-width:220px">
        <input class="input" data-lab-q="1" placeholder="搜索实验名称 / 标签…" value="${esc(STATE.labQuery[part] || '')}">
      </div>
      <div class="row tight">${chips.map(([k, t]) =>
        `<span class="chip ${f === k ? 'on' : ''}" data-lf="${k}">${esc(t)}</span>`).join('')}</div>
      <span class="spacer"></span>
      <button class="btn primary" data-new="1">+ 新建实验</button>
    </div>
    <div class="mt4">${body}</div>`;
}

/* ---------------------------------------------- 实验编辑弹层 */
let editingId = null;
let editingPart = 'A';

function repRow(kind, item, i) {
  item = item || {};
  if (kind === 'step') {
    return `<div class="rep-row" data-kind="step" style="grid-template-columns:26px 1fr 2fr 32px">
      <span class="n">${i + 1}</span>
      <input class="input" data-k="title" placeholder="这一步做什么" value="${esc(item.title || '')}">
      <input class="input" data-k="detail" placeholder="怎么做 / 关键调用" value="${esc(item.detail || '')}">
      <button class="btn sm ghost del" data-del="1" title="删除">✕</button></div>`;
  }
  if (kind === 'data') {
    return `<div class="rep-row" data-kind="data" style="grid-template-columns:1.2fr 1fr 90px 1.6fr 32px">
      <input class="input" data-k="name" placeholder="量名 fx" value="${esc(item.name || '')}">
      <input class="input mono" data-k="value" placeholder="1250.31" value="${esc(item.value || '')}">
      <input class="input" data-k="unit" placeholder="px" value="${esc(item.unit || '')}">
      <input class="input" data-k="note" placeholder="备注" value="${esc(item.note || '')}">
      <button class="btn sm ghost del" data-del="1" title="删除">✕</button></div>`;
  }
  return `<div class="rep-row" data-kind="result" style="grid-template-columns:1.3fr 1fr 130px 1.6fr 32px">
    <input class="input" data-k="key" placeholder="指标 rms_px" value="${esc(item.key || '')}">
    <input class="input mono" data-k="value" placeholder="0.24" value="${esc(item.value || '')}">
    <select class="select" data-k="verdict">
      <option value="">未判定</option>
      <option value="pass"${item.verdict === 'pass' ? ' selected' : ''}>通过</option>
      <option value="fail"${item.verdict === 'fail' ? ' selected' : ''}>未通过</option>
    </select>
    <input class="input" data-k="note" placeholder="备注" value="${esc(item.note || '')}">
    <button class="btn sm ghost del" data-del="1" title="删除">✕</button></div>`;
}

function fillRep(kind, items) {
  const box = $(kind === 'step' ? '#rep-steps' : kind === 'data' ? '#rep-data' : '#rep-results');
  box.innerHTML = (items && items.length ? items : [{}]).map((it, i) => repRow(kind, it, i)).join('');
}

function openLab(lab, part) {
  const pre = lab && lab.prefill ? lab.prefill : null;   // 「就这一步开实验」带上流程步骤
  if (pre) lab = null;
  editingId = lab ? lab.id : null;
  editingPart = lab ? (lab.part || 'A') : (part || (pre && pre.part) || 'A');
  $('#lab-modal-t').textContent = lab ? '编辑实验'
    : (pre ? `按流程步骤开实验（${PART_SHORT[editingPart]}）` : `新建实验（${PART_SHORT[editingPart]}）`);
  $('#f-part').value = editingPart;
  $('#f-status').value = lab ? lab.status : 'planned';
  $('#f-owner').value = lab ? (lab.owner || '') : '';
  $('#f-tags').value = lab ? (lab.tags || []).join(', ') : '';
  $('#f-name').value = lab ? lab.name : (pre ? `${pre.id.toUpperCase()} ${pre.name}` : '');
  $('#f-goal').value = lab ? (lab.goal || '') : (pre ? (pre.accept || '') : '');
  $('#f-method').value = lab ? (lab.method || '') : (pre ? (pre.call || '') : '');
  fillRep('step', lab ? lab.steps : []);
  fillRep('data', lab ? lab.data : []);
  fillRep('result', lab ? lab.results : []);
  $('#lab-del').classList.toggle('hide', !lab);
  $('#lab-modal-hint').textContent = lab ? `正在编辑 ${lab.id}`
    : (pre ? `名字与验收线已按 ${pre.id.toUpperCase()} 填好 —— 还要补实验数据与结果`
           : '保存后可在列表里继续编辑');
  $('#lab-mask').classList.add('on');
  setTimeout(() => $('#f-name').focus(), 60);
}

function closeLab() { $('#lab-mask').classList.remove('on'); editingId = null; }

function collectRep(kind) {
  const box = $(kind === 'step' ? '#rep-steps' : kind === 'data' ? '#rep-data' : '#rep-results');
  return $$('.rep-row', box).map((row, i) => {
    const o = {};
    $$('[data-k]', row).forEach(inp => { o[inp.dataset.k] = inp.value.trim(); });
    if (kind === 'step') o.no = i + 1;
    return o;
  }).filter(o => Object.values(o).some(v => v !== '' && v !== undefined));
}

function labPayload() {
  const name = $('#f-name').value.trim();
  if (!name) { toast('项目名称必填', 'err'); $('#f-name').focus(); return null; }
  return {
    part: $('#f-part').value,
    name,
    status: $('#f-status').value,
    owner: $('#f-owner').value,
    tags: $('#f-tags').value.split(/[,，]/).map(s => s.trim()).filter(Boolean),
    goal: $('#f-goal').value.trim(),
    method: $('#f-method').value.trim(),
    steps: collectRep('step'),
    data: collectRep('data'),
    results: collectRep('result'),
  };
}

async function refreshLabs() {
  STATE.labs = await API.labs.list();
  $('#db-stat').textContent = `${STATE.labs.length} 实验 · ${STATE.uploads.length} 上传`;
  PARTS.forEach(renderLabs);
  renderMine();
  renderOverview();
}

async function saveLab() {
  const p = labPayload();
  if (!p) return;
  try {
    if (editingId) { await API.labs.update(editingId, p); toast('已保存'); }
    else { await API.labs.create(p); toast('已新建实验'); }
    closeLab();
    await refreshLabs();
  } catch (e) { toast('保存失败：' + e.message, 'err'); }
}

/* ============================================================ ② 上传 */
function renderUploadForm() {
  const sel = $('#u-type');
  if (sel.options.length === 0) {
    sel.innerHTML = STATE.upload_types.map(t =>
      `<option value="${esc(t.id)}">${esc(t.name)}（${esc(t.desc)}）</option>`).join('');
    $('#u-date').value = new Date().toISOString().slice(0, 10);
  }
  /* 关联实验下拉：跟随实验列表刷新，保留已选值 */
  const labSel = $('#u-lab');
  if (labSel) {
    const prev = labSel.value;
    labSel.innerHTML = '<option value="">暂不关联</option>' +
      STATE.labs.map(l => `<option value="${esc(l.id)}">${esc(l.name)}</option>`).join('');
    if (prev && STATE.labs.some(l => l.id === prev)) labSel.value = prev;
  }
  updatePreview();
}

/* 参数引用的候选来源：没有候选时把「该填什么」讲清楚，而不是留一个黑洞 */
async function loadParamRefs() {
  try {
    const r = await API.get('/api/params-refs');
    const refs = r.refs || [];
    $('#params-list').innerHTML = refs.map(v => `<option value="${esc(v)}"></option>`).join('');
    $('#u-params-hint').innerHTML = refs.length
      ? `指向这次结果所用的那一版标定参数文件 —— 已有 <b>${refs.length}</b> 个候选，点输入框可选，也可手填`
      : esc(r.hint || '');
  } catch (e) { /* 拿不到候选不影响手填 */ }
}

function formPayload() {
  return {
    lab_type: $('#u-type').value, member: $('#u-member').value,
    date: $('#u-date').value.trim(), version: $('#u-version').value.trim(),
    params_ref: $('#u-params').value.trim(),
    lab_id: ($('#u-lab') && $('#u-lab').value) || '',
  };
}

let previewTimer = null;
let uTouched = false; // 没动过表单前不显示校验红错，别一打开就吓人
function updatePreview() {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(async () => {
    const p = formPayload();
    try {
      const r = await API.uploads.preview(p);
      $('#u-preview').textContent = r.ok ? r.archive_path : '（参数不全，无法拼接）';
      $('#u-errors').innerHTML = (uTouched && !r.ok)
        ? r.errors.map(e => `<div class="inline-err">· ${esc(e)}</div>`).join('')
        : (r.ok ? '' : '<div class="tiny muted">填写中 —— 日期、版本、参数引用齐了路径就能拼出来</div>');
      const bad = !p.params_ref.trim();
      $('#u-submit').disabled = bad || !r.ok;
      $('#u-submit').title = bad ? '参数引用必填' : (r.ok ? '' : '请先修正上面的问题');
      $('#u-params').classList.toggle('err', bad && uTouched);
    } catch (e) { /* 忽略预演失败 */ }
  }, 180);
}

function renderUploads() {
  const rows = STATE.uploads;
  $('#up-list').innerHTML = rows.length
    ? `<thead><tr><th>类型</th><th>成员</th><th>版本</th><th>日期</th>
        <th>归档路径</th><th>结果指标</th><th>参数引用</th><th class="num">文件</th></tr></thead><tbody>` +
      rows.map(r => `<tr>
        <td><span class="badge">${esc(r.lab_type)}</span></td>
        <td>${esc(r.member)}</td>
        <td class="mono small">${esc(r.version)}</td>
        <td class="mono small">${esc(r.date)}</td>
        <td class="mono small">${esc(r.archive_path)}</td>
        <td class="mono small">${esc(r.metrics)}</td>
        <td class="mono small muted">${esc(r.params_ref)}</td>
        <td class="num">${(r.files || []).length}</td></tr>`).join('') + '</tbody>'
    : `<tbody><tr><td colspan="8" class="dim small" style="padding:20px 12px">
         还没有上传记录。填完上面的表单点「提交」，归档路径会自动拼好并落库。</td></tr></tbody>`;
}

/* ============================================================ ③ 同步 */
function renderSync() {
  const cf = STATE.conflicts;
  $('#cf-list').innerHTML = cf.length
    ? `<thead><tr><th>类型</th><th>路径</th><th>字段</th><th>我方</th><th>对方</th><th>处理</th><th></th></tr></thead><tbody>` +
      cf.map(c => {
        const cls = c.resolution === 'open' ? 'warn' : 'ok';
        const btn = c.resolution === 'open'
          ? `<button class="btn sm" data-cf="${c.id}" data-res="kept_both">两份都留</button>`
          : '';
        return `<tr>
          <td><span class="badge ${c.kind === 'param' ? '' : c.kind === 'image' ? 'warn' : 'danger'}">${esc(c.kind)}</span></td>
          <td class="mono small">${esc(c.path)}</td>
          <td class="small muted">${esc(c.field || '—')}</td>
          <td class="mono small">${esc(c.ours || '—')}</td>
          <td class="mono small">${esc(c.theirs || '—')}</td>
          <td><span class="badge ${cls}">${esc(c.resolution)}</span></td>
          <td>${btn}</td></tr>`;
      }).join('') + '</tbody>'
    : `<tbody><tr><td colspan="7" class="dim small" style="padding:20px 12px">
         暂无冲突。导入同名实验时会自动登记一条冲突（策略：两份都留，绝不静默覆盖）。</td></tr></tbody>`;

  const sy = STATE.syncs;
  $('#sy-list').innerHTML = sy.length
    ? `<thead><tr><th>通道</th><th>动作</th><th>端点</th><th class="num">文件</th><th>结果</th><th>时间</th></tr></thead><tbody>` +
      sy.map(r => `<tr>
        <td><span class="badge ${r.channel === 'smb' ? '' : 'ok'}">${esc(r.channel)}</span></td>
        <td>${esc(r.action)}</td><td class="mono small">${esc(r.endpoint)}</td>
        <td class="num">${r.file_count}</td>
        <td>${esc(r.result)}</td><td class="mono small muted">${esc(r.created_at)}</td></tr>`).join('') + '</tbody>'
    : `<tbody><tr><td colspan="6" class="dim small" style="padding:20px 12px">还没有同步记录。</td></tr></tbody>`;
}

/* ==================================================== 总览 · 老师布置 */
function renderOverviewTeacher() {
  const box = $('#ov-teacher');
  if (!box) return;
  const tasks = STATE.tasks.filter(t => t.status !== 'closed');
  const tlabs = STATE.labs.filter(l => l.origin === 'teacher');
  if (!tasks.length && !tlabs.length) {
    box.innerHTML = `<div class="card-b dim small">
      老师还没有布置任务或实验。老师在左侧「讲课台」发布后，这里会出现。</div>`;
    return;
  }
  let html = '';
  tasks.forEach(t => {
    const cls = TASK_BADGE[t.status] || 'muted';
    html += `<div class="step">
      <div class="no">✓</div>
      <div><h3>${esc(t.title)}<span class="badge ${cls}">${TASK_LABEL[t.status] || t.status}</span>
        <span class="spacer"></span>
        <span class="row tight" style="gap:4px">
          ${t.status === 'open' ? `<span class="chip" data-tk="${esc(t.id)}" data-ts="doing">开始做</span>` : ''}
          ${t.status !== 'done'
            ? `<span class="chip" data-tk="${esc(t.id)}" data-ts="done">标为完成</span>`
            : `<span class="chip" data-tk="${esc(t.id)}" data-ts="doing">重新打开</span>`}
        </span></h3>
        ${t.brief ? `<div class="dim small">${rich(t.brief)}</div>` : ''}
        <div class="tiny muted mt2 mono">${esc(t.id)} · 归属 ${esc(t.part)}${t.due ? ' · 截止 ' + esc(t.due) : ''}</div>
      </div></div>`;
  });
  tlabs.forEach(l => {
    html += `<div class="step">
      <div class="no">${esc(l.part)}</div>
      <div><h3>${esc(l.name)}
        <span class="badge warn">老师发布</span>
        <span class="badge ${STATUS_BADGE[l.status]}">${STATUS_LABEL[l.status]}</span>
        <span class="spacer"></span>
        <span class="chip" data-golab="${esc(l.part)}">去实验页填写</span></h3>
        ${l.goal ? `<div class="dim small">${esc(l.goal)}</div>` : ''}
        <div class="tiny muted mt2 mono">${esc(l.id)}${l.method ? ' · 方法：' + esc(l.method) : ''}</div>
      </div></div>`;
  });
  box.innerHTML = html;
}

/* ==================================================== 讲课台（老师） */
let editingHandout = null;   // 正在编辑的讲义 id（null = 新建）
let editingDraft = null;     // 正在展开编辑的草稿 id
let draftFilter = 'draft';
let dFiles = [];             // 新建讲义待挂的附件

function renderTeacher() {
  renderHandouts();
  renderDrafts();
  renderTasks();
  renderTeacherLabs();
  renderReciteRecords();
  renderFeedback();
  fillTeacherSelects();
  const draftN = STATE.drafts.filter(d => d.status === 'draft').length;
  const dot = $('#d-teacher');
  if (dot) dot.className = 'dot ' + (draftN ? 'warn' : '');
}

/* ---- ⑥ 复述掌握情况（§3.1）：老师要看「谁讲明白了」，不是「谁点过提交」 ---- */
function renderReciteRecords() {
  const t = $('#rc-list');
  if (!t) return;
  const rows = Object.values(STATE.reciteMastery || {}).sort((a, b) => (a.term_id > b.term_id ? 1 : -1));
  if (!rows.length) {
    t.innerHTML = `<tbody><tr><td class="dim small" style="padding:20px 12px">
      还没有复述记录。学生在名词解释页每张卡下面点「提交复述」后，这里会显示
      <b>每张卡最新一次</b>的结果 —— 四项全过才记「已掌握」，没过的写着缺什么。</td></tr></tbody>`;
    return;
  }
  t.innerHTML = `<thead><tr><th>名词卡</th><th>部分</th><th>人</th><th>结论</th>
      <th class="num">第几次</th><th>最关键缺口</th><th>时间</th></tr></thead><tbody>` +
    rows.map(r => `<tr>
      <td><b>${esc(r.term)}</b><div class="tiny muted mono">${esc(r.term_id)}</div></td>
      <td><span class="badge">${esc(r.part)}</span></td>
      <td>${esc(r.member || '未署名')}</td>
      <td><span class="badge ${r.mastered ? 'ok' : 'warn'}">${esc(r.verdict)}</span></td>
      <td class="num">${r.attempt}</td>
      <td class="dim small">${esc(r.gap || '—')}</td>
      <td class="mono small muted">${esc(r.created_at)}</td></tr>`).join('') + '</tbody>';
}

/* 任务可以挂到某个实验上（可选）—— 下拉跟着实验列表走，保留已选值 */
function fillTeacherSelects() {
  const sel = $('#t-lab');
  if (!sel) return;
  const prev = sel.value;
  sel.innerHTML = '<option value="">不关联</option>' +
    STATE.labs.map(l => `<option value="${esc(l.id)}">${esc(l.name)}</option>`).join('');
  if (prev && STATE.labs.some(l => l.id === prev)) sel.value = prev;
}

/* ---- ① 讲义 ---- */
function renderHandouts() {
  const rows = STATE.handouts;
  $('#h-list').innerHTML = rows.length
    ? `<thead><tr><th>标题</th><th>部分</th><th class="num">字数</th>
        <th class="num">已生成</th><th>更新时间</th><th></th></tr></thead><tbody>` +
      rows.map(h => `<tr>
        <td><b>${esc(h.title)}</b>${(h.files || []).length
          ? `<div class="tiny muted mt2">附件 ${(h.files || []).length} 个</div>` : ''}</td>
        <td><span class="badge">${esc(h.part)}</span></td>
        <td class="num">${(h.body || '').length}</td>
        <td class="num">${h.gen_count || 0}</td>
        <td class="mono small muted">${esc(h.updated_at)}</td>
        <td class="nowrap">
          <button class="btn sm primary" data-hgen="${esc(h.id)}">解析生成</button>
          <button class="btn sm" data-hedit="${esc(h.id)}">编辑</button>
          <button class="btn sm danger" data-hdel="${esc(h.id)}">删除</button>
        </td></tr>`).join('') + '</tbody>'
    : `<tbody><tr><td colspan="6" class="dim small" style="padding:20px 12px">
        还没有讲义。把讲义正文粘到上面的框里，点「保存讲义」—— 保存后会自动跑一遍解析，
        名词卡草稿就出现在 ② 里。</td></tr></tbody>`;
}

/* ---- ② 名词卡草稿 ---- */
function renderDrafts() {
  const all = STATE.drafts;
  const counts = { all: all.length, draft: 0, published: 0, discarded: 0, low: 0 };
  all.forEach(d => {
    counts[d.status] = (counts[d.status] || 0) + 1;
    if (d.confidence === 'low' && d.status === 'draft') counts.low++;
  });
  $('#d-chips').innerHTML = [['draft', '待审'], ['low', '低置信'], ['published', '已发布'],
    ['discarded', '已丢弃'], ['all', '全部']]
    .map(([k, t]) => `<span class="chip ${draftFilter === k ? 'on' : ''}" data-df="${k}">${t} ${counts[k] || 0}</span>`)
    .join('');

  const high = all.filter(d => d.status === 'draft' && d.confidence === 'high').length;
  const batch = $('#d-batch');
  batch.textContent = high ? `发布全部高置信（${high} 张）` : '发布全部高置信';
  batch.disabled = !high;

  const list = all.filter(d => {
    if (draftFilter === 'all') return true;
    if (draftFilter === 'low') return d.confidence === 'low' && d.status === 'draft';
    return d.status === draftFilter;
  });
  const host = $('#d-list');
  if (!list.length) {
    host.innerHTML = all.length
      ? `<div class="empty"><div class="big">这个筛选下没有草稿</div>
          <div class="sm">换个筛选条件看看 —— 全部 ${all.length} 张</div></div>`
      : `<div class="empty"><div class="big">还没有名词卡草稿</div>
          <div class="sm">先在上面 ① 放一份讲义，点「保存讲义」或「解析生成」</div>
          <div class="box">引擎只搬运讲义里已经写着的话：<br>
            ① 「X：Y」「X 是指 Y」定义句 → 填进「定义」<br>
            ② 「## 术语名」小节标题 → 只当<b>候选</b>（章节目录大多是标题，不一定是术语）<br>
            ③ 行内代码 <span class="mono">&#96;cv2.xxx&#96;</span> → 填进「代码落点」<br>
            ④ <span class="mono">$$公式$$</span> → 填进「公式」<br><br>
            「通俗化解释」<b>引擎永远抽不出</b> —— 讲给没学过的人听这件事只能人来做，
            所以每张草稿都必然带一条待补充，这是让你复核的信号，不是缺陷。</div></div>`;
    return;
  }
  host.innerHTML = `<div style="display:flex;flex-direction:column;gap:16px">`
    + list.map(draftCard).join('') + `</div>`;
}

function draftCard(d) {
  const open = editingDraft === d.id;
  const published = d.status === 'published';
  const discarded = d.status === 'discarded';
  const ev = d.evidence || {};
  const dupLive = d.dup_with && STATE.terms.some(t => t.id === d.dup_with);

  const segs = DRAFT_SEGS.map(([k, num, label, hint]) => {
    const v = d[k] || '';
    let body;
    if (open) {
      body = `<textarea class="textarea${(k === 'formula' || k === 'code') ? ' mono' : ''}"
        data-dk="${k}" rows="${(k === 'formula' || k === 'code') ? 2 : 3}"
        placeholder="${esc(hint)}">${esc(v)}</textarea>`;
    } else if (!v) {
      body = `<span class="muted small">讲义里没写 → 待补充</span>`;
    } else if (k === 'formula') {
      body = `<div class="formula fx-wrap">${renderFormula(v)}</div>`;
    } else if (k === 'code') {
      body = `<span class="code">${rich(v)}</span>`;
    } else {
      body = rich(v);
    }
    return `<div class="feyn"><div class="lab"><span class="n">${num}</span>${label}</div>
      <div class="val">${body}</div></div>`;
  }).join('');

  let acts;
  if (open) {
    acts = `<button class="btn sm primary" data-dsave="${esc(d.id)}">保存</button>
            <button class="btn sm" data-dedit="${esc(d.id)}">取消</button>`;
  } else if (published || discarded) {
    acts = `<button class="btn sm danger" data-ddel="${esc(d.id)}">删除草稿</button>`;
  } else {
    acts = `<button class="btn sm" data-dedit="${esc(d.id)}">编辑</button>`
      + (dupLive
        ? `<button class="btn sm primary" data-dpub="${esc(d.id)}" data-mode="merge">并入 ${esc(d.dup_with)}</button>
           <button class="btn sm" data-dpub="${esc(d.id)}" data-mode="rename">另存为新卡</button>`
        : `<button class="btn sm primary" data-dpub="${esc(d.id)}" data-mode="rename">发布到名词解释页</button>`)
      + `<button class="btn sm ghost" data-dpub="${esc(d.id)}" data-mode="skip">丢弃</button>`;
  }

  const tail = [
    `来源：讲义 <span class="mono">${esc(d.handout_id || '—')}</span>`,
    ev.section ? `小节「${esc(ev.section)}」` : '',
    ev.def ? `原文「${esc(ev.def)}」` : '',
    ev.from_heading ? `<span class="badge warn">标题型候选</span>` : '',
    (d.needs || []).length ? `缺：${d.needs.map(x => SEG_NAME[x] || x).join('、')}` : '',
    d.origin === 'manual' ? '老师手写' : '',
  ].filter(Boolean).join(' · ');

  return `<div class="term">
    <div class="term-h">
      <span class="badge ${CONF_BADGE[d.confidence]}">${d.coverage}/5 · ${CONF_LABEL[d.confidence]}</span>
      <span class="t">${esc(d.term)}</span>
      ${d.en ? `<span class="en">${esc(d.en)}</span>` : ''}
      <span class="badge">${esc(d.part)}</span>
      <span class="badge">${esc(d.grp)}</span>
      ${dupLive ? `<span class="badge warn">与已有卡 ${esc(d.dup_with)} 重名</span>` : ''}
      ${published ? `<span class="badge ok">已发布 ${esc(d.published_id)}</span>` : ''}
      ${discarded ? `<span class="badge muted">已丢弃</span>` : ''}
      <span class="spacer"></span>
      <span class="row tight" style="gap:6px">${acts}</span>
    </div>
    <div class="term-b">${segs}</div>
    <div class="term-f tiny muted">${tail}</div>
  </div>`;
}

/* ---- ③ 任务 ---- */
function renderTasks() {
  const rows = STATE.tasks;
  $('#t-list').innerHTML = rows.length
    ? `<thead><tr><th>状态</th><th>任务</th><th>部分</th><th>截止</th>
        <th>关联实验</th><th></th></tr></thead><tbody>` +
      rows.map(t => `<tr>
        <td><span class="badge ${TASK_BADGE[t.status]}">${TASK_LABEL[t.status]}</span></td>
        <td><b>${esc(t.title)}</b>${t.brief
          ? `<div class="dim small mt2">${esc(t.brief)}</div>` : ''}</td>
        <td><span class="badge">${esc(t.part)}</span></td>
        <td class="mono small">${esc(t.due || '—')}</td>
        <td class="mono small muted">${esc(t.lab_id || '—')}</td>
        <td class="nowrap">
          ${t.status === 'open' ? `<button class="btn sm" data-tst="${esc(t.id)}" data-to="doing">开始</button>` : ''}
          ${t.status !== 'closed' ? `<button class="btn sm" data-tst="${esc(t.id)}" data-to="closed">关闭</button>` : ''}
          <button class="btn sm danger" data-tdel="${esc(t.id)}">删除</button>
        </td></tr>`).join('') + '</tbody>'
    : `<tbody><tr><td colspan="6" class="dim small" style="padding:20px 12px">
        还没有任务。填好上面的标题点「发布任务」—— 学生会在总览页看到。</td></tr></tbody>`;
}

/* ---- ④ 老师发布的实验 ---- */
function renderTeacherLabs() {
  const rows = STATE.labs.filter(l => l.origin === 'teacher');
  $('#l-list').innerHTML = rows.length
    ? `<thead><tr><th>实验</th><th>部分</th><th>状态</th><th>学生填写情况</th><th></th></tr></thead><tbody>` +
      rows.map(l => `<tr>
        <td><b>${esc(l.name)}</b>${l.goal
          ? `<div class="dim small mt2">${esc(l.goal)}</div>` : ''}</td>
        <td><span class="badge">${esc(l.part)}</span></td>
        <td><span class="badge ${STATUS_BADGE[l.status]}">${STATUS_LABEL[l.status]}</span></td>
        <td class="small muted">${(l.steps || []).length} 步 · ${(l.data || []).length} 数据 · ${(l.results || []).length} 结果</td>
        <td><span class="chip" data-golab="${esc(l.part)}">去实验页</span></td>
      </tr>`).join('') + '</tbody>'
    : `<tbody><tr><td colspan="5" class="dim small" style="padding:20px 12px">
        还没有发布实验。发布后会直接落到对应部分的「实验」页，学生只需填数据与结果。</td></tr></tbody>`;
}

/* ---- ⑤ 台账 ---- */
async function loadAudit() {
  try {
    STATE.audit = await API.teacher.audit();
    renderAudit();
  } catch (e) { /* 拿不到台账不影响其它操作 */ }
}

function renderAudit() {
  const rows = STATE.audit || [];
  $('#a-list').innerHTML = rows.length
    ? `<thead><tr><th>动作</th><th>目标</th><th>对象</th><th>改前备份</th><th>说明</th><th>时间</th></tr></thead><tbody>` +
      rows.map(a => `<tr>
        <td><span class="badge ${a.action === 'merge_term' ? 'warn' : ''}">${esc(a.action)}</span></td>
        <td class="mono small">${esc(a.target)}</td>
        <td class="mono small">${esc(a.ref || '—')}</td>
        <td class="mono small muted">${esc(a.backup || '—')}</td>
        <td class="small dim">${esc(a.detail || '')}</td>
        <td class="mono small muted nowrap">${esc(a.created_at)}</td>
      </tr>`).join('') + '</tbody>'
    : `<tbody><tr><td colspan="6" class="dim small" style="padding:20px 12px">
        还没有台账记录。每次发布名词卡 / 合并 / 布置任务都会在这里留一条。</td></tr></tbody>`;
}

/* ---- ⑧ 用户反馈（迭代15）—— 迭代环的真人输入口 ---- */
/* 这张表的意义不在"收集"，在于**把迭代环的输入从代写换成真人**。
   以前 out/迭代10、迭代11 的 events.json 是按六个画像编的，优先级公式再准也是自问自答。 */

const FB_STATUS = { new: ['待处理', 'warn'], triaged: ['已定性', ''], fixed: ['已修复', 'ok'], wontfix: ['不处理', 'muted'] };

async function renderFeedback() {
  const host = $('#fb-list');
  if (!host) return;
  let rows = [];
  try {
    rows = await API.feedback.list();
  } catch (e) {
    $('#fb-stat').textContent = '反馈读不到：' + e.message;
    return;
  }
  STATE.feedback = rows;
  const nNew = rows.filter(r => r.status === 'new').length;
  $('#fb-stat').textContent = rows.length
    ? `共 ${rows.length} 条，其中待处理 ${nNew} 条`
    : '还没有人提过意见 —— 把侧栏左下角那个 ✎ 告诉同学';
  host.innerHTML = rows.length
    ? `<thead><tr><th>状态</th><th>现象（同学原话）</th><th>在哪</th><th>身份 / 影响</th><th>时间</th><th></th></tr></thead><tbody>` +
      rows.map(r => {
        const st = FB_STATUS[r.status] || FB_STATUS.new;
        return `<tr>
        <td><span class="badge ${st[1]}">${esc(st[0])}</span></td>
        <td><b>${esc(r.observed)}</b>
            ${r.task ? `<div class="dim small mt2">想做的：${esc(r.task)}</div>` : ''}
            ${r.expectation ? `<div class="dim small">期望：${esc(r.expectation)}</div>` : ''}
            ${r.note ? `<div class="tiny muted mt2">处理说明：${esc(r.note)}</div>` : ''}</td>
        <td><span class="mono small">${esc(r.screen || '—')}</span></td>
        <td><span class="badge">${esc(r.persona)}</span>
            <span class="tiny muted">${esc(r.friction || '—')} · sev ${r.severity}</span></td>
        <td class="mono small muted nowrap">${esc(r.created_at)}</td>
        <td class="nowrap">
          ${r.status === 'new' ? `<button class="btn sm" data-fb="${r.id}" data-to="triaged">定性</button>` : ''}
          ${r.status !== 'fixed' ? `<button class="btn sm" data-fb="${r.id}" data-to="fixed">已修复</button>` : ''}
          ${r.status !== 'wontfix' ? `<button class="btn sm ghost" data-fb="${r.id}" data-to="wontfix">不处理</button>` : ''}
        </td></tr>`;
      }).join('') + '</tbody>'
    : `<tbody><tr><td colspan="6" class="dim small" style="padding:20px 12px">
        还没有反馈。同学/老师在侧栏左下角点 <b>✎</b> 就能提 —— 只存在本机，不用注册。</td></tr></tbody>`;
}

/* ---- 讲课台的动作 ---- */
function resetHandoutForm() {
  editingHandout = null;
  dFiles = [];
  $('#h-title').value = '';
  $('#h-body').value = '';
  $('#h-file').value = '';
  $('#h-analysis').textContent = '';
  $('#h-cancel').classList.add('hide');
  $('#h-save').textContent = '保存讲义';
}

async function saveHandout() {
  const title = $('#h-title').value.trim();
  const body = $('#h-body').value;
  if (!title) { toast('讲义标题必填', 'err'); $('#h-title').focus(); return; }
  if (!body.trim()) { toast('讲义正文不能为空', 'err'); $('#h-body').focus(); return; }
  const btn = $('#h-save');
  btn.disabled = true;
  try {
    let files = editingHandout
      ? ((STATE.handouts.find(h => h.id === editingHandout) || {}).files || []) : dFiles;
    const inp = $('#h-file');
    if (inp.files && inp.files.length) {
      files = files.concat(await API.teacher.uploadHandoutFiles(inp.files));
    }
    const r = await API.teacher.saveHandout({
      id: editingHandout || '', title, part: $('#h-part').value, body, files,
    });
    toast('讲义已保存');
    const g = await API.teacher.generate(r.id);
    if (g.created) toast(`自动生成 ${g.created} 张名词卡草稿，去 ② 里审阅`);
    else toast(g.hint || '这份讲义没有新的可抽取术语', g.hint ? 'err' : '');
    resetHandoutForm();
    draftFilter = 'draft';
    await load();
    if (g.created) location.hash = '#teacher';
  } catch (e) {
    toast('保存失败：' + e.message, 'err');
  } finally {
    btn.disabled = false;
  }
}

async function publishDraft(id, mode) {
  try {
    const r = await API.teacher.publish(id, { mode });
    if (r.merged && r.merged.length) {
      const f = r.merged[0].filled || [];
      if (f.length) toast(`已并入 ${r.merged[0].tid}，补了 ${f.map(x => SEG_NAME[x] || x).join('、')}`);
      else toast(r.hint || '那张卡没有可补的段落', 'err');
    } else if (r.published && r.published.length) {
      toast(`已发布「${r.published[0].term}」→ ${r.published[0].tid}（学生刷新即可见）`);
    } else if (r.skipped && r.skipped.length) {
      toast(`同名，已跳过「${r.skipped[0]}」`);
    }
    editingDraft = null;
    await load();
  } catch (e) {
    toast('发布失败：' + e.message, 'err');
  }
}

/* ============================================================ 事件 */
const TASK_LABEL = { open: '待开始', doing: '进行中', done: '已完成', closed: '已关闭' };
const TASK_BADGE = { open: 'muted', doing: 'warn', done: 'ok', closed: 'muted' };
const SEG_NAME = { def: '定义', plain: '通俗化解释', formula: '公式', code: '代码落点', quiz: '自测题' };
const CONF_BADGE = { high: 'ok', mid: 'warn', low: 'muted' };
const CONF_LABEL = { high: '抽得挺全', mid: '建议补一两段', low: '缺得多，先补再用' };
/* 卡片模型「定义 + 通俗化解释」：编号 / 字段 / 名称 / 编辑框提示。
   类比已废除（与通俗化解释语义重复）；公式与代码落点在学生侧是折叠的。 */
const DRAFT_SEGS = [
  ['def', '1', '定义', '讲义原句 —— 引擎能从「X：Y」自动抽到，抽错了就改这里'],
  ['plain', '2', '通俗化解释', '讲给没学过的人听：它是什么、为什么需要它（引擎留空，必须人写）'],
  ['formula', '3', '公式', 'LaTeX，如 \\frac{a}{b}'],
  ['code', '4', '代码落点', '具体函数名，不许写「见相关代码」'],
  ['quiz', '5', '自测题', '合上讲义能答出来的问句'],
];
function bind() {
  $$('.nav-i').forEach(el => el.onclick = () => { location.hash = '#' + el.dataset.v; });

  /* 复述模式（§3.1）：先盖住卡片答案，逼自己讲一遍再看 */
  $$('[data-recite-mode]').forEach(b => b.onclick = () => {
    STATE.reciteMode = !STATE.reciteMode;
    $$('[data-recite-mode]').forEach(x => {
      x.textContent = STATE.reciteMode ? '◑ 复述模式：答案已盖住（点开对答案）' : '◑ 复述模式（先盖住答案）';
    });
    PARTS.forEach(p => renderTerms(p));
  });

  $('#theme-btn').onclick = () => {
    const cur = document.documentElement.getAttribute('data-theme');
    const next = cur === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem('dic-theme', next); } catch (e) {}
    /* 画布不知道 CSS 变量变了，要显式重画一次（否则动画还停在上一个主题的配色上） */
    if (window.ANIM) ANIM.repaint();
  };

  /* 讲义与资料：部分筛选（迭代10） */
  const df = $('#docs-filter');
  if (df) df.addEventListener('click', e => {
    const c = e.target.closest('[data-df]');
    if (c) { STATE.docsFilter = c.dataset.df; renderDocs(); }
  });

  /* 讲义配图（迭代11）：任何带 data-fig 的地方都走同一套放大层；
     列表传**全量**，所以从名词卡点开也能一路 ← → 翻到别的章节 */
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-fig]');
    if (!b) return;
    const all = allFigures();
    const i = Number(b.dataset.i);
    LIGHT.open(all, isNaN(i) ? all.findIndex(f => f.id === b.dataset.fig) : i);
  });
  $('#lb-close').onclick = () => LIGHT.close();
  $('#lb-prev').onclick = () => LIGHT.step(-1);
  $('#lb-next').onclick = () => LIGHT.step(1);
  $('#lightbox').addEventListener('click', e => {
    if (e.target === $('#lightbox')) LIGHT.close();   /* 点背景关掉 */
  });
  document.addEventListener('keydown', e => {
    if (!LIGHT.isOpen()) return;
    if (e.key === 'Escape') LIGHT.close();
    else if (e.key === 'ArrowLeft') LIGHT.step(-1);
    else if (e.key === 'ArrowRight') LIGHT.step(1);
  });
  const ff = $('#fig-filter');
  if (ff) ff.addEventListener('click', e => {
    const c = e.target.closest('[data-ff]');
    if (c) { STATE.figFilter = c.dataset.ff; renderFigures(); }
  });

  /* 用户反馈（迭代15）：入口在侧栏左下角 ✎，**任何角色都能提**（同学/老师）。
     提交只打本机接口 —— 不联网、不要账号，符合"断网可用 + 不做登录"两条硬约束。 */
  const fbOpen = $('#fb-open');
  if (fbOpen) {
    fbOpen.onclick = () => {
      $('#fb-screen').value = '#' + ((location.hash || '#overview').slice(1));
      $('#fb-hint').textContent = '';
      $('#fb-mask').classList.add('on');
      $('#fb-task').focus();
    };
    $('#fb-save').onclick = async () => {
      const observed = $('#fb-observed').value.trim();
      if (observed.length < 4) {
        $('#fb-hint').textContent = '「实际发生了什么」请至少写 4 个字 —— 现象越具体越有用';
        $('#fb-observed').focus();
        return;
      }
      const btn = $('#fb-save');
      btn.disabled = true;
      try {
        await API.feedback.add({
          persona: $('#fb-persona').value,
          screen: $('#fb-screen').value.trim(),
          task: $('#fb-task').value.trim(),
          observed: observed,
          expectation: $('#fb-expect').value.trim(),
          friction: $('#fb-friction').value,
          severity: Number($('#fb-severity').value),
          contact: $('#fb-contact').value.trim(),
          ua: navigator.userAgent,
        });
        $('#fb-mask').classList.remove('on');
        ['#fb-task', '#fb-observed', '#fb-expect', '#fb-contact']
          .forEach(s => { $(s).value = ''; });
        toast('收到了。它只存在这台电脑上 —— 导出后才会进迭代池子');
        renderFeedback();
      } catch (e) {
        $('#fb-hint').textContent = e.message;
      } finally {
        btn.disabled = false;
      }
    };
    $('#fb-export').onclick = async () => {
      try {
        const res = await fetch(API.feedback.exportUrl());
        const txt = await res.text();
        const url = URL.createObjectURL(new Blob([txt], { type: 'application/x-ndjson' }));
        const a = document.createElement('a');
        a.href = url;
        a.download = 'feedback-events.ndjson';
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 2000);
        const n = txt.trim() ? txt.trim().split('\n').length : 0;
        toast(`已导出 ${n} 条 —— 放进 out/迭代NN-<主题>/events.json 就能进池子`);
      } catch (e) { toast('导出失败：' + e.message, 'err'); }
    };
    $('#fb-list').addEventListener('click', async e => {
      const b = e.target.closest('[data-fb]');
      if (!b) return;
      const to = b.dataset.to;
      let note = '';
      if (to === 'fixed' || to === 'wontfix') {
        note = (prompt(to === 'fixed'
          ? '写一句：改了什么（会留在这条反馈上，可回溯）'
          : '写一句：为什么不处理（不写的话，三个月后没人知道当时为什么跳过）') || '');
        if (!note.trim()) { toast('必须写一句处理说明', 'err'); return; }
      }
      try {
        await API.feedback.setStatus(b.dataset.fb, { status: to, note: note.trim() });
        renderFeedback();
      } catch (err) { toast('更新失败：' + err.message, 'err'); }
    });
  }

  /* 实验：三个部分共用一套委托逻辑 */
  $$('.lab-host').forEach(host => {
    const part = host.dataset.labPart;
    host.addEventListener('click', e => {
      const nf = e.target.closest('[data-new]');
      if (nf) { openLab(null, part); return; }
      const c = e.target.closest('[data-lf]');
      if (c) { STATE.labFilter[part] = c.dataset.lf; renderLabs(part); return; }
      const ed = e.target.closest('[data-edit]');
      if (ed) {
        const lab = STATE.labs.find(l => l.id === ed.dataset.edit);
        if (lab) openLab(lab, part);
      }
    });
    host.addEventListener('input', e => {
      if (e.target.matches('[data-lab-q]')) {
        STATE.labQuery[part] = e.target.value;
        /* 只重绘列表区，不重绘搜索框本身（避免丢焦点） */
        const keep = e.target;
        renderLabs(part);
        const again = $(`#v-${part.toLowerCase()}-labs .lab-host [data-lab-q]`);
        if (again) { again.focus(); again.setSelectionRange(keep.value.length, keep.value.length); }
      }
    });
  });

  /* 「我的实验」：跨部分聚合页。新建走同一套弹层，但要把部分默认成「当前筛选里最多的那个」——
     这一页没有"当前部分"的概念，所以默认 A，用户可在弹层里改。编辑同理。 */
  const mine = $('#mine-host');
  if (mine) {
    mine.addEventListener('click', async e => {
      const nf = e.target.closest('[data-new]');
      if (nf) { openLab(null, 'A'); return; }
      const ed = e.target.closest('[data-edit]');
      if (ed) {
        const lab = STATE.labs.find(l => l.id === ed.dataset.edit);
        if (lab) openLab(lab, lab.part || 'A');
        return;
      }
      const only = e.target.closest('[data-mine-only]');
      if (only) { STATE.mineOnly = only.dataset.mineOnly; renderMine(); return; }
      const ex = e.target.closest('[data-mine-export]');
      if (ex) {
        try {
          const d = await API.labs.export();
          toast(`已导出 data/labs.json（${d.count} 条实验）`);
        } catch (err) { toast('导出失败：' + err.message, 'danger'); }
      }
    });
    mine.addEventListener('input', e => {
      if (!e.target.matches('[data-mine-q]')) return;
      STATE.mineQuery = e.target.value;
      const keep = e.target.value.length;
      renderMine();
      const again = $('#mine-host [data-mine-q]');
      if (again) { again.focus(); again.setSelectionRange(keep, keep); }
    });
  }

  /* 名词筛选 + 复述（§3.1） */
  PARTS.forEach(part => {
    const host = $(`#terms-${part}`);
    if (host) host.addEventListener('click', e => {
      const c = e.target.closest('[data-tg]');
      if (c) { STATE.termGroup[part] = c.dataset.tg; renderTerms(part); return; }
      const go = e.target.closest('[data-recite-go]');
      if (go) { submitRecite(go.dataset.reciteGo); return; }
      const cl = e.target.closest('[data-recite-clear]');
      if (cl) {
        const tid = cl.dataset.reciteClear;
        delete STATE.recite[tid];
        renderTerms(part);
        return;
      }
      const cn = e.target.closest('[data-recite-canonical]');
      if (cn) {
        const el = $(`#canon-${CSS.escape(cn.dataset.reciteCanonical)}`);
        if (el) el.classList.toggle('hide');
        return;
      }
      /* 「展开看细节」：公式 + 代码落点。默认收起 —— 第一遍只要定义与通俗化解释。 */
      const more = e.target.closest('[data-term-more]');
      if (more) {
        const tid = CSS.escape(more.dataset.termMore);
        const box = $(`#more-${tid}`);
        if (box) {
          box.classList.toggle('hide');
          const open = !box.classList.contains('hide');
          more.textContent = open ? '收起细节 ▴' : '展开看细节：公式 · 代码落点 ▾';
        }
        return;
      }
      /* 自测：只露一道题。它是卡片级的随手一测，不替代四问复述。 */
      const q = e.target.closest('[data-term-quiz]');
      if (q) {
        const tid = CSS.escape(q.dataset.termQuiz);
        const box = $(`#quizbox-${tid}`);
        if (box) {
          box.classList.toggle('hide');
          const open = !box.classList.contains('hide');
          q.textContent = open ? '收起 ▴' : '自测 ▾';
        }
      }
    });
  });

  /* 侧栏开合（§3.4）：宽屏折成图标条，≤700px 当抽屉打开 */
  const navBtn = $('#nav-btn');
  const shell = $('#shell');
  const scrim = $('#nav-scrim');
  const closeNav = () => shell.classList.remove('nav-open');
  if (navBtn) navBtn.addEventListener('click', () => {
    if (window.matchMedia('(max-width: 700px)').matches) {
      shell.classList.toggle('nav-open');
    } else {
      shell.classList.toggle('nav-fold');
      STATE.navFold = shell.classList.contains('nav-fold');
      try { localStorage.setItem('dic-nav-fold', STATE.navFold ? '1' : ''); } catch (e) {}
      PARTS.forEach(p => renderDock(p));
    }
  });
  if (scrim) scrim.addEventListener('click', closeNav);
  $$('.nav-i').forEach(n => n.addEventListener('click', closeNav));

  /* 分栏面板 / 总览卡墙上的跳转 */
  document.addEventListener('click', e => {
    const gv = e.target.closest('[data-goview]');
    if (gv) { location.hash = '#' + gv.dataset.goview; return; }
    const dl = e.target.closest('[data-dock-lab]');
    if (dl) {
      const part = dl.dataset.dockLab;
      const steps = STATE.flows[part] || [];
      const next = steps.find(s => s.state !== 'done');
      openLab(next ? { prefill: next } : null, part);
    }
  });

  /* 毕业设计指导页：选章节 / 展开章与节 / 标阅读进度 */
  const dicBtn = $('#dic-btn');
  if (dicBtn) dicBtn.addEventListener('click', () => {
    const g = STATE.guide || { chapters: [] };
    if (!g.chapters || !g.chapters.length) return;
    const i = g.chapters.findIndex(c => c.id === guideOpen().chap);
    guideOpen().chap = g.chapters[(i + 1) % g.chapters.length].id;
    renderGuide();
  });
  const guideHost = $('#v-guide');
  if (guideHost) guideHost.addEventListener('click', async e => {
    const r = e.target.closest('[data-read]');
    if (r) {
      const sid = r.dataset.read, to = r.dataset.to;
      try {
        await API.guide.read({ section_id: sid, status: to });
        // 本地先改，不等重新拉整棵树 —— 点一下要立刻有反馈
        const g = STATE.guide || {};
        (g.chapters || []).forEach(ch => (ch.books || []).forEach(bk =>
          (bk.sections || []).forEach(s => {
            if (s.id !== sid) return;
            s.status = to;
            const done = (bk.sections || []).filter(x => x.status === '已懂').length;
            bk.done = done; bk.total = (bk.sections || []).length;
            ch.done = (ch.books || []).reduce((a, b) => a + (b.done || 0), 0);
            ch.total = (ch.books || []).reduce((a, b) => a + (b.total || 0), 0);
            ch.percent = ch.total ? Math.round(100 * ch.done / ch.total) : 0;
          })));
        renderGuide();
      } catch (err) { toast('进度没存上：' + err.message, 'err'); }
      return;
    }
    const ch = e.target.closest('[data-gchap]');
    if (ch) {
      const id = ch.dataset.gchap;
      guideOpen().chap = guideOpen().chap === id ? '' : id;
      renderGuide();
      return;
    }
    const bk = e.target.closest('[data-gbook]');
    if (bk) {
      const k = bk.dataset.gbook, o = guideOpen();
      o.books[k] = o.books[k] === false ? true : false;
      renderGuide();
      return;
    }
    const sec = e.target.closest('[data-gsec]');
    if (sec) {
      const id = sec.dataset.gsec, o = guideOpen();
      o.sections[id] = !o.sections[id];
      renderGuide();
      return;
    }
  });

  /* 弹层内交互 */
  $('#lab-close').onclick = closeLab;
  $('#lab-cancel').onclick = closeLab;
  $('#lab-mask').addEventListener('click', e => { if (e.target.id === 'lab-mask') closeLab(); });
  $('#lab-save').onclick = saveLab;
  $('#lab-del').onclick = async () => {
    if (!editingId) return;
    if (!confirm('删除这个实验？此操作不可撤销（记录在 dic.db 里，不进 Git 备份）。')) return;
    try {
      await API.labs.remove(editingId);
      closeLab(); await refreshLabs();
      toast('已删除');
    } catch (e) { toast('删除失败：' + e.message, 'err'); }
  };
  $$('[data-add]').forEach(b => b.onclick = () => {
    const kind = b.dataset.add;
    const box = $(kind === 'step' ? '#rep-steps' : kind === 'data' ? '#rep-data' : '#rep-results');
    const n = $$('.rep-row', box).length;
    box.insertAdjacentHTML('beforeend', repRow(kind, {}, n));
  });
  ['#rep-steps', '#rep-data', '#rep-results'].forEach(sel => {
    $(sel).addEventListener('click', e => {
      const d = e.target.closest('[data-del]'); if (!d) return;
      const row = d.closest('.rep-row'); const box = row.parentElement;
      row.remove();
      if (!$$('.rep-row', box).length) {
        const kind = box.id === 'rep-steps' ? 'step' : box.id === 'rep-data' ? 'data' : 'result';
        box.insertAdjacentHTML('beforeend', repRow(kind, {}, 0));
      }
      $$('.rep-row', box).forEach((r, i) => { const n = $('.n', r); if (n) n.textContent = i + 1; });
    });
  });

  /* 流程页：点一下就把子步骤状态改掉 */
  PARTS.forEach(part => {
    const box = $(`#flow-steps-${part}`);
    if (box) box.addEventListener('click', async e => {
      const c = e.target.closest('[data-step]'); if (!c) return;
      const sid = c.dataset.step, st = c.dataset.st;
      try {
        await API.steps.set(sid, { status: st });
        const s = (STATE.flows[part] || []).find(x => x.id === sid);
        if (s) s.state = st;
        renderFlow(part); renderOverview();
        toast(`${sid.toUpperCase()} → ${(STEP_STATE[st] || [''])[0]}`);
      } catch (err) { toast('状态更新失败：' + err.message, 'err'); }
    });
  });

  /* 上传表单 */
  ['#u-type', '#u-member', '#u-date', '#u-version', '#u-params'].forEach(sel => {
    const mark = () => { uTouched = true; };
    $(sel).addEventListener('input', mark);
    $(sel).addEventListener('input', updatePreview);
    $(sel).addEventListener('change', updatePreview);
  });
  $('#u-submit').onclick = async () => {
    const p = formPayload();
    const btn = $('#u-submit');
    btn.disabled = true; btn.textContent = '提交中…';
    try {
      const files = $('#u-file').files;
      let list = [];
      if (files && files.length) list = await API.uploadFiles(files, p);
      const r = await API.uploads.create(Object.assign({}, p, {
        files: list,
        summary: $('#u-summary').value.trim(),
        metrics: $('#u-metrics').value.trim(),
      }));
      toast('已上传 → ' + r.archive_path);
      STATE.uploads = await API.uploads.list();
      renderUploads(); renderOverview();
      $('#u-summary').value = ''; $('#u-metrics').value = ''; $('#u-file').value = '';
      $('#db-stat').textContent = `${STATE.labs.length} 实验 · ${STATE.uploads.length} 上传`;
    } catch (e) { toast('提交失败：' + e.message, 'err'); }
    finally { btn.disabled = false; btn.textContent = '提交'; updatePreview(); }
  };

  /* 采集登记死链路已整体移除（迭代05 冗余审查 R2）；data-close 是各弹层通用关闭按钮 */
  $$('[data-close]').forEach(b => b.onclick = () => $('#' + b.dataset.close).classList.remove('on'));

  /* 同步登记 */
  $('#sync-add').onclick = () => {
    const ch = $('#y-channel').value;
    $('#y-endpoint').value = ch === 'smb' ? '\\\\10.20.30.40\\dic-course\\'
                                          : 'http://10.20.30.41/git/dic-course.git';
    $('#sync-mask').classList.add('on');
  };
  $('#sync-mask').addEventListener('click', e => { if (e.target.id === 'sync-mask') e.target.classList.remove('on'); });
  $('#y-channel').addEventListener('change', () => {
    $('#y-endpoint').value = $('#y-channel').value === 'smb'
      ? '\\\\10.20.30.40\\dic-course\\' : 'http://10.20.30.41/git/dic-course.git';
  });
  $('#y-save').onclick = async () => {
    try {
      await API.sync.create({
        channel: $('#y-channel').value, action: $('#y-action').value,
        endpoint: $('#y-endpoint').value.trim(),
        file_count: parseInt($('#y-count').value || '0', 10),
        result: $('#y-result').value, message: $('#y-message').value.trim(),
      });
      $('#sync-mask').classList.remove('on');
      STATE.syncs = await API.sync.list();
      renderSync();
      toast('已记录同步');
    } catch (e) { toast('记录失败：' + e.message, 'err'); }
  };

  /* 冲突处理 */
  $('#cf-list').addEventListener('click', async e => {
    const b = e.target.closest('[data-cf]'); if (!b) return;
    try {
      await API.conflicts.resolve(b.dataset.cf, { resolution: b.dataset.res, decided_by: 'ui' });
      STATE.conflicts = await API.get('/api/conflicts');
      renderSync();
      toast('已登记处理方式');
    } catch (err) { toast('操作失败：' + err.message, 'err'); }
  });

  /* 导出 / 导入 */
  $('#export-btn').onclick = () => {
    if (!STATE.labs.length) { toast('还没有实验可导出', 'err'); return; }
    window.location.href = '/api/labs/export';
    toast('已导出 labs.json 到 data/ 目录');
  };
  /* 交付包：实验记录 + 上传台账 + 已归档文件 + 自动交付说明 */
  const dbtn = $('#dossier-btn');
  if (dbtn) dbtn.onclick = () => {
    window.location.href = '/api/export/dossier';
    toast('正在打包交付包……浏览器会自动下载 zip');
  };
  $('#import-btn').onclick = () => $('#import-file').click();
  $('#import-file').onchange = async (e) => {
    const f = e.target.files[0]; if (!f) return;
    try {
      const txt = await f.text();
      const json = JSON.parse(txt);
      const r = await API.labs.import(json);
      toast(`导入完成：新增 ${r.added} 条` + (r.conflicted.length ? `，${r.conflicted.length} 条同名已另存为副本` : ''));
      const d = await API.bootstrap();
      Object.assign(STATE, { labs: d.labs, conflicts: d.conflicts });
      PARTS.forEach(renderLabs); renderMine(); renderSync(); renderOverview();
    } catch (err) { toast('导入失败：' + err.message, 'err'); }
    e.target.value = '';
  };

  /* ---------------- 讲课台（老师） ---------------- */
  const gotoLab = p => { location.hash = '#' + String(p).toLowerCase() + '-labs'; };

  const ovT = $('#ov-teacher');
  if (ovT) ovT.addEventListener('click', async e => {
    const g = e.target.closest('[data-golab]');
    if (g) { gotoLab(g.dataset.golab); return; }
    const tk = e.target.closest('[data-tk]');
    if (tk) {
      try {
        await API.teacher.taskStatus(tk.dataset.tk, { status: tk.dataset.ts });
        STATE.tasks = await API.teacher.tasks();
        renderOverviewTeacher(); renderTasks();
        toast('任务状态已更新');
      } catch (err) { toast('更新失败：' + err.message, 'err'); }
    }
  });

  $('#h-save').onclick = saveHandout;
  $('#h-cancel').onclick = resetHandoutForm;

  /* 讲义 Word 导入（迭代12）：.docx → Markdown，公式由 OMML 转成 $LaTeX$。
     三件事一起做：① 转正文填进左框（老师过一遍再保存）② 原始 .docx 作为附件落盘留档
     ③ 把统计念出来（转了多少公式 / 多少插图），**不替老师判断内容对不对**。 */
  const hoBtn = $('#h-docx'), hoFile = $('#h-docx-file');
  if (hoBtn && hoFile) {
    hoBtn.onclick = () => hoFile.click();
    hoFile.onchange = async () => {
      const f = hoFile.files && hoFile.files[0];
      hoFile.value = '';
      if (!f) return;
      const old = hoBtn.textContent;
      hoBtn.disabled = true;
      hoBtn.textContent = '解析中…';
      try {
        const r = await API.teacher.importDocx(f);
        $('#h-title').value = ($('#h-title').value || '').trim()
          || f.name.replace(/\.[^.]+$/, '');
        $('#h-body').value = r.markdown || '';
        const s = r.stats || {};
        $('#h-analysis').textContent =
          `已导入：${s.math || 0} 个公式转成 $LaTeX$ · ${s.images || 0} 处插图 · ${s.headings || 0} 个小节`;
        try {
          dFiles = dFiles.concat(await API.teacher.uploadHandoutFiles([f]));
          toast(`已导入 ${f.name}：公式 ${s.math || 0} 个已转为 LaTeX，原文件已留档 —— 请核对后保存`);
        } catch (e2) {
          toast(`正文已导入，但原文件留档失败：${e2.message}`, 'err');
        }
      } catch (e) {
        toast(e.message, 'err');
      } finally {
        hoBtn.disabled = false;
        hoBtn.textContent = old;
      }
    };
  }

  $('#h-analyze').onclick = async () => {
    const body = $('#h-body').value;
    if (!body.trim()) { toast('先把讲义正文粘进来', 'err'); return; }
    try {
      const a = await API.teacher.analyze({ body });
      $('#h-analysis').innerHTML = a.count
        ? `看上去能抽出 <b>${a.count}</b> 条术语（高 ${a.high} · 中 ${a.mid} · 低 ${a.low}）：`
          + a.candidates.slice(0, 10).map(c => esc(c.term)).join('、') + (a.count > 10 ? ' …' : '')
        : '没抽到可定义的术语 —— 试试给小节加标题，或写成「X 是 …」的完整句子';
    } catch (e) { toast('解析失败：' + e.message, 'err'); }
  };

  $('#h-list').addEventListener('click', async e => {
    const gen = e.target.closest('[data-hgen]');
    if (gen) {
      try {
        const g = await API.teacher.generate(gen.dataset.hgen);
        if (g.created) {
          toast(`生成 ${g.created} 张草稿`
            + ((g.dups || []).length ? `，其中 ${g.dups.length} 条与已有卡同名` : ''));
        } else {
          toast(g.hint || '没有新的可抽取术语', g.hint ? 'err' : '');
        }
        draftFilter = 'draft';
        await load();
      } catch (err) { toast('生成失败：' + err.message, 'err'); }
      return;
    }
    const ed = e.target.closest('[data-hedit]');
    if (ed) {
      const h = STATE.handouts.find(x => x.id === ed.dataset.hedit);
      if (!h) return;
      editingHandout = h.id;
      $('#h-title').value = h.title;
      $('#h-part').value = h.part;
      $('#h-body').value = h.body;
      $('#h-analysis').textContent = '';
      $('#h-cancel').classList.remove('hide');
      $('#h-save').textContent = '保存修改';
      window.scrollTo(0, 0);
      toast('已载入讲义，改完点「保存修改」');
      return;
    }
    const del = e.target.closest('[data-hdel]');
    if (del) {
      if (!confirm('删除这份讲义？已发布的名词卡会保留，未发布的草稿一并删除。')) return;
      try {
        await API.teacher.deleteHandout(del.dataset.hdel);
        if (editingHandout === del.dataset.hdel) resetHandoutForm();
        await load();
        toast('已删除');
      } catch (err) { toast('删除失败：' + err.message, 'err'); }
    }
  });

  $('#d-chips').addEventListener('click', e => {
    const c = e.target.closest('[data-df]'); if (!c) return;
    draftFilter = c.dataset.df; renderDrafts();
  });

  $('#d-batch').onclick = async () => {
    const ids = STATE.drafts
      .filter(d => d.status === 'draft' && d.confidence === 'high').map(d => d.id);
    if (!ids.length) { toast('没有高置信的待审草稿', 'err'); return; }
    if (!confirm(`发布这 ${ids.length} 张高置信草稿？发布后学生在「名词解释」页立刻能看到。`)) return;
    try {
      const r = await API.teacher.publishBatch({ ids });
      toast(`已发布 ${(r.published || []).length} 张`
        + ((r.merged || []).length ? `，并入 ${r.merged.length} 张` : '')
        + ((r.skipped || []).length ? `，跳过 ${r.skipped.length} 张同名` : '')
        + ((r.renamed || []).length ? `，${r.renamed.length} 张同名已改名另存` : ''));
      await load();
    } catch (err) { toast('批量发布失败：' + err.message, 'err'); }
  };

  $('#d-list').addEventListener('click', async e => {
    const ed = e.target.closest('[data-dedit]');
    if (ed) {
      editingDraft = editingDraft === ed.dataset.dedit ? null : ed.dataset.dedit;
      renderDrafts();
      return;
    }
    const sv = e.target.closest('[data-dsave]');
    if (sv) {
      const id = sv.dataset.dsave;
      const card = sv.closest('.term');
      const p = {};
      $$('[data-dk]', card).forEach(t => { p[t.dataset.dk] = t.value.trim(); });
      const d = STATE.drafts.find(x => x.id === id) || {};
      try {
        const r = await API.teacher.saveDraft(id, {
          term: d.term, part: d.part, grp: d.grp, en: d.en, prereq: d.prereq, ...p,
        });
        toast(`已保存（覆盖 ${r.coverage}/5）`
          + (r.needs.length ? `，还缺 ${r.needs.map(x => SEG_NAME[x] || x).join('、')}` : ''));
        editingDraft = null;
        await load();
      } catch (err) { toast('保存失败：' + err.message, 'err'); }
      return;
    }
    const pub = e.target.closest('[data-dpub]');
    if (pub) { await publishDraft(pub.dataset.dpub, pub.dataset.mode || 'rename'); return; }
    const dl = e.target.closest('[data-ddel]');
    if (dl) {
      if (!confirm('删除这张草稿？已发布的卡在 data/terms.json 里，不会被删。')) return;
      try { await API.teacher.deleteDraft(dl.dataset.ddel); await load(); toast('草稿已删除'); }
      catch (err) { toast('删除失败：' + err.message, 'err'); }
    }
  });

  $('#t-add').onclick = async () => {
    const title = $('#t-title').value.trim();
    if (!title) { toast('任务标题必填', 'err'); return; }
    try {
      await API.teacher.addTask({
        title, part: $('#t-part').value, due: $('#t-due').value.trim(),
        brief: $('#t-brief').value.trim(),
        lab_id: ($('#t-lab') && $('#t-lab').value) || '',
      });
      $('#t-title').value = ''; $('#t-brief').value = ''; $('#t-due').value = '';
      toast('任务已发布 —— 学生在总览页「老师布置」里能看到');
      await load();
    } catch (e) { toast('发布失败：' + e.message, 'err'); }
  };

  $('#t-list').addEventListener('click', async e => {
    const st = e.target.closest('[data-tst]');
    if (st) {
      try {
        await API.teacher.taskStatus(st.dataset.tst, { status: st.dataset.to });
        STATE.tasks = await API.teacher.tasks();
        renderTasks(); renderOverviewTeacher();
        toast('已更新');
      } catch (err) { toast('更新失败：' + err.message, 'err'); }
      return;
    }
    const dl = e.target.closest('[data-tdel]');
    if (dl) {
      if (!confirm('删除这条任务？')) return;
      try { await API.teacher.delTask(dl.dataset.tdel); await load(); toast('已删除'); }
      catch (err) { toast('删除失败：' + err.message, 'err'); }
    }
  });

  $('#l-add').onclick = async () => {
    const name = $('#l-name').value.trim();
    if (!name) { toast('实验名称必填', 'err'); return; }
    const steps = $('#l-steps').value.split('\n').map(s => s.trim()).filter(Boolean)
      .map((s, i) => {
        const parts = s.split('|');
        return { no: i + 1, title: (parts[0] || '').trim(), detail: (parts[1] || '').trim() };
      });
    try {
      await API.labs.create({
        name, part: $('#l-part').value, origin: 'teacher', status: 'planned',
        goal: $('#l-goal').value.trim(), method: $('#l-method').value.trim(),
        steps, tags: ['老师发布'],
      });
      $('#l-name').value = ''; $('#l-goal').value = '';
      $('#l-method').value = ''; $('#l-steps').value = '';
      toast('实验已发布 —— 学生在该部分的「实验」页能看到');
      await load();
    } catch (e) { toast('发布失败：' + e.message, 'err'); }
  };

  $('#l-list').addEventListener('click', e => {
    const g = e.target.closest('[data-golab]');
    if (g) gotoLab(g.dataset.golab);
  });

  /* 键盘 */
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') { closeLab(); $$('.mask').forEach(m => m.classList.remove('on')); }
    if ((e.ctrlKey || e.metaKey) && e.key === 's' && $('#lab-mask').classList.contains('on')) {
      e.preventDefault(); saveLab();
    }
  });
}

/* ============================================================ 启动 */
function boot() {
  try {
    const t = localStorage.getItem('dic-theme');
    if (t) document.documentElement.setAttribute('data-theme', t);
    /* 侧栏折起状态记住：宽屏上折过一次，下次打开还折着（窄屏不适用） */
    if (localStorage.getItem('dic-nav-fold') && !window.matchMedia('(max-width: 880px)').matches) {
      $('#shell').classList.add('nav-fold');
    }
  } catch (e) {}
  bind();
  route();
  load();
  /* 局域网分享地址：有就显示在协同同步页顶部，失败静默（单机使用场景）。
     迭代13：只给一串裸 IP 不够用 —— 一台机器上 VMware / 手机热点 / VPN 的地址
     跟校园网地址**长得一模一样**，同学最容易点的就是错的那个。
     所以按"是不是默认路由出口"排好序、标出推荐与虚拟网卡；复制按钮**只复制推荐的那个**
     （往群里发一个地址就够了，发一串反而让人不知道该点哪个）。 */
  API.get('/api/lan').then(d => {
    const items = (d.ifaces && d.ifaces.length)
      ? d.ifaces
      : (d.ips || []).map(ip => ({ ip, iface: '', recommended: false, virtual: false }));
    if (!items.length) return;
    const u = (ip) => `http://${ip}:${d.port}`;
    const best = items.find(x => x.recommended) || items[0];
    $('#lan-share').style.display = '';
    /* 做成真链接（手机上点一下就打开）—— 迭代09 · UX-09-02：手机上没人愿意手抄 IP。 */
    $('#lan-urls').innerHTML = items.map(x => {
      const tag = x.recommended ? '<span class="badge ok">推荐</span>'
        : (x.virtual ? '<span class="badge warn">虚拟网卡 · 同学连不上</span>' : '');
      const name = x.iface ? `<span class="tiny muted">${esc(x.iface)}</span>` : '';
      return `<span class="lan-item${x.recommended ? ' on' : ''}">`
        + `<a class="link mono selall" href="${esc(u(x.ip))}">${esc(u(x.ip))}</a>`
        + name + tag + '</span>';
    }).join('');
    $('#lan-copy').onclick = () => copyText(u(best.ip), $('#lan-copy'));
  }).catch(() => {});
}
document.addEventListener('DOMContentLoaded', boot);
})();
