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
  /* 标注图：每级一张左相机照片的裁剪，画了测头 ROI、垂线、网格线、交点 I1~In、P1~Pn、所求点 x。点图放大；放大后点图在整幅/局部之间切换。 */
  var lbEl = null;
  function lightbox() {
    lbEl = lbEl || document.getElementById('bridge-lb');
    if (lbEl) return lbEl;
    lbEl = document.createElement('div');
    lbEl.id = 'bridge-lb';
    lbEl.style.cssText = 'display:none;position:fixed;left:0;top:0;right:0;bottom:0;z-index:9999;background:rgba(0,0,0,.85);align-items:center;justify-content:center;flex-direction:column;padding:16px;box-sizing:border-box';
    lbEl.innerHTML = '<img alt="" style="max-width:96vw;max-height:85vh;border-radius:6px;box-shadow:0 10px 40px rgba(0,0,0,.55);cursor:zoom-in">'
      + '<div style="color:#fff;font-size:13px;margin-top:10px;text-align:center;max-width:92vw;line-height:1.7;cursor:pointer"></div>';
    document.body.appendChild(lbEl);
    document.addEventListener('keydown', function (ev) { if (ev.key === 'Escape') lbEl.style.display = 'none'; });
    return lbEl;
  }
  function openLightbox(src, zoom, cap) {
    var lb = lightbox(), im = lb.querySelector('img'), cp = lb.querySelector('div');
    lb._ann = src; lb._zoom = zoom || ''; lb._isZoom = false;
    im.src = src; cp.textContent = (cap || '') + (zoom ? '　（点图片切换 整幅 / 局部放大；点空白处关闭）' : '　（点空白处关闭）');
    im.onclick = function (ev) { if (lb._zoom) { lb._isZoom = !lb._isZoom; im.src = lb._isZoom ? lb._zoom : lb._ann; ev.stopPropagation(); } };
    lb.onclick = function (ev) { if (ev.target === lb || ev.target === cp) lb.style.display = 'none'; };
    lb.style.display = 'flex';
  }
  function annotCap(r) {
    var a = r.annot || {}, t = a.target || {}, c = (r.probe && r.probe.center) || [0, 0];
    var cap = '第 ' + r.no + ' 级 · ' + r.pair + ' · 测头 (' + f(c[0], 1) + ', ' + f(c[1], 1) + ') px';
    if (t.x_mm !== undefined && t.x_mm !== null) cap += ' · 所求点 x = ' + f(t.x_mm, 2) + ' mm（垂线与 ' + (t.id || '') + ' 交点）';
    if (r.cam_down_mm !== null && r.cam_down_mm !== undefined) cap += ' · 相机挠度 ' + f(r.cam_down_mm, 3) + ' mm';
    return cap;
  }
  /* 左栏：各级标注图拼成一张总览 + 图例（右栏是两张数据表，见 show()） */
  function annotLeft(rows) {
    var items = rows.filter(function (r) { return r.annot && r.annot.ok && r.annot.png; });
    if (!items.length) return '';
    return '<div style="flex:0 1 440px;min-width:260px;max-width:100%">'
      + '<div data-b="sheetwrap" style="width:100%"><div class="empty sm">正在把各级标注图拼成一张总览…</div></div>'
      + '<div style="font-size:12px;line-height:1.65;color:var(--muted);margin:8px 0 0">每格是左相机照片的一级：红椭圆 = 测头 ROI；蓝色虚线 = 过测头中心的垂线（u = 测头中心横坐标）；'
      + '绿线 = 棋盘格行/列网格线；青十字 = 垂线与各行网格线的交点 I1~In（从上到下）；彩点 = 离测头最近那一行的内角点 P1~Pn；'
      + '黄星 = 所求点 x（垂线与该行网格线的交点，x 从 P1 沿行量起，单位 mm）；橙圈 = 参与平方反比加权的那几列角点。'
      + '<b style="color:var(--ink-2)">点任意一级的格子</b>看该级大图（再点图片可在整幅 / 局部放大间切换）。</div>'
      + '</div>';
  }
  /* 把各级的标注图拼成一张总览拼图（canvas，图注用中文）：每格 = 该级标注图 + 级号/照片/阶段 + 所求点 x 与相机挠度 */
  function buildSheet(out, res) {
    var wrap = out.querySelector('[data-b="sheetwrap"]');
    if (!wrap) return;
    var stages = (res.stages || []).filter(function (r) { return r.annot && r.annot.ok && r.annot.png; });
    if (!stages.length) { wrap.innerHTML = '<div class="empty sm">没有可显示的标注图</div>'; return; }
    var n = stages.length, cols = n <= 3 ? n : (n <= 4 ? 2 : 3);
    var CW = 150, GAP = 10, PAD = 12, CAPH = 46;
    var loads = stages.map(function (r) {
      return new Promise(function (resolve) {
        var im = new Image();
        im.onload = function () { resolve(im); };
        im.onerror = function () { resolve(null); };
        im.src = r.annot.png;
      });
    });
    Promise.all(loads).then(function (imgs) {
      var first = null;
      for (var k = 0; k < imgs.length; k++) if (imgs[k] && imgs[k].naturalWidth) { first = imgs[k]; break; }
      var ar = first ? first.naturalHeight / first.naturalWidth : 2.09;
      var imgH = Math.round(CW * ar), rowsN = Math.ceil(n / cols), cellH = imgH + CAPH;
      var W = PAD * 2 + cols * CW + (cols - 1) * GAP;
      var H = PAD * 2 + rowsN * cellH + (rowsN - 1) * GAP;
      var cv = document.createElement('canvas');
      cv.className = 'annot-sheet';
      cv.width = W; cv.height = H;
      cv.title = '点任意一级看该级大图';
      cv.style.cssText = 'width:100%;display:block;border-radius:8px;cursor:zoom-in;background:#14171a';
      var g = cv.getContext('2d');
      g.fillStyle = '#14171a'; g.fillRect(0, 0, W, H);
      var rects = [];
      stages.forEach(function (r, i) {
        var cx = PAD + (i % cols) * (CW + GAP), cy = PAD + Math.floor(i / cols) * (cellH + GAP);
        var im = imgs[i];
        if (im && im.naturalWidth) g.drawImage(im, cx, cy, CW, imgH);
        else { g.fillStyle = '#1d2127'; g.fillRect(cx, cy, CW, imgH); }
        g.strokeStyle = 'rgba(255,255,255,.16)'; g.lineWidth = 1; g.strokeRect(cx + 0.5, cy + 0.5, CW - 1, imgH - 1);
        g.fillStyle = '#1d2127'; g.fillRect(cx, cy + imgH, CW, CAPH);
        g.textBaseline = 'top';
        g.fillStyle = '#c6ff3d';
        g.font = '600 12px "Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif';
        g.fillText('第' + r.no + '级 · ' + r.pair + (r.phase_label ? ' · ' + r.phase_label : ''), cx + 7, cy + imgH + 7, CW - 14);
        g.fillStyle = '#e8eaed';
        g.font = '11px "Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif';
        var tt = r.annot.target || {}, t2 = '';
        if (tt.x_mm !== undefined && tt.x_mm !== null) t2 += '所求 x=' + Number(tt.x_mm).toFixed(2) + ' mm';
        if (r.cam_down_mm !== null && r.cam_down_mm !== undefined) t2 += (t2 ? ' · ' : '') + '相机 ' + Number(r.cam_down_mm).toFixed(3) + ' mm';
        g.fillText(t2, cx + 7, cy + imgH + 25, CW - 14);
        rects.push({ x: cx, y: cy, w: CW, h: cellH, i: i });
      });
      out._annotSheet = { W: W, H: H, rects: rects, stages: stages };
      wrap.innerHTML = '';
      wrap.appendChild(cv);
    });
  }

  function show(box, res, opts) {
    opts = opts || {};
    var step = opts.step || 2;
    var pane = box.closest ? box.closest('.lab-pane') : null;
    if (pane) pane.style.minWidth = '0';   /* 网格子项默认 min-width:auto 会被宽表撑出屏幕，收住它（表格自己在 .tbl-wrap 里横向滚） */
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
    var h3 = 'font-size:13px;font-weight:600;margin:12px 0 6px;color:var(--ink)';
    out.innerHTML = '<div class="sec-t"><h2>挠度对比结果（标注图 · 逐级对照 · 测头选列明细）</h2></div>'
      + '<div class="card"><div class="card-b">' + note
      + '<div style="display:flex;flex-wrap:wrap;gap:16px;align-items:flex-start">'
      + annotLeft(rows)
      + '<div style="flex:1 1 520px;min-width:0">'
      + '<h3 style="' + h3 + '">逐级对照</h3>'
      + '<p class="tiny" style="margin:0 0 8px">' + bits.join(' · ') + '</p>'
      + '<div class="tbl-wrap"><table class="tbl" style="font-size:12px;white-space:nowrap"><thead><tr><th>级</th><th>照片</th><th>阶段</th><th class="num">荷载</th>'
      + '<th class="num">相机挠度</th><th class="num">表读数</th><th class="num">表位移</th><th class="num">差值</th>'
      + '<th class="num">相对误差</th><th>状态</th></tr></thead><tbody>' + trs + '</tbody></table></div>'
      + '<p class="tiny muted" style="margin:6px 0 0">单位：相机挠度 / 表读数 / 表位移 / 差值都是 mm，相对误差是 %。相机挠度 = 测头附近三列内角点竖向位移的平方反比加权平均（非线性；向下为正）；差值 = 相机挠度 − 表位移；相对误差 = |差值| ÷ |表位移| × 100%。</p>'
      + '<h3 style="' + h3 + '">测头位置与选列明细</h3>'
      + '<div class="tbl-wrap" style="max-height:460px;overflow:auto"><table class="tbl"><thead><tr>'
      + '<th>级</th><th>测头中心 (px)</th><th>测头外接框 (px)</th><th>中心列</th><th>所选列</th><th>缺列</th>'
      + '<th style="white-space:nowrap">列</th><th class="num" style="white-space:nowrap">该列角点均值 u, v</th><th style="white-space:nowrap">该列全部角点坐标 px</th><th class="num" style="white-space:nowrap">到测头水平距离 px</th>'
      + '<th class="num" style="white-space:nowrap">权重</th><th class="num" style="white-space:nowrap">该列竖向位移 mm</th></tr></thead><tbody>'
      + detailRows(rows) + '</tbody></table></div>'
      + '<p class="tiny muted" style="margin:6px 0 0">测头中心 = 探杆高亮反光区的像素质心；中心列 = 从测头中心沿垂直向上最近的内角点所在列；'
      + '权重 w = (1/d²) ÷ Σ(1/d²)，d 是该列平均横坐标到测头中心横坐标的水平距离：平方反比（非线性），越近越重；缺邻列时只用实际存在的列重新归一化。</p>'
      + '</div></div>'
      + '</div></div>'
      + '<div class="sec-t"><h2>曲线</h2></div>'
      + '<div class="card"><div class="card-b">'
      + '<canvas data-b="c1" style="width:100%;height:240px;display:block"></canvas>'
      + '<p class="tiny muted" style="margin:4px 0 10px">横轴 = 上表的级序。蓝线：相机换算挠度（加权）；橙线：表位移（mm）。</p>'
      + '<canvas data-b="c2" style="width:100%;height:170px;display:block"></canvas>'
      + '<p class="tiny muted" style="margin:4px 0 0">每一级的差值（相机挠度 − 表位移，mm）。柱子在 0 线上方 = 相机比表大，下方 = 相机比表小。</p>'
      + '</div></div>';
    out._annotSheet = null;
    out.onclick = function (ev) {
      var cv = ev.target && ev.target.closest ? ev.target.closest('canvas.annot-sheet') : null;
      var sh = out._annotSheet;
      if (!cv || !sh) return;
      var r = cv.getBoundingClientRect();
      if (!r.width || !r.height) return;
      var sx = (ev.clientX - r.left) * sh.W / r.width, sy = (ev.clientY - r.top) * sh.H / r.height;
      for (var i = 0; i < sh.rects.length; i++) {
        var c = sh.rects[i];
        if (sx >= c.x && sx <= c.x + c.w && sy >= c.y && sy <= c.y + c.h) {
          var st = sh.stages[c.i];
          openLightbox(st.annot.png, st.annot.zoom || '', annotCap(st));
          return;
        }
      }
    };
    buildSheet(out, res);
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
