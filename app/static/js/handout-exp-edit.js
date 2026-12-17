'use strict';
/* 实验页「数据摘要 / 结论报告」的在线编辑与保存（拆出本片，保证单个文件不超过 20 KB）。 */
(function () {
  'use strict';
  var I = window.HDINT;
  var $ = I.$, esc = I.esc;

  function reportInner(html) {
    var s = String(html || '').trim();
    var m = /^<div class="exp-report">([\s\S]*)<\/div>\s*$/.exec(s);
    return m ? m[1] : s;
  }

  function fallbackContent(expId, meta) {
    return fetch('/static/report/' + meta.report, { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.text() : ''; })
      .catch(function () { return ''; })
      .then(function (t) {
        return { summary: '<p>' + esc(meta.summary) + '</p>', summaryCustom: false,
                 report: t, reportCustom: false, api: false };
      });
  }

  function fetchContent(expId, meta) {
    return fetch('/api/experiment/' + expId + '/content', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (d && d.ok) {
          return { summary: d.summary || '', summaryCustom: !!d.summary_custom,
                   report: d.report || '', reportCustom: !!d.report_custom, api: true };
        }
        return fallbackContent(expId, meta);
      })
      .catch(function () { return fallbackContent(expId, meta); });
  }

  function wireContentEditors(expId, meta, content, host) {
    function toastErr(d) {
      var detail = d && d.detail;
      var msg = (detail && (detail.error || detail)) || '没保存上';
      window.toast && window.toast(String(msg), 'err');
    }
    function setup(part, label, boxId, editId, cancelId, resetId, isCustom) {
      var root = $('#' + boxId, host);
      var btnE = $('#' + editId, host), btnC = $('#' + cancelId, host), btnR = $('#' + resetId, host);
      if (!root || !btnE) return;
      var editing = false, original = '';
      if (btnR) btnR.disabled = !isCustom;
      btnE.addEventListener('click', function () {
        if (!editing) {
          original = root.innerHTML;
          root.setAttribute('contenteditable', 'true');
          root.classList.add('exp-editing');
          root.focus();
          editing = true;
          btnE.textContent = '保存' + label;
          if (btnC) btnC.hidden = false;
          return;
        }
        var html = root.innerHTML.trim();
        if (!html) { window.toast && window.toast(label + '不能为空', 'err'); return; }
        btnE.disabled = true;
        var body = {};
        body[part] = html;
        fetch('/api/experiment/' + expId + '/content', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        })
          .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
          .then(function (res) {
            btnE.disabled = false;
            if (!res.ok) { toastErr(res.d); return; }
            root.removeAttribute('contenteditable');
            root.classList.remove('exp-editing');
            editing = false;
            btnE.textContent = '编辑' + label;
            if (btnC) btnC.hidden = true;
            if (btnR) btnR.disabled = false;
            if (part === 'report') content.reportCustom = true; else content.summaryCustom = true;
            window.toast && window.toast(label + '已保存', 'ok');
          })
          .catch(function (e) { btnE.disabled = false; window.toast && window.toast('保存请求没送到：' + e, 'err'); });
      });
      if (btnC) btnC.addEventListener('click', function () {
        if (!editing) return;
        root.innerHTML = original;
        root.removeAttribute('contenteditable');
        root.classList.remove('exp-editing');
        editing = false;
        btnE.textContent = '编辑' + label;
        btnC.hidden = true;
      });
      if (btnR) btnR.addEventListener('click', function () {
        if (!window.confirm('恢复默认' + label + '？你改过的内容会被删掉，默认稿重新载入。')) return;
        fetch('/api/experiment/' + expId + '/content/' + part, { method: 'DELETE' })
          .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
          .then(function (res) {
            if (!res.ok) { toastErr(res.d); return; }
            return fetchContent(expId, meta).then(function (c) {
              if (part === 'report') { root.innerHTML = reportInner(c.report || ''); content.reportCustom = false; }
              else { root.innerHTML = c.summary || ''; content.summaryCustom = false; }
              btnR.disabled = true;
              window.toast && window.toast('已恢复默认' + label, 'ok');
            });
          })
          .catch(function (e) { window.toast && window.toast('恢复默认请求没送到：' + e, 'err'); });
      });
    }
    setup('summary', '摘要', 'summary-body-' + expId, 'summary-edit-' + expId, 'summary-cancel-' + expId, 'summary-reset-' + expId, content && content.summaryCustom);
    setup('report', '结论', 'report-body-' + expId, 'report-edit-' + expId, 'report-cancel-' + expId, 'report-reset-' + expId, content && content.reportCustom);
  }

  Object.assign(I, { reportInner: reportInner, fetchContent: fetchContent, wireContentEditors: wireContentEditors });
})();
