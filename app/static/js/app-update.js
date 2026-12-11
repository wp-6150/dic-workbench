/* ==========================================================================
   app-update.js —— 侧栏「检测更新」：版本、下载进度、替换
   后端四条接口在 app/api_update.py。只在点按钮时联网；关弹层必须停掉进度轮询，
   否则盖上以后还在每 0.7 秒问一次进度。
   ========================================================================== */
'use strict';

(function () {
  var POLL_MS = 700;
  var poll = null;        /* setInterval 的 id：关弹层 / 到 ready / 开始替换都要清掉 */
  var latest = null;      /* 最近一次 check 拿到的新版信息，「手动下载」要用 */
  var inFlight = false;   /* 上一轮进度请求没回来，就不叠第二个 */
  var phase = 'idle';     /* 主按钮按它决定下一步做什么 */

  function show(sel, on) { $(sel).classList.toggle('hide', !on); }

  /* 「2026-12-20」→「12 月 20 日」；源码形态的打包日期写的是「源码运行（不是 exe）」，认不出就原样留着 */
  function day(s) {
    var m = /^(\d{4})-(\d{1,2})-(\d{1,2})/.exec(String(s || '').trim());
    return m ? (Number(m[2]) + ' 月 ' + Number(m[3]) + ' 日') : String(s || '').trim();
  }
  function mb(n) { return (Number(n || 0) / 1048576).toFixed(1); }

  async function call(url, opt) {
    var r = await fetch(url, Object.assign({ cache: 'no-store' }, opt || {}));
    var body = null;
    try { body = await r.json(); } catch (e) { body = null; }
    if (!r.ok) {
      /* 400 的 detail 是「结论 —— 怎么办」整句，原样给用户看，别再套一层「操作失败」 */
      var d = body && body.detail;
      throw new Error(typeof d === 'string' ? d : (d ? JSON.stringify(d) : '接口返回 ' + r.status));
    }
    return body || {};
  }

  function mode(m) {
    phase = m;
    var act = $('#up-act');
    act.disabled = (m === 'checking' || m === 'downloading' || m === 'applying');
    act.textContent = {
      checking: '检测更新', noupdate: '检测更新', error: '再试一次',
      update: '立即更新', downloading: '正在下载…', ready: '立即更新', applying: '正在替换…',
    }[m] || '检测更新';
    show('#up-manual', !!(latest && latest.download) && m !== 'downloading' && m !== 'applying');
  }

  function stopPoll() { if (poll) { clearInterval(poll); poll = null; } inFlight = false; }
  function startPoll() { stopPoll(); poll = setInterval(tick, POLL_MS); }

  function bar(p) {
    var pct = Math.max(0, Math.min(100, Number(p.pct || 0)));
    $('#up-prog').style.width = pct + '%';
    $('#up-prog-t').textContent = p.total
      ? mb(p.downloaded) + ' / ' + mb(p.total) + ' MB'
      : mb(p.downloaded) + ' MB';
  }

  function fail(msg) {
    stopPoll();
    $('#up-err-t').textContent = msg;
    show('#up-err', true);
    show('#up-prog-wrap', false);
    mode('error');
  }

  function replacing() {
    /* 服务端开始替换后 1.2 秒就退出重启，再轮询只会拿到连接失败 —— 这里只留一句话 */
    stopPoll();
    show('#up-err', false);
    show('#up-prog-wrap', false);
    $('#up-done-t').textContent = '正在替换，黑窗口会自己重新打开，等 10 秒。';
    show('#up-done', true);
    mode('applying');
  }

  async function check() {
    stopPoll();
    latest = null;
    show('#up-err', false);
    show('#up-done', false);
    show('#up-notes', false);
    show('#up-prog-wrap', false);
    $('#up-latest').textContent = '';
    $('#up-cur').textContent = '正在读版本…';
    mode('checking');
    try {
      var d = await call('/api/update/check');
      var c = d.current || {};
      var build = String(c.build || '');
      $('#up-cur').textContent = '当前 v' + (c.version || '?') +
        (build ? '（' + (/^\d{4}-/.test(build) ? day(build) + '打包' : build) + '）' : '');
      if (!d.ok) { fail(d.error || '没读到更新清单'); return; }
      latest = d.latest || {};
      $('#up-latest').textContent = '仓库里最新 v' + (latest.version || '?') + '（' + day(latest.date) + '）' +
        (latest.size ? ' · 新包 ' + mb(latest.size) + ' MB' : '');
      if (latest.notes) { $('#up-notes').textContent = latest.notes; show('#up-notes', true); }
      if (!d.has_update) {
        $('#up-latest').textContent = '已经是最新版（仓库里也是 v' + (latest.version || '?') + '）';
        mode('noupdate');
        return;
      }
      mode('update');
    } catch (e) {
      fail('没连上更新接口：' + e.message);
    }
  }

  async function startDownload() {
    show('#up-err', false);
    show('#up-done', false);
    show('#up-prog-wrap', true);
    $('#up-prog').style.width = '0%';
    $('#up-prog-t').textContent = (latest && latest.size ? '0.0 / ' + mb(latest.size) + ' MB' : '0.0 MB');
    mode('downloading');
    try {
      /* started:false 只有一个原因：上一次的下载还在跑 —— 同样接着看进度 */
      await call('/api/update/download', { method: 'POST' });
      startPoll();
    } catch (e) { fail(e.message); }
  }

  async function tick() {
    if (inFlight) return;
    inFlight = true;
    try {
      var p = await call('/api/update/progress');
      inFlight = false;
      if (p.state === 'downloading') { bar(p); return; }
      if (p.state === 'idle') { fail('下载没有开始，再点一次试试'); return; }
      if (p.state === 'ready') {
        stopPoll();
        bar(p);
        $('#up-done-t').textContent = '新版已经下载好，点「立即更新」换掉现在这个程序。';
        show('#up-done', true);
        mode('ready');
        return;
      }
      if (p.state === 'applying') { replacing(); return; }
      fail(p.msg || '下载失败');
    } catch (e) {
      inFlight = false;
      fail('读不到下载进度：' + e.message);
    }
  }

  async function apply() {
    stopPoll();
    show('#up-done', false);
    mode('applying');
    try {
      await call('/api/update/apply', { method: 'POST' });
      replacing();
    } catch (e) { fail(e.message); }
  }

  function open() {
    $('#up-mask').classList.add('on');
    check();   /* 点开就算「检测更新」，不用再按一次 */
  }
  function close() {
    stopPoll();
    $('#up-mask').classList.remove('on');
  }

  $('#up-open').onclick = open;
  $('#up-close').onclick = close;
  $('#up-mask').onclick = function (e) { if (e.target === this) close(); };
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && $('#up-mask').classList.contains('on')) close();
  });
  $('#up-act').onclick = function () {
    if (phase === 'ready') { apply(); return; }
    if (phase === 'update') { startDownload(); return; }
    check();   /* 初态 / 查不到 / 已是最新 / 下载失败 —— 都回到检测 */
  };
  $('#up-manual').onclick = function () {
    if (latest && latest.download) window.open(latest.download, '_blank', 'noopener');
  };
  $('#up-act').textContent = '检测更新';
  $('#up-act').disabled = false;
})();
