/* ==========================================================================
   app.js —— DIC 课设工作台前端（原生 JS，无依赖）
   信息架构：总览（整个课设）→ A / B / C 三部分（各含 流程 / 名词 / 实验）→ 工具
   ========================================================================== */
'use strict';

/* ------------------------------------------------------------- 小工具 */
const $  = (s, r) => (r || document).querySelector(s);
/* 事件绑定用的空壳元素（2026-11-28 重构）：上层视图删掉后，仍有一批绑定指向不存在的
   节点；直接绑定会在**启动阶段**抛 null.onclick 把整个单页应用卡死（实测：页面只剩
   「读取中…」）。这里让绑定落在一个什么都不做的空壳上，缺节点就不再是致命错误。
   注意：只用于「绑定」，读取值仍然必须用 $()，缺了要照旧报错——静默读到假值更危险。 */
function _el(sel) {
  var el = $(sel);
  if (el) return el;
  return {
    addEventListener: function () {}, removeEventListener: function () {},
    classList: { add: function () {}, remove: function () {}, toggle: function () {}, contains: function () { return false; } },
    style: {}, dataset: {}, appendChild: function () {}, querySelector: function () { return null; },
    focus: function () {}, click: function () {}, remove: function () {},
    innerHTML: '', textContent: '', value: '', files: null,
  };
}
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
/* chapter-nav.js 在 IIFE 外，需要复用这一条提示，不另写一套 toast。 */
window.toast = toast;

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
  labs: [],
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
/* 2026-12-07：其它分片（handout-read.js 的「这一节的名词」、handout-lab.js 回写实验）
   一直按 window.STATE 取状态，而 STATE 只是本文件的顶层 const、挂不到 window 上，
   于是名词块永远拿到空数组、71 张卡在正文里一张都不显示。这里显式暴露一次；
   仍是同一份对象，不新增第二份状态。 */
window.STATE = STATE;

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
  /* 2026-11-28 重构后的五个一级入口：讲义 / 线性代数 / 实验一 / 实验二 / 工具。
     原 guide（三章节）、docs、a/b/c-*、upload、sync、teacher 已按
     docs/decisions-工作台重构.md 的 D3/D10 下线，视图与渲染函数在第二批清理里删掉。 */
  handout: ['立体视觉标定与三维重建', '第 0–4 章连续阅读；附录 A–G 收在目录树底部，正文不夹附录'],
  algebra: ['线性代数', '独立一册 8 篇：奇异值分解 / RQ 分解 / 最小二乘 / 本质矩阵与三角化 —— 与讲义 §小节双向互链'],
  // 2026-12-02：单目 / 双目两个入口合并成这一页（两步都在同一组「标定三步」里）
  calib: ['相机标定', '获取相机 → 单目标定（内参、畸变）→ 双目标定（R、t、基线）；照片分组与方案也在这页'],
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
  mine: ['我的实验', '三个部分的实验汇总 —— 含你自己新建的（名称 / 流程 / 数据 / 结果）'],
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
/* 默认视图只有这一处真源。以前 route() 写 '#handout'、handout.js 的自动翻节却写
   (location.hash || '')，用户直接打开根 URL（无 #）时两者不一致：页面显示讲义，
   翻节却认为「不在讲义页」而永久失效（2026-11-28 实测复现）。所有要判断当前页的
   地方一律走这个函数，不再各自猜默认值。 */
const DEFAULT_VIEW = 'handout';
/* 旧地址还活在书签、讲义交叉引用和历史记录里：#lab1 / #lab2 一律落到合并后的相机标定页。
   返回的是**归一之后**的视图名，route() 与 currentView() 共用这一处，不各猜一遍。 */
const VIEW_ALIAS = { lab1: 'calib', lab2: 'calib' };
function canonView(v) { return VIEW_ALIAS[v] || v; }
function currentView() {
  const raw = (location.hash || '').slice(1);
  if (raw) return canonView(raw.split('!')[0]);
  const on = document.querySelector('.view.on');
  return on ? on.id.replace(/^v-/, '') : DEFAULT_VIEW;
}
window.currentView = currentView;
window.DEFAULT_VIEW = DEFAULT_VIEW;

