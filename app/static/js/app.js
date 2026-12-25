/* ==========================================================================
   app.js —— DIC 课设工作台前端（原生 JS，无依赖）
   位置：辅助函数 / 状态 / 路由 / 启动加载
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


const PARTS = ['A', 'B', 'C'];
const STATE = { course: null, flows: {}, terms: [], labs: [], navFold: false };
/* 2026-12-07：其它分片（handout-read.js 的「这一节的名词」、handout-lab.js 回写实验）
   一直按 window.STATE 取状态，而 STATE 只是本文件的顶层 const、挂不到 window 上，
   于是名词块永远拿到空数组、71 张卡在正文里一张都不显示。这里显式暴露一次；
   仍是同一份对象，不新增第二份状态。 */
window.STATE = STATE;

const PART_LABEL = {
  A: '立体视觉标定与三维重建',
  B: '2D-DIC 图像匹配引擎',
  C: '变形后处理与系统封装',
};
const PART_SHORT = { A: '标定与三维重建', B: '2D-DIC 引擎', C: '后处理与封装' };
/* 采集台（拍照程序）的地址：前端唯一出处；后端端口在 capture_service.PORT */
window.CAPTURE_ORIGIN = 'http://' + location.hostname + ':8321';

const VIEWS = {
  /* 界面上真实存在的视图（2026-12-22）：讲义 / 线代 是资料库里的两个页签，共用 v-library 这块主区；
     其它旧视图（docs / figures / a-flow … / mine）的界面早已删除，不再留在这里，未知 hash 一律回落默认视图。
     第二项固定为空：顶栏只放页面标题，不再放统计字 / 副标题（2026-12-24 界面回归仍守着这条）。 */
  handout: ['资料库', ''],
  algebra: ['资料库', ''],
  lab1: ['实验一 · 角点识别', ''],
  lab2: ['实验二 · 单目标定', ''],
  lab3: ['实验三 · 双目标定', ''],
  lab4: ['实验四 · 轨迹追踪', ''],
  lab5: ['实验五 · 挠度对比', ''],
  library: ['资料库', ''],
  overview: ['总览', ''],
};

/* ============================================================ 路由 */
/* 默认视图只有这一处真源。以前 route() 写 '#handout'、handout.js 的自动翻节却写
   (location.hash || '')，用户直接打开根 URL（无 #）时两者不一致：页面显示讲义，
   翻节却认为「不在讲义页」而永久失效（2026-11-28 实测复现）。所有要判断当前页的
   地方一律走这个函数，不再各自猜默认值。 */
const DEFAULT_VIEW = 'handout';
/* 旧地址 #calib 归一为实验二（单目标定）；#lab1 ~ #lab4 各自是独立实验页。
   返回的是**归一之后**的视图名，route() 与 currentView() 共用这一处，不各猜一遍。 */
const VIEW_ALIAS = { calib: 'lab2' };
function canonView(v) { return VIEW_ALIAS[v] || v; }
/* 视图名归一：裸锚点（#L07 / #sec-…）归回所属视图、别名归一、未知回落默认。route() 与 currentView() 共用这一处。 */
function normalizeView(v) {
  let cv = String(v || '');
  if (/^L[0-9]{2}/.test(cv)) cv = 'algebra';
  else if (/^sec-|^sub-|^fig-|^term-/.test(cv)) cv = 'handout';
  cv = canonView(cv);
  return VIEWS[cv] ? cv : DEFAULT_VIEW;
}
function currentView() {
  const raw = (location.hash || '').slice(1);
  if (!raw) return DEFAULT_VIEW;
  const cv = normalizeView(raw.split('!')[0]);
  /* #library 是资料库的外壳：正在看讲义 / 线代页签时，翻节与高亮要知道是哪一本 */
  if (cv === 'library' && window.LIBVIEW && window.LIBVIEW.activeTab) {
    const t = window.LIBVIEW.activeTab();
    if (t === 'handout' || t === 'algebra') return t;
  }
  return cv;
}
window.currentView = currentView;
window.DEFAULT_VIEW = DEFAULT_VIEW;

function route() {
  /* hash 形如 #handout 或 #handout!sec-3-2（后半段是这一页里要打开哪一节）。
     单页应用里 location.hash 被路由占用，所以交叉引用靠 '!' 把「页 + 锚点」一起带上。 */
  const raw = (location.hash || '#' + DEFAULT_VIEW).slice(1);
  const bang = raw.indexOf('!');
  let v = bang >= 0 ? raw.slice(0, bang) : raw;
  const anchor = bang >= 0 ? raw.slice(bang + 1) : '';
  /* 锚点被浏览器写进 hash 时（#sub-3.6.3 / #L07），它不是视图名：
     原来这里对 const v 再赋值会抛 Assignment to constant variable（点子节交叉引用
     必现，页面卡在「读取中…」），改成 let 并按锚点种类归回正确视图。 */
  v = normalizeView(v);
  /* 2026-12-22：讲义、线代并入资料库，是资料库里的两个页签；主区只亮 v-library 这一块。 */
  const domV = (v === 'handout' || v === 'algebra') ? 'library' : v;
  const prevOn = document.querySelector('.view.on');
  const sameView = !!prevOn && prevOn.id === 'v-' + domV;
  $$('.nav-i').forEach(n => n.classList.toggle('on', n.dataset.v === domV));
  $$('.view').forEach(s => s.classList.toggle('on', s.id === 'v-' + domV));
  $('#vtitle').textContent = VIEWS[domV][0];
  $('#vsub').textContent = '';
  $('#body').classList.toggle('wide', domV === 'library');
  const anchorHere = anchor && document.getElementById(anchor);
  if (!(sameView && anchorHere)) {
    $('#body').scrollTop = 0;
    window.scrollTo(0, 0);
  }
  if (domV === 'library' && window.LIBVIEW) {
    LIBVIEW.show(v, anchor);
    const at = LIBVIEW.activeTab ? LIBVIEW.activeTab() : '';
    if (at === 'handout' || at === 'algebra') HDVIEW.show(at, anchor);
    else if (v === 'handout' || v === 'algebra') HDVIEW.show(v, anchor);
  } else if (window.HDVIEW) {
    HDVIEW.show(v, anchor);
  }
  if (v === 'overview') renderOverview();

}
window.addEventListener('hashchange', route);

/* ==================================================== 加载与刷新 */
async function load() {
  try {
    const d = await API.bootstrap();
    Object.assign(STATE, { course: d.course, flows: d.flows || {}, terms: d.terms || [], labs: d.labs || [] });
    $('#db-stat').textContent = `${STATE.labs.length} 实验`;
    /* 名词卡随 bootstrap 一起到达，但讲义可能已经先渲染完（route() 在 load() 之前跑），
       那一次拿到的是空数组，「这一节的名词」整块不会出现。这里只补缺的块：
       不重画正文、不重设滚动位置，读者不会被打断。 */
    if (window.HDINT && HDINT.paintTerms) HDINT.paintTerms(document.getElementById('hd-main'));
    renderAll();
  } catch (e) {
    $('#db-stat').textContent = '未连接';
    toast('无法连接本地服务：' + e.message + '（请确认已双击 启动.bat）', 'err');
  }
}

function renderAll() {
  renderOverview();
}
