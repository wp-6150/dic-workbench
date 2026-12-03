'use strict';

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

/* 讲义正文里混着 markdown（标题 / 图 / 表格 / 公式），必须过 MD.render 才不至于
   把 `![图1.1 …](…)` 原样显示出来。这也是修 md.js 双重转义那条路线的真实用户。 */

/* 代码对照卡（用户 m00663 只选了这一种形态）：函数 → 作用 → 对应公式 → 对应数据文件。
   按 section 挂在讲义小节下，和名词解释并列 —— 讲义的 §1.6/§2.7/§3.5/§4.7
   本来就是「代码对照」小节，卡片上那四行就是它的正文结构。 */

/* 目录树的节 → 名词卡的 section 键。两者都是「N.N 小节名」这一个字符串，
   拿 title 直接查表即可；单独抽成函数是为了把这个约定写在一处。 */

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

