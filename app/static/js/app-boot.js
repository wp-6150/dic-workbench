'use strict';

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
}
document.addEventListener('DOMContentLoaded', boot);
