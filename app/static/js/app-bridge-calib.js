'use strict';
/* 挠度对比页 · 标定来源下拉、左右内参下拉和说明文字（与轨迹追踪页同一套写法：基线/双目RMS/来源）。 */
(function () {
  function f(v, d) { return (v === null || v === undefined || v === '' || isNaN(v)) ? '—' : Number(v).toFixed(d); }
  function esc(s) { return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }
  function label(c) {
    var tag = c.sane === false ? ' · 体检不过关：' + esc(c.issues || '内参异常') : '';
    var src;
    if (c.kind === 'product' && c.intrinsics_l && c.intrinsics_r)
      src = '合成双目：左内参 ' + esc(c.intrinsics_l) + ' / 右内参 ' + esc(c.intrinsics_r) + (c.pairs_from ? ' / 外参配对 ' + esc(c.pairs_from) : '');
    else if (c.kind === 'product') src = '产物 ' + esc(c.name);
    else src = '会话 ' + esc(c.name || c.id) + '（自带双目）';
    return '基线 ' + f(c.baseline_mm, 2) + ' mm · 双目 RMS ' + f(c.rms_px, 3) + ' px ｜ ' + src + tag;
  }
  function opts(cv) {
    return (cv || []).map(function (c) { return '<option value="' + esc(c.id) + '">' + label(c) + '</option>'; }).join('');
  }
  function monoOpts(list) {
    return '<option value="">跟随标定来源</option>' + (list || []).map(function (m) {
      return '<option value="' + esc(m.id) + '">' + esc(m.id) + '（fx ' + f(m.fx, 0) + '，' + m.used + ' 张，RMS ' + f(m.rms_px, 3) + ' px）</option>';
    }).join('');
  }
  function info(c, il, ir) {
    if (!c) return '没有可用的双目标定记录：请先在数据处理页做双目标定，或用「合成双目」把左右单目内参和同瞬间的双目照片合成一份结果。';
    var t;
    if (c.kind === 'product' && c.intrinsics_l && c.intrinsics_r)
      t = '左目内参来自 ' + c.intrinsics_l + '，右目内参来自 ' + c.intrinsics_r + '，外参（转角/基线）来自 ' + (c.pairs_from || '同一次合成');
    else if (c.kind === 'product') t = '内参和外参都取自产物 ' + c.name + ' 这一份结果';
    else t = '内参和外参都取自会话 ' + (c.name || c.id) + ' 自己的标定';
    var ov = [];
    if (il) ov.push('左相机内参改用 ' + il);
    if (ir) ov.push('右相机内参改用 ' + ir);
    if (ov.length) t += '；' + ov.join('，');
    return '双目标定：' + t + '；基线 ' + f(c.baseline_mm, 2) + ' mm · RMS ' + f(c.rms_px, 3) + ' px。';
  }
  window.BRIDGECAL = { opts: opts, monoOpts: monoOpts, info: info };
})();
