'use strict';
/* 实验五 · 挠度对比的结果渲染与导出：逐级对照表、测头与选列明细、两张曲线、导出 Excel。
   表单与计算在 app-bridge.js；这里只管把后端返回的结果画出来。 */
(function () {
  var I = window.HDINT;
  var esc = I.esc;
  var ROLE = { center: '中心列', left: '左邻列', right: '右邻列' };

  function A(v) { return esc(v == null ? '' : String(v)); }
  function f(v, d) { return (v === null || v === undefined || v === '' || isNaN(v)) ? '—' : Number(v).toFixed(d); }
  function errText(j, status) {
    var d = j && j.detail;
    if (typeof d === 'string' && d) return d;
    if (d && d.error) return d.error;
    return '请求失败（HTTP ' + status + '）';
  }
  function missText(arr) {
    return (arr || []).map(function (m) { return m === 'left' ? '左邻列' : '右邻列'; }).join('、');
  }
  function badge(r) {
    if (!r.ok) {
      var t = !r.use ? '没用' : (r.status === 'probe_failed' ? '测头未识别' : (r.status === 'no_corner_above' ? '无上方角点' : '没算成'));
      return '<span class="badge muted" title="' + A(r.why) + '">' + t + '</span>';
    }
    var pick = r.column_pick || {};
    if (pick.missing && pick.missing.length) {
      return '<span class="badge warn" title="' + A(r.why) + '">缺' + missText(pick.missing) + '</span>';
    }
    return '<span class="badge ok">正常</span>';
  }

  function detailRows(rows) {
    return rows.map(function (r) {
      var pr = r.probe || {}, pick = r.column_pick || {};
      if (!pr.ok) {
        return '<tr><td>' + r.no + '</td><td colspan="11" class="dim small">' + esc(r.why || '测头没认出来') + '</td></tr>';
      }
      var cxy = pr.center[0].toFixed(1) + ', ' + pr.center[1].toFixed(1);
      var bb = (pr.bbox || []).join(', ');
      if (!pick.ok) {
        return '<tr><td>' + r.no + '</td><td class="mono" style="white-space:nowrap">' + cxy + '</td><td class="mono" style="white-space:nowrap">' + bb + '</td>'
          + '<td colspan="9" class="dim small">' + esc(r.why || '测头上方没有可用内角点') + '</td></tr>';
      }
      var cols = r.columns || [];
      var info = '<td rowspan="' + cols.length + '">' + r.no + '</td>'
        + '<td rowspan="' + cols.length + '" class="mono" style="white-space:nowrap">' + cxy + '</td>'
        + '<td rowspan="' + cols.length + '" class="mono small" style="white-space:nowrap">' + bb + '</td>'
        + '<td rowspan="' + cols.length + '" style="white-space:nowrap">第' + pick.center_col_no + '列</td>'
        + '<td rowspan="' + cols.length + '" style="white-space:nowrap">' + (pick.selected_col_no || []).map(function (c) { return '第' + c + '列'; }).join('、') + '</td>'
        + '<td rowspan="' + cols.length + '" style="white-space:nowrap">' + ((pick.missing || []).length ? missText(pick.missing) : '无') + '</td>';
      return cols.map(function (c, i) {
        var pts = (c.corners_px || []).map(function (p) { return p[0].toFixed(1) + ',' + p[1].toFixed(1); }).join('  ');
        return '<tr>' + (i === 0 ? info : '')
          + '<td style="white-space:nowrap">' + (ROLE[c.role] || A(c.role)) + '</td>'
          + '<td class="num mono" style="white-space:nowrap">' + c.mean_u.toFixed(1) + ', ' + c.mean_v.toFixed(1) + '</td>'
          + '<td class="mono" style="font-size:11.5px;line-height:1.8;min-width:340px;word-break:break-all">' + pts + '</td>'
          + '<td class="num">' + f(c.distance_px, 1) + '</td>'
          + '<td class="num">' + f(c.weight, 4) + '</td>'
          + '<td class="num">' + f(c.down_mm, 3) + '</td></tr>';
      }).join('');
    }).join('');
  }
  function show(box, res, opts) {
    opts = opts || {};
    var step = opts.step || 2;
    var out = box.querySelector('[data-b="out"]');
    var s = res.summary || {}, rows = res.stages || [];
    var trs = rows.map(function (r) {
      var load = (r.load === null || r.load === undefined) ? '—' : esc(String(r.load));
      return '<tr' + (r.use ? '' : ' style="opacity:.5"') + '><td>' + r.no + '</td><td class="mono">' + esc(r.pair) + '</td><td>' + esc(r.phase_label) + '</td>'
        + '<td class="num">' + load + '</td>'
        + '<td class="num">' + f(r.cam_down_mm, 3) + '</td>'
        + '<td class="num">' + f(r.dial_mm, step) + '</td>'
        + '<td class="num">' + f(r.dial_disp_mm, 3) + '</td>'
        + '<td class="num">' + f(r.diff_mm, 3) + '</td>'
        + '<td class="num">' + (r.rel_pct === null || r.rel_pct === undefined ? '—' : f(r.rel_pct, 2) + '%') + '</td>'
        + '<td>' + badge(r) + '</td></tr>';
    }).join('');
    var bits = ['0 点：' + esc(res.reference.pair), '参与对比 ' + s.n_compared + ' 级', '相机最大挠度 ' + f(s.max_cam_down_mm, 3) + ' mm'];
    if (res.intrinsics_note) bits.push('内参：' + esc(res.intrinsics_note));
    if (s.n_compared > 0) {
      bits.push('最大绝对差值 ' + f(s.max_abs_diff_mm, 3) + ' mm');
      bits.push('差值均方根 ' + f(s.rms_diff_mm, 3) + ' mm');
      bits.push('最大相对误差 ' + f(s.max_rel_pct, 2) + '%');
    } else {
      bits.push('表读数没填齐或只用了 0 点那一级，还没算出差值');
    }
    if (s.n_failed) bits.push('<span style="color:#b45309">' + s.n_failed + ' 级没算成（鼠标停在状态上看原因）</span>');
    if (s.n_missing_neighbor) bits.push('<span style="color:#b45309">' + s.n_missing_neighbor + ' 级缺邻列（只用实际存在的列重新归一化）</span>');
    var note = res.extrinsic_note ? '<p class="tiny" style="margin:0 0 8px;color:#b45309">' + esc(res.extrinsic_note) + '</p>' : '';
    out.innerHTML = '<div class="sec-t"><h2>逐级对照</h2></div>'
      + '<div class="card"><div class="card-b">' + note + '<p class="tiny" style="margin:0 0 8px">' + bits.join(' · ') + '</p>'
      + '<div class="tbl-wrap"><table class="tbl"><thead><tr><th>级</th><th>照片</th><th>阶段</th><th class="num">荷载</th>'
      + '<th class="num">相机挠度 (mm)</th><th class="num">表读数 (mm)</th><th class="num">表位移 (mm)</th><th class="num">差值 (mm)</th>'
      + '<th class="num">相对误差</th><th>状态</th></tr></thead><tbody>' + trs + '</tbody></table></div>'
      + '<p class="tiny muted" style="margin:8px 0 0">相机挠度 = 测头附近三列内角点竖向位移的平方反比加权平均（非线性；向下为正）；差值 = 相机挠度 − 表位移；相对误差 = |差值| ÷ |表位移| × 100%。</p>'
      + '</div></div>'
      + '<div class="sec-t"><h2>测头位置与选列明细</h2></div>'
      + '<div class="card"><div class="card-b"><div class="tbl-wrap"><table class="tbl"><thead><tr>'
      + '<th>级</th><th>测头中心 (px)</th><th>测头外接框 (px)</th><th>中心列</th><th>所选列</th><th>缺列</th>'
      + '<th style="white-space:nowrap">列</th><th class="num" style="white-space:nowrap">该列角点均值 u, v</th><th style="white-space:nowrap">该列全部角点坐标 px</th><th class="num" style="white-space:nowrap">到测头水平距离 px</th>'
      + '<th class="num" style="white-space:nowrap">权重</th><th class="num" style="white-space:nowrap">该列竖向位移 mm</th></tr></thead><tbody>'
      + detailRows(rows) + '</tbody></table></div>'
      + '<p class="tiny muted" style="margin:8px 0 0">测头中心 = 探杆高亮反光区的像素质心；中心列 = 从测头中心沿垂直向上最近的内角点所在列；'
      + '权重 w = (1/d²) ÷ Σ(1/d²)，d 是该列平均横坐标到测头中心横坐标的水平距离：平方反比（非线性），越近越重；缺邻列时只用实际存在的列重新归一化。</p>'
      + '</div></div>'
      + '<div class="sec-t"><h2>曲线</h2></div>'
      + '<div class="card"><div class="card-b">'
      + '<canvas data-b="c1" style="width:100%;height:240px;display:block"></canvas>'
      + '<p class="tiny muted" style="margin:4px 0 10px">横轴 = 上表的级序。蓝线：相机换算挠度（加权）；橙线：表位移（mm）。</p>'
      + '<canvas data-b="c2" style="width:100%;height:170px;display:block"></canvas>'
      + '<p class="tiny muted" style="margin:4px 0 0">每一级的差值（相机挠度 − 表位移，mm）。柱子在 0 线上方 = 相机比表大，下方 = 相机比表小。</p>'
      + '</div></div>';
    window.BRIDGECHART.all(out, res);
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
        msg.textContent = '已导出 Excel。';
      })
      .catch(function (e) { msg.textContent = '导出失败：' + (e.message || e); });
  }

  window.BRIDGERESULT = { show: show, exportXls: exportXls, errText: errText };
})();
