'use strict';

/* ============================================================ 事件 */
function bind() {
  /* 带 data-v 的是工作台内部视图；带 data-ext 的是采集台里的独立页面（数据处理 / 轨迹追踪），
     点一下先确保采集台在跑，再打开那一页；纯链接（挠度对比 -> /bridge）交给浏览器自己跳。 */
  $$('.nav-i[data-v]').forEach(el => el.onclick = () => { location.hash = '#' + el.dataset.v; });
  $$('.nav-i[data-ext]').forEach(el => el.onclick = () => { if (window.openCapturePage) window.openCapturePage(el.dataset.ext); });

  _el('#theme-btn').onclick = () => {
    const cur = document.documentElement.getAttribute('data-theme');
    const next = cur === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem('dic-theme', next); } catch (e) {}
  };

  /* 讲义/线代正文里的插图点开走同一个放大层；列表就地取「这篇正文里的所有图」，左右翻。 */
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

  _el('#lb-close').onclick = () => LIGHT.close();
  _el('#lb-prev').onclick = () => LIGHT.step(-1);
  _el('#lb-next').onclick = () => LIGHT.step(1);
  _el('#lightbox').addEventListener('click', e => {
    if (e.target === $('#lightbox')) LIGHT.close();
  });
  document.addEventListener('keydown', e => {
    if (!LIGHT.isOpen()) return;
    if (e.key === 'Escape') LIGHT.close();
    else if (e.key === 'ArrowLeft') LIGHT.step(-1);
    else if (e.key === 'ArrowRight') LIGHT.step(1);
  });

  /* 用户反馈：入口在侧栏左下角 ✎，只打本机接口（不联网、不要账号） */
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
        toast('收到了。它只存在这台电脑上');
      } catch (e) {
        $('#fb-hint').textContent = e.message;
      } finally {
        btn.disabled = false;
      }
    };
  }

  /* 侧栏开合：宽屏折成图标条，≤700px 当抽屉打开 */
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
    }
  });
  if (scrim) scrim.addEventListener('click', closeNav);
  $$('.nav-i').forEach(n => n.addEventListener('click', closeNav));

  bindPanels();
}
