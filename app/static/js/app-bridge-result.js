'use strict';
/* 实验五 · 挠度对比的结果渲染与导出：四块小节（标注图 / 逐级对照 / 测头中线·LOESS 插值 / 曲线）+ 导出 Excel。
   插值算法统一为 LOESS 局部二次（最近 4 点，tricube 权重）。
   标注图单图查看器在 app-bridge-viewer.js；曲线在 app-bridge-chart.js；表单与计算在 app-bridge.js。 */
(function () {
  var esc = window.HDINT.esc;
  function A(v) { return esc(v == null ? '' : String(v)); }
  function f(v, d) { return (v === null || v === undefined || v === '' || isNaN(v)) ? '—' : Number(v).toFixed(d); }
  function errText(j, status) {
    var d = j && j.detail;
    if (typeof d === 'string' && d) return d;
    if (d && d.error) return d.error;
    return '请求失败（HTTP ' + status + '）';
  }

  function statHtml(k, v, unit) {
    return '<div class="br-stat"><div class="k">' + k + '</div><div class="v">' + v + (unit && v !== '—' ? '<small>' + unit + '</small>' : '') + '</div></div>';
  }
  function summaryHtml(res, rows) {
    var s = res.summary || {};
    var hasCmp = (s.n_compared || 0) > 0;
    var stats = statHtml('参与对比', String(s.n_compared == null ? 0 : s.n_compared), '级')
      + statHtml('相机最大挠度', s.n_ok ? f(s.max_cam_down_mm, 3) : '—', 'mm')
      + statHtml('最大绝对差值', hasCmp ? f(s.max_abs_diff_mm, 3) : '—', 'mm')
      + statHtml('差值均方根', hasCmp ? f(s.rms_diff_mm, 3) : '—', 'mm')
      + statHtml('最大相对误差', (hasCmp && s.max_rel_pct !== null && s.max_rel_pct !== undefined) ? f(s.max_rel_pct, 2) : '—', '%');
    var bits = ['0 点：' + esc(res.reference.pair)];
    if (res.intrinsics_note) bits.push('内参：' + esc(res.intrinsics_note));
    if (res.grid_spacing_mm && res.square_mm && Math.abs(res.grid_spacing_mm / res.square_mm - 1) > 0.03) {
      bits.push('重建格长 ' + f(res.grid_spacing_mm, 2) + ' mm（标称 ' + f(res.square_mm, 1) + ' mm，测量按标定尺度）');
    }
    bits.push('参与对比 ' + (s.n_compared == null ? 0 : s.n_compared) + ' 级');
    if (hasCmp) {
      bits.push('最大绝对差值 ' + f(s.max_abs_diff_mm, 3) + ' mm');
      bits.push('差值均方根 ' + f(s.rms_diff_mm, 3) + ' mm');
      bits.push('最大相对误差 ' + f(s.max_rel_pct, 2) + '%');
    } else {
      bits.push('表读数没填齐或只用了 0 点那一级，还没算出差值');
    }
    var warns = [];
    if (s.n_failed) warns.push('<span class="br-warn-ink">' + s.n_failed + ' 级没算成（鼠标停在状态上看原因）</span>');
    if (s.n_extrapolated) warns.push('<span class="br-warn-ink">' + s.n_extrapolated + ' 级待求点在已知点列外（外推，结果要谨慎）</span>');
    var sub = bits.join(' · ') + (warns.length ? ' · ' + warns.join(' · ') : '');
    var trs = rows.map(function (r, i) {
      var load = (r.load === null || r.load === undefined) ? '—' : esc(String(r.load));
      return '<tr data-stage="' + i + '" tabindex="0" aria-label="查看第 ' + r.no + ' 级标注图"' + (r.use ? '' : ' style="opacity:.5"') + '>'
        + '<td>' + r.no + '</td><td class="mono">' + esc(r.pair) + '</td><td>' + esc(r.phase_label) + '</td>'
        + '<td class="num">' + load + '</td>'
        + '<td class="num">' + f(r.cam_down_mm, 3) + '</td>'
        + '<td class="num">' + f(r.dial_mm, 2) + '</td>'
        + '<td class="num">' + f(r.dial_disp_mm, 3) + '</td>'
        + '<td class="num">' + f(r.diff_mm, 3) + '</td>'
        + '<td class="num">' + (r.rel_pct === null || r.rel_pct === undefined ? '—' : f(r.rel_pct, 2) + '%') + '</td>'
        + '<td class="num">' + f(r.cam_theta_deg, 3) + '</td>'
        + '<td>' + window.BRIDGEVIEW.badge(r) + '</td></tr>';
    }).join('');
    return '<div class="br-stats" data-b="sumstats">' + stats + '</div>'
      + '<p class="br-subnote" data-b="sumline">' + sub + '</p>'
      + '<div class="br-tblwrap"><table class="tbl br-table br-summary-table"><thead><tr><th>级</th><th>照片</th><th>阶段</th><th class="num">荷载</th>'
      + '<th class="num">相机挠度</th><th class="num">表读数</th><th class="num">表位移</th><th class="num">差值</th>'
      + '<th class="num">相对误差</th><th class="num">转角°</th><th>状态</th></tr></thead><tbody>' + trs + '</tbody></table></div>'
      + '<p class="br-subnote" style="margin-top:var(--sp-2)">单位：相机挠度 / 表读数 / 表位移 / 差值都是 mm，转角是度，相对误差是 %。相机挠度 = 最下面一行已知点 P1..Pn 的竖向位移在待求点 x（测头中线与最下面一行网格线的交点）处做 LOESS 局部二次插值；差值 = 相机挠度 − 表位移；相对误差 = |差值| ÷ |表位移| × 100%。</p>';
  }

  function detailHtml(res, rows) {
    return '<p class="br-subnote">统一用 LOESS 局部二次插值：在待求点 x 处取最近的 ' + f(res.loess_k || 4, 0) + ' 个已知点（不足 4 点用全部），tricube 权重 w=(1−(d/h)³)³，带宽 h=' + f(res.loess_widen || 1.2, 1) + '×最远邻点距离，拟合 a·t²+b·t+c，取常数项为挠度、一次项为斜率（转角 θ = atan(斜率)）。</p>'
      + '<div class="br-tblwrap"><table class="tbl br-table" data-b="interp-table"><thead><tr>'
      + '<th>级</th><th>照片</th><th class="num">待求点 x(mm)</th><th class="num">相机挠度 LOESS(mm)</th><th class="num">转角 θ(°)</th>'
      + '<th>所用的已知点</th><th>权重</th><th class="num">带宽 h(mm)</th><th>外推</th></tr></thead><tbody>'
      + rows.map(function (r) {
          if (!r.ok) return '<tr><td>' + r.no + '</td><td class="mono">' + A(r.pair) + '</td><td colspan="7" class="br-why">' + esc(r.why || '没算成') + '</td></tr>';
          var it = r.interp || {}, t = r.target || {};
          var w = (it.weights || []).map(function (x) { return f(x, 3); }).join(' / ');
          return '<tr data-stage="' + (r.no - 1) + '" tabindex="0"><td>' + r.no + '</td><td class="mono">' + A(r.pair) + '</td>'
            + '<td class="num">' + f(t.s_mm, 3) + '</td>'
            + '<td class="num">' + f(it.value != null ? it.value : r.cam_down_mm, 4) + '</td>'
            + '<td class="num">' + f(r.cam_theta_deg, 3) + '°</td>'
            + '<td class="mono">' + A(it.points || '') + '</td>'
            + '<td class="small mono">' + A(w) + '</td>'
            + '<td class="num">' + f(it.h_mm, 2) + '</td>'
            + '<td>' + (it.extrap ? '<span class="br-warn-ink">是</span>' : '否') + '</td></tr>';
        }).join('')
      + '</tbody></table></div>'
      + '<p class="br-subnote" style="margin-top:var(--sp-2)">0 点那一级所有已知点位移都是 0，所以相机挠度为 0。相机挠度 = 待求点 x 处的 LOESS 插值；已知点 = 最下面一行内角点 P1..Pn 的竖向位移。</p>';
  }

  function show(box, res, opts) {
    opts = opts || {};
    var step = opts.step || 2;
    var pane = box.closest ? box.closest('.lab-pane') : null;
    if (pane) pane.style.minWidth = '0';
    var out = box.querySelector('[data-b="out"]');
    var rows = res.stages || [];
    var nShot = rows.filter(function (r) { return window.BRIDGEVIEW.hasShot(r); }).length;
    var note = res.extrinsic_note
      ? '<div class="br-callout" role="note"><span class="ic" aria-hidden="true">!</span><span>' + esc(res.extrinsic_note) + '</span></div>' : '';
    out.innerHTML = '<div class="br-result">'
      + '<div class="br-result-head"><h2>挠度对比结果</h2>'
      + '<span class="br-result-sub">测头中线 · 底行已知点 LOESS 插值 · 逐级对照 · 曲线</span></div>'
      + note
      + '<section class="br-card" data-b="sec-annot"><div class="br-card-h"><h3>1 · 标注图</h3>'
      + '<span class="br-card-meta">左相机照片 · 逐级标注</span><span class="spacer"></span>'
      + '<span class="br-card-meta">有标注图 ' + nShot + ' / ' + rows.length + ' 级</span></div>'
      + '<div data-b="viewer"></div></section>'
      + '<section class="br-card" data-b="sec-summary"><div class="br-card-h"><h3>2 · 逐级对照</h3>'
      + '<span class="br-card-meta">0 点：' + esc(res.reference.pair) + '</span><span class="spacer"></span>'
      + '<span class="br-card-meta">单位 mm / % · 点任意一行可切换上方标注图</span></div>'
      + '<div class="br-card-b">' + summaryHtml(res, rows) + '</div></section>'
      + '<section class="br-card" data-b="sec-detail"><div class="br-card-h"><h3>3 · 测头中线 · LOESS 插值</h3>'
      + '<span class="br-card-meta">待求点 x · 相机挠度 · 转角 θ · 所用点 · 权重 · 带宽</span><span class="spacer"></span>'
      + '<span class="br-card-meta">共 ' + rows.length + ' 级</span></div>'
      + '<div class="br-card-b">' + detailHtml(res, rows) + '</div></section>'
      + '<section class="br-card" data-b="sec-chart"><div class="br-card-h"><h3>4 · 曲线</h3>'
      + '<span class="br-card-meta">横轴：级序 1–' + rows.length + ' · 纵轴：mm</span><span class="spacer"></span>'
      + '<span class="br-card-meta">相机换算 vs 表位移</span></div>'
      + '<div class="br-card-b"><div class="br-charts">'
      + '<div class="br-chart"><div class="br-chart-head"><b>累计挠度对比</b>'
      + '<span class="br-chart-legend"><span><i class="u"></i>相机换算挠度（LOESS 局部二次）</span><span><i class="o"></i>表位移</span></span></div>'
      + '<div class="br-chartwrap"><canvas data-b="c1" aria-label="累计挠度对比曲线"></canvas></div>'
      + '<p class="br-subnote">横轴 = 上表的级序；蓝线 = 相机换算挠度（LOESS 局部二次），橙线 = 表位移（mm）。</p></div>'
      + '<div class="br-chart"><div class="br-chart-head"><b>逐级差值</b>'
      + '<span class="br-chart-legend"><span><i class="u"></i>差值为正（相机比表大）</span><span><i class="o"></i>差值为负（相机比表小）</span></span></div>'
      + '<div class="br-chartwrap"><canvas class="br-c2" data-b="c2" aria-label="逐级差值柱状图"></canvas></div>'
      + '<p class="br-subnote">每一级的差值（相机挠度 − 表位移，mm）。柱子在 0 线上方 = 相机比表大，下方 = 相机比表小。</p></div>'
      + '</div></div></section></div>';
    out._brViewer = window.BRIDGEVIEW.mount(out.querySelector('[data-b="viewer"]'), rows, {
      refPair: (res.reference && res.reference.pair) || '',
      onChange: function (i) {
        Array.prototype.forEach.call(out.querySelectorAll('tr[data-stage]'), function (tr) {
          tr.classList.toggle('on', Number(tr.getAttribute('data-stage')) === i);
        });
      }
    });
    function pickRow(ev) {
      var tr = ev.target && ev.target.closest ? ev.target.closest('tr[data-stage]') : null;
      if (!tr || !out._brViewer) return;
      out._brViewer.select(Number(tr.getAttribute('data-stage')));
    }
    out.onclick = pickRow;
    out.onkeydown = function (ev) {
      if (ev.key !== 'Enter' && ev.key !== ' ') return;
      var tr = ev.target && ev.target.closest ? ev.target.closest('tr[data-stage]') : null;
      if (!tr) return;
      ev.preventDefault(); pickRow(ev);
    };
    window.BRIDGECHART.all(out, res, { step: step });
  }

  function exportXls(box, res) {
    if (!res) return;
    var msg = box.querySelector('[data-b="msg"]');
    msg.textContent = '正在生成 Excel…';
    fetch('/api/bridge/export', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(res) })
      .then(function (r) {
        if (r.ok) return r.blob();
        return r.json().catch(function () { return {}; }).then(function (j) { throw new Error(errText(j, r.status)); });
      })
      .then(function (blob) {
        var a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = '挠度对比_' + (res.session || '') + '.xlsx';
        document.body.appendChild(a); a.click();
        setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 800);
        msg.textContent = '已导出 Excel（逐级对照 / 已知点 / 说明 三张表）。';
      })
      .catch(function (e) { msg.textContent = '导出失败：' + (e.message || e); });
  }

  window.BRIDGERESULT = { show: show, exportXls: exportXls, errText: errText };
})();
