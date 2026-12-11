'use strict';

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

  _el('#theme-btn').onclick = () => {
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
  /* 讲义正文自己带的插图（<figure><img>）点开也走同一个放大层。
     这批图是讲义 assets/img/ 里的 webp，不在 data/figures.json 里，所以列表就地取
     「同一篇正文里的所有图」—— 左右翻就是从这张翻到这篇的下一张。 */
  document.addEventListener('click', e => {
    const im = e.target.closest('#hd-main img, #alg-main img');
    if (!im) return;
    const host = im.closest('article') || $('#hd-main');
    const figs = host ? [...host.querySelectorAll('img')].filter(x => x.getAttribute('src'))
      .map(x => ({
        src: x.getAttribute('src'),
        caption: ((x.closest('figure') || {}).querySelector
          ? (x.closest('figure').querySelector('figcaption') || {}).textContent || x.alt || ''
          : x.alt || '').trim(),
      })) : [];
    if (!figs.length) return;
    e.preventDefault();
    const i = figs.findIndex(f => f.src === im.getAttribute('src'));
    LIGHT.open(figs, i < 0 ? 0 : i);
  });

  document.addEventListener('click', e => {
    const b = e.target.closest('[data-fig]');
    if (!b) return;
    const all = allFigures();
    const i = Number(b.dataset.i);
    LIGHT.open(all, isNaN(i) ? all.findIndex(f => f.id === b.dataset.fig) : i);
  });
  _el('#lb-close').onclick = () => LIGHT.close();
  _el('#lb-prev').onclick = () => LIGHT.step(-1);
  _el('#lb-next').onclick = () => LIGHT.step(1);
  _el('#lightbox').addEventListener('click', e => {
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
    _el('#fb-save').onclick = async () => {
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
    _el('#fb-export').onclick = async () => {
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
    _el('#fb-list').addEventListener('click', async e => {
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
            } catch (err) { toast('进度没存上：' + err.message, 'err'); }
      return;
    }
    const ch = e.target.closest('[data-gchap]');
    if (ch) {
      const id = ch.dataset.gchap;
      guideOpen().chap = guideOpen().chap === id ? '' : id;
          return;
    }
    const bk = e.target.closest('[data-gbook]');
    if (bk) {
      const k = bk.dataset.gbook, o = guideOpen();
      o.books[k] = o.books[k] === false ? true : false;
          return;
    }
    const sec = e.target.closest('[data-gsec]');
    if (sec) {
      const id = sec.dataset.gsec, o = guideOpen();
      o.sections[id] = !o.sections[id];
          return;
    }
  });

  bindPanels();
}