function route() {
  /* hash 形如 #handout 或 #handout!sec-3-2（后半段是这一页里要打开哪一节）。
     单页应用里 location.hash 被路由占用，所以交叉引用靠 '!' 把「页 + 锚点」一起带上。 */
  const raw = (location.hash || '#' + DEFAULT_VIEW).slice(1);
  let v = raw.split('!')[0];
  const anchor = raw.split('!')[1] || '';
  /* 锚点被浏览器写进 hash 时（#sub-3.6.3 / #L07），它不是视图名：
     原来这里对 const v 再赋值会抛 Assignment to constant variable（点子节交叉引用
     必现，页面卡在「读取中…」），改成 let 并按锚点种类归回正确视图。 */
  if (/^L\d{2}/.test(v)) v = 'algebra';
  else if (/^sec-|^sub-|^fig-|^term-/.test(v)) v = 'handout';
  v = canonView(v);
  if (!VIEWS[v]) v = DEFAULT_VIEW;
  $$('.nav-i').forEach(n => n.classList.toggle('on', n.dataset.v === v));
  $$('.view').forEach(s => s.classList.toggle('on', s.id === 'v-' + v));
  $('#vtitle').textContent = VIEWS[v][0];
  $('#vsub').textContent = VIEWS[v][1];
  /* 2026-11-29：讲义/线代是「目录树 + 正文」两栏工具页，居中留白会在导航与目录树之间
     空出 200 多像素（1764 宽实测 207px）。这两页改成通栏，其余页仍按 --w-body 居中。 */
  $('#body').classList.toggle('wide', v === 'handout' || v === 'algebra');
  /* 2026-11-29：整章连续读之后，点左侧同章的某一节只改 hash、就地滚动。
     这里若无条件 scrollTo(0,0)，会和 scrollToSec 的平滑滚动打架（实测：点 2.5 被拽回顶部）。
     判据：当前视图没变 + 锚点元素已经在页面上 → 说明目标就在已渲染的这一章里，别动滚动条。 */
  const sameView = document.querySelector('.view.on') && document.querySelector('.view.on').id === 'v-' + v;
  const anchorHere = anchor && document.getElementById(anchor);
  if (!(sameView && anchorHere)) {
    $('#body').scrollTop = 0;
    window.scrollTo(0, 0);
  }
  if (window.HDVIEW) HDVIEW.show(v, anchor);
  if (v === 'overview') renderOverview();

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
      labs: d.labs || [],
      handouts: d.handouts || [], drafts: d.drafts || [], tasks: d.tasks || [],
      animations: d.animations || null,
      figures: d.figures || { items: [] },
      codeRefs: (d.code_refs && d.code_refs.items) || [],
    });
    /* 动画规格交给播放器（本地代码，不发任何请求） */
    if (window.ANIM) ANIM.setData(STATE.animations);
    $('#nav-course').textContent = STATE.course ? STATE.course.title : '';
    $('#db-stat').textContent = `${STATE.labs.length} 项实验`;
    /* 名词卡随 bootstrap 一起到达，但讲义可能已经先渲染完（route() 在 load() 之前跑），
       那一次拿到的是空数组，「这一节的名词」整块不会出现。这里只补缺的块：
       不重画正文、不重设滚动位置，读者不会被打断。 */
    if (window.HDINT && HDINT.paintTerms) HDINT.paintTerms(document.getElementById('hd-main'));
    renderAll();
    /* 讲义的目录树与阅读进度已搬到 handout.js（它按需自己取 /api/handout），
       这里不再拉 guide —— 否则一个已删函数会让整个 load() 抛错、页面停在「未连接」。 */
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
  PARTS.forEach(p => renderDock(p));
}

function renderAll() {
  renderOverview();

  PARTS.forEach(p => { renderFlow(p); renderDock(p); renderTerms(p); renderLabs(p); });

}

