'use strict';
/* 名词卡上的「四问复述」——把已有后端 /api/learn/recite 接回页面（2026-12-07）。
   只做三件事：收四问答案、POST 一次、把四维分与最关键缺口渲染出来。
   不新增状态：历史记录仍由服务端 learn_recite 表维护。 */
(function () {
  var LBL = [['accuracy', '准确性'], ['structure', '结构'], ['terms', '术语'], ['transfer', '迁移']];

  function node(tag, cls, text) {
    var el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    return el;
  }

  function render(box, j) {
    var out = box.querySelector('.rq-out');
    if (!out) return;
    out.innerHTML = '';
    out.hidden = false;

    var scores = j.scores || {};
    var checks = (j.checks && j.checks.length) ? j.checks : LBL.map(function (k) {
      return { name: k[1], got: scores[k[0]], need: '', passed: scores[k[0]] >= 1 };
    });
    var row = node('div', 'rq-scores');
    checks.forEach(function (c) {
      var got = (c.got == null) ? '' : String(c.got);
      row.appendChild(node('span', 'rq-sc ' + (c.passed ? 'pass' : 'fail'),
        c.name + ' ' + got + (c.need ? ' / 需 ' + c.need : '')));
    });
    out.appendChild(row);

    out.appendChild(node('p', 'rq-gap', j.mastered ? '结果：四项都过，没有关键缺口。'
      : '最关键的一处缺口：' + (j.criticalGap || j.gap || '—')));
    if (j.feedback) out.appendChild(node('p', 'rq-fb', j.feedback));
    if (j.nextQuestion) out.appendChild(node('p', 'rq-next', '下一次复习问题：' + j.nextQuestion));

    var foot = node('div', 'rq-verdict');
    foot.appendChild(node('span', 'badge ' + (j.mastered ? 'ok' : 'warn'), j.verdict || (j.mastered ? '已掌握' : '未掌握')));
    out.appendChild(foot);

    if (j.canonical) {
      var d = document.createElement('details');
      d.className = 'rq-canon';
      var s = document.createElement('summary');
      s.textContent = '对照标准表述';
      var pre = document.createElement('pre');
      pre.textContent = j.canonical;
      d.appendChild(s);
      d.appendChild(pre);
      out.appendChild(d);
    }
  }

  function fail(out, msg) {
    if (!out) return;
    out.hidden = false;
    out.innerHTML = '';
    out.appendChild(node('p', 'rq-err', msg));
  }

  document.addEventListener('click', function (e) {
    var btn = e.target.closest ? e.target.closest('[data-rec-go]') : null;
    if (!btn) return;
    e.preventDefault();
    var box = btn.closest('.recite-inline');
    if (!box) return;
    var tid = box.getAttribute('data-term');
    var answers = {};
    var filled = 0;
    box.querySelectorAll('textarea[data-rq]').forEach(function (t) {
      var v = (t.value || '').trim();
      answers[t.getAttribute('data-rq')] = v;
      if (v) filled++;
    });
    var out = box.querySelector('.rq-out');
    if (!filled) {
      fail(out, '至少写第 1 问「它解决什么问题」一句，再提交。');
      return;
    }
    btn.disabled = true;
    var old = btn.textContent;
    btn.textContent = '评分中…';
    fetch('/api/learn/recite', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ term_id: tid, answers: answers })
    }).then(function (r) {
      return r.json().then(function (j) { return { ok: r.ok, j: j }; });
    }).then(function (res) {
      btn.disabled = false;
      btn.textContent = old;
      if (!res.ok) {
        fail(out, (res.j && (res.j.detail || res.j.message)) || '提交失败，请刷新后重试');
        return;
      }
      render(box, res.j);
    }).catch(function (err) {
      btn.disabled = false;
      btn.textContent = old;
      fail(out, '连不上本地服务：' + err.message + '（请确认 启动.bat 还在跑）');
    });
  });
})();
