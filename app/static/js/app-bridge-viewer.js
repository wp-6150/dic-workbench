'use strict';
/* 实验五 · 标注图单图查看器：编号气泡、上一级 / 下一级、图上方信息条、单图舞台与灯箱。
   只负责「一次显示一张图」这一块；逐级对照表、明细表与曲线在 app-bridge-result.js。 */
(function () {
  var esc = window.HDINT.esc;
  var S = null, lbEl = null;
  var LEGEND = [
    ['roi', '红椭圆', '测头 ROI（探杆灰度模板匹配到的位置，抗亮度变化）'],
    ['plumb', '蓝色虚线', '测头中线（过测头中心的垂线，u = 模板中心横坐标）'],
    ['grid', '绿色线', '棋盘格行 / 列网格线'],
    ['cross', '青色十字', '测头中线与各行网格线的交点 I1~In（从上到下）'],
    ['pt', '彩色圆点', '最下面一行的已知点 P1~Pn（画面从左到右）'],
    ['star', '黄色星', '待求点（中线与最下面一行网格线的交点，x 从 P1 沿行量起，单位 mm）'],
    ['ring', '橙色圈', 'LOESS 局部二次用到的最近 4 个已知点']
  ];

  function A(v) { return esc(v == null ? '' : String(v)); }
  function f(v, d) { return (v === null || v === undefined || v === '' || isNaN(v)) ? '—' : Number(v).toFixed(d); }
  function hasShot(r) { return !!(r && r.annot && r.annot.ok && r.annot.png); }
  function badge(r) {
    if (!r.ok) {
      var t = !r.use ? '没用' : (r.status === 'probe_failed' ? '测头未识别' : '没算成');
      return '<span class="badge muted br-badge" title="' + A(r.why) + '">' + t + '</span>';
    }
    if (r.status === 'ok_extrapolated' || (r.target && r.target.extrap)) {
      return '<span class="badge warn br-badge" title="' + A(r.why) + '">外推</span>';
    }
    return '<span class="badge ok br-badge">正常</span>';
  }

  /* ---- 灯箱：保留原有交互（点图切整幅 / 局部，点空白或 Esc 关闭） ---- */
  function lightbox() {
    lbEl = lbEl || document.getElementById('bridge-lb');
    if (lbEl) return lbEl;
    lbEl = document.createElement('div');
    lbEl.id = 'bridge-lb';
    lbEl.style.display = 'none';
    lbEl.innerHTML = '<img alt=""><div class="br-lb-cap"></div>';
    document.body.appendChild(lbEl);
    document.addEventListener('keydown', function (ev) { if (ev.key === 'Escape') lbEl.style.display = 'none'; });
    return lbEl;
  }
  function openLightbox(src, zoom, cap) {
    var lb = lightbox(), im = lb.querySelector('img'), cp = lb.querySelector('.br-lb-cap');
    lb._ann = src; lb._zoom = zoom || ''; lb._isZoom = false;
    im.src = src;
    cp.textContent = (cap || '') + (zoom ? '　（点图片切换 整幅 / 局部放大；点空白处关闭）' : '　（点空白处关闭）');
    im.onclick = function (ev) {
      if (lb._zoom) { lb._isZoom = !lb._isZoom; im.src = lb._isZoom ? lb._zoom : lb._ann; ev.stopPropagation(); }
    };
    lb.onclick = function (ev) { if (ev.target === lb || ev.target === cp) lb.style.display = 'none'; };
    lb.style.display = 'flex';
  }
  function annotCap(r) {
    var a = r.annot || {}, t = a.target || {}, c = (r.probe && r.probe.center) || [0, 0];
    var cap = '第 ' + r.no + ' 级 · ' + r.pair + ' · 测头中线 u = ' + f(c[0], 1) + ' px';
    if (t.x_mm !== undefined && t.x_mm !== null) cap += ' · 待求点 x = ' + f(t.x_mm, 2) + ' mm（中线与 ' + (t.id || '') + ' 交点）';
    if (r.cam_down_mm !== null && r.cam_down_mm !== undefined) cap += ' · 相机挠度 ' + f(r.cam_down_mm, 3) + ' mm · 转角 ' + f(r.cam_theta_deg, 3) + '°';
    return cap;
  }

  /* ---- 外壳 ---- */
  function pillsHtml(rows) {
    return rows.map(function (r, i) {
      var off = hasShot(r) ? '' : ' off';
      var tip = hasShot(r) ? '看第 ' + r.no + ' 级标注图' : '第 ' + r.no + ' 级没有标注图：' + (r.why || '测头没认出来');
      return '<button type="button" class="br-pill' + off + '" data-idx="' + i + '" aria-pressed="false" title="' + A(tip) + '">'
        + '<span>第' + r.no + '级</span><i class="dot" aria-hidden="true"></i></button>';
    }).join('');
  }
  function legendHtml() {
    return LEGEND.map(function (x) {
      return '<div class="br-leg"><span class="sw" aria-hidden="true"><i class="sw-' + x[0] + '"></i></span>'
        + '<span><b>' + x[1] + '</b> · ' + x[2] + '</span></div>';
    }).join('');
  }
  function shellHtml(rows) {
    return '<div class="br-viewer">'
      + '<div class="br-pills" role="group" aria-label="选择要看的级">' + pillsHtml(rows) + '</div>'
      + '<div class="br-viewgrid">'
      + '<div class="br-stagecol">'
      + '<div class="br-viewhead" data-b="v-head"></div>'
      + '<div class="br-stage" data-b="v-stage"></div>'
      + '<div class="br-vnav">'
      + '<button type="button" class="btn sm" data-b="v-prev">‹ 上一级</button>'
      + '<span class="br-vcount mono" data-b="v-count"></span>'
      + '<button type="button" class="btn sm" data-b="v-next">下一级 ›</button>'
      + '<span class="spacer"></span><span class="br-vhint">点图放大</span>'
      + '</div></div>'
      + '<aside class="br-side">'
      + '<div class="br-now" data-b="v-now"></div>'
      + '<div class="br-nowline" data-b="v-line"></div>'
      + '<div class="br-sideblock" data-b="v-probe"></div>'
      + '<div class="br-sideblock"><div class="br-block-t"><b>图上标注</b><span>颜色与标注图一一对应</span></div>'
      + '<div class="br-legs">' + legendHtml() + '</div></div>'
      + '</aside></div></div>';
  }

  /* ---- 单级渲染 ---- */
  function headHtml(r) {
    var top = '<div class="br-vh-top"><span class="br-vh-no">第 ' + r.no + ' 级</span>'
      + '<span class="br-vh-pair mono">' + A(r.pair) + '</span>'
      + '<span class="br-vh-phase">' + A(r.phase_label || '—') + '</span>'
      + '<span class="spacer"></span>' + badge(r) + '</div>';
    if (!hasShot(r)) {
      return top + '<div class="br-vh-vals"><span class="br-kv"><i>标注图</i><b>未生成</b></span></div>';
    }
    var t = r.annot.target || {};
    var vals = '<div class="br-vh-vals">';
    if (t.x_mm !== undefined && t.x_mm !== null) {
      vals += '<span class="br-kv"><i>待求点 x</i><b class="mono">' + f(t.x_mm, 2) + '</b><em>mm</em></span>';
    }
    if (t.id) vals += '<span class="br-kv"><i>交点</i><b class="mono">' + A(t.id) + '</b></span>';
    vals += '<span class="br-kv"><i>相机挠度</i><b class="mono">' + f(r.cam_down_mm, 3) + '</b><em>mm</em></span>';
    vals += '<span class="br-kv"><i>转角 θ</i><b class="mono">' + f(r.cam_theta_deg, 3) + '</b><em>°</em></span></div>';
    return top + vals;
  }
  function stageHtml(r) {
    if (!hasShot(r)) {
      return '<div class="br-missing"><div class="br-missing-ic" aria-hidden="true">!</div>'
        + '<b>第 ' + r.no + ' 级没有标注图</b><span>' + esc(r.why || '这一级的测头没有识别出来，标注图未生成。') + '</span></div>';
    }
    return '<button type="button" class="br-shotbtn" data-b="v-open" title="点击放大（可切换整幅 / 局部）" aria-label="放大第 ' + r.no + ' 级标注图">'
      + '<img class="br-shot" src="' + r.annot.png + '" alt="第 ' + r.no + ' 级 ' + A(r.pair) + ' 标注图"></button>';
  }
  function metricHtml(k, v, unit, off) {
    var u = (unit && v !== '—') ? '<small>' + unit + '</small>' : '';
    return '<div class="br-metric' + (off ? ' is-off' : '') + '"><div class="k">' + k + '</div><div class="v">' + v + u + '</div></div>';
  }
  function probeHtml(r) {
    var pr = r.probe || {}, t = r.target || {}, it = r.interp || {};
    var title = '<div class="br-block-t"><b>本级测头与待求点</b><span>与插值明细同源</span></div>';
    if (!pr.ok) {
      return title + '<div class="br-kvlist"><div class="br-kvcell br-kvwide"><span class="k">测头</span>'
        + '<span class="v br-kvwhy">' + esc(r.why || '测头没认出来') + '</span></div></div>';
    }
    var c = pr.center || [0, 0];
    var cells = '<div class="br-kvcell"><span class="k">测头中线 u</span><span class="v mono">' + f(c[0], 1) + '<em>px</em></span></div>'
      + '<div class="br-kvcell"><span class="k">模板相似度</span><span class="v mono">' + f(pr.score, 3) + '</span></div>';
    if (!r.ok || !r.target) {
      cells += '<div class="br-kvcell br-kvwide"><span class="k">待求点</span><span class="v br-kvwhy">' + esc(r.why || '没算成') + '</span></div>';
    } else {
      cells += '<div class="br-kvcell"><span class="k">待求点 x</span><span class="v mono">' + f(t.s_mm, 3) + '<em>mm</em></span></div>'
        + '<div class="br-kvcell"><span class="k">交点</span><span class="v">' + (t.extrap ? '外推' : '点列内') + '</span></div>'
        + '<div class="br-kvcell"><span class="k">LOESS 所用点</span><span class="v mono">' + A(it.points || '—') + '</span></div>'
        + '<div class="br-kvcell"><span class="k">带宽 h</span><span class="v mono">' + f(it.h_mm, 2) + '<em>mm</em></span></div>';
    }
    return title + '<div class="br-kvlist">' + cells + '</div>';
  }
  function render() {
    var rows = S.rows, r = rows[S.idx], host = S.host;
    Array.prototype.forEach.call(host.querySelectorAll('.br-pill'), function (b) {
      var on = Number(b.getAttribute('data-idx')) === S.idx;
      b.classList.toggle('on', on); b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    host.querySelector('[data-b="v-head"]').innerHTML = headHtml(r);
    host.querySelector('[data-b="v-stage"]').innerHTML = stageHtml(r);
    host.querySelector('[data-b="v-count"]').textContent = '第 ' + (S.idx + 1) + ' / ' + rows.length + ' 级';
    host.querySelector('[data-b="v-prev"]').disabled = S.idx <= 0;
    host.querySelector('[data-b="v-next"]').disabled = S.idx >= rows.length - 1;
    var ok = !!r.ok;
    host.querySelector('[data-b="v-now"]').innerHTML = ok
      ? metricHtml('相机挠度', f(r.cam_down_mm, 3), 'mm', false)
        + metricHtml('表位移', f(r.dial_disp_mm, 3), 'mm', false)
        + metricHtml('差值', f(r.diff_mm, 3), 'mm', false)
        + metricHtml('相对误差', r.rel_pct === null || r.rel_pct === undefined ? '—' : f(r.rel_pct, 2), '%', false)
      : metricHtml('相机挠度', '—', 'mm', true) + metricHtml('表位移', f(r.dial_disp_mm, 3), 'mm', true)
        + metricHtml('差值', '—', 'mm', true) + metricHtml('相对误差', '—', '%', true);
    var line;
    if (r.pair === S.refPair) line = '0 点（空载）：只作零点，不参与差值统计。';
    else if (!r.use) line = '这一级未勾选「用」，不参与对比。';
    else if (!r.ok) line = '未参与对比：这一级没算成，原因见左侧。';
    else line = '参与对比：差值 = 相机挠度 − 表位移。';
    host.querySelector('[data-b="v-line"]').innerHTML = '<span>' + esc(line) + '</span><span class="spacer"></span><span>点表格行也可切换级</span>';
    host.querySelector('[data-b="v-probe"]').innerHTML = probeHtml(r);
    if (S.onChange) S.onChange(S.idx);
  }
  function select(i) {
    if (!S || !S.rows.length) return;
    i = Math.max(0, Math.min(S.rows.length - 1, Number(i) || 0));
    S.idx = i; render();
  }
  function bind(host) {
    host.onclick = function (ev) {
      var t = ev.target;
      if (!t || !t.closest) return;
      var pill = t.closest('.br-pill');
      if (pill) { select(Number(pill.getAttribute('data-idx'))); return; }
      if (t.closest('[data-b="v-prev"]')) { select(S.idx - 1); return; }
      if (t.closest('[data-b="v-next"]')) { select(S.idx + 1); return; }
      if (t.closest('[data-b="v-open"]')) {
        var r = S.rows[S.idx];
        if (hasShot(r)) openLightbox(r.annot.png, r.annot.zoom || '', annotCap(r));
      }
    };
  }
  function mount(host, rows, opts) {
    opts = opts || {};
    rows = rows || [];
    S = { host: host, rows: rows, idx: 0, refPair: opts.refPair || '', onChange: opts.onChange || null };
    for (var i = 0; i < rows.length; i++) if (hasShot(rows[i])) { S.idx = i; break; }
    host.innerHTML = shellHtml(rows);
    bind(host);
    render();
    return { select: select, current: function () { return { idx: S.idx, row: S.rows[S.idx] }; } };
  }

  window.BRIDGEVIEW = { mount: mount, badge: badge, hasShot: hasShot };
})();
