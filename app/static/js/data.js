/* ==========================================================================
   data.js —— 与本地服务的唯一通道
   没有构建链、没有依赖，一个文件搞定。所有函数返回 Promise。
   ========================================================================== */
(function () {
  'use strict';

  async function req(method, url, body) {
    const opt = { method, headers: {} };
    if (body !== undefined) {
      opt.headers['Content-Type'] = 'application/json';
      opt.body = JSON.stringify(body);
    }
    const res = await fetch(url, opt);
    const text = await res.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch (e) { data = { raw: text }; }
    if (!res.ok) {
      // 服务端的失败提示统一是「出了什么事 —— 下一步怎么办」（见 server.py 的 _err）。
      // 兜底这条只在"服务没走到 _err 就出错"时才用，所以也要给下一步，而不是光报个状态码。
      const msg = (data && (data.detail || data.error)) ||
        ('请求失败（HTTP ' + res.status + '，服务没给原因） —— 请重试一次；仍不行就重启「启动.bat」');
      const err = new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
      err.status = res.status;
      err.payload = data;
      throw err;
    }
    return data;
  }

  window.API = {
    get:  (u) => req('GET', u),
    post: (u, b) => req('POST', u, b),
    put:  (u, b) => req('PUT', u, b),
    del:  (u) => req('DELETE', u),

    bootstrap: () => req('GET', '/api/bootstrap'),

    labs: {
      list:   () => req('GET', '/api/labs'),
      create: (b) => req('POST', '/api/labs', b),
      update: (id, b) => req('PUT', '/api/labs/' + id, b),
      remove: (id) => req('DELETE', '/api/labs/' + id),
      import: (b) => req('POST', '/api/labs/import', b),
      /* 导出：GET 直接把 data/labs.json 写盘并回传同一份 payload，
         所以前端拿到的是 JSON 而不是文件流 —— 「我的实验」页用它显示条数。 */
      export: () => req('GET', '/api/labs/export'),
    },
    uploads: {
      list:    () => req('GET', '/api/uploads'),
      create:  (b) => req('POST', '/api/uploads', b),
      preview: (b) => req('POST', '/api/uploads/preview', b),
    },
    conflicts: { resolve: (id, b) => req('POST', '/api/conflicts/' + id + '/resolve', b) },
    sync:  { list: () => req('GET', '/api/sync'), create: (b) => req('POST', '/api/sync', b) },
    steps: { set: (id, b) => req('POST', '/api/steps/' + id, b) },

    /* 老师：讲义 → 名词卡草稿 → 发布 → 任务 / 实验 */
    teacher: {
      handouts:      () => req('GET', '/api/teacher/handouts'),
      saveHandout:   (b) => req('POST', '/api/teacher/handouts', b),
      getHandout:    (id) => req('GET', '/api/teacher/handouts/' + id),
      deleteHandout: (id) => req('DELETE', '/api/teacher/handouts/' + id),
      analyze:       (b) => req('POST', '/api/teacher/analyze', b),
      generate:      (id) => req('POST', '/api/teacher/handouts/' + id + '/generate'),
      drafts:        () => req('GET', '/api/teacher/drafts'),
      createDraft:   (b) => req('POST', '/api/teacher/drafts', b),
      saveDraft:     (id, b) => req('PUT', '/api/teacher/drafts/' + id, b),
      publish:       (id, b) => req('POST', '/api/teacher/drafts/' + id + '/publish', b || {}),
      publishBatch:  (b) => req('POST', '/api/teacher/drafts/publish-batch', b),
      discard:       (id) => req('POST', '/api/teacher/drafts/' + id + '/discard'),
      deleteDraft:   (id) => req('DELETE', '/api/teacher/drafts/' + id),
      tasks:         () => req('GET', '/api/teacher/tasks'),
      addTask:       (b) => req('POST', '/api/teacher/tasks', b),
      taskStatus:    (id, b) => req('POST', '/api/teacher/tasks/' + id + '/status', b),
      delTask:       (id) => req('DELETE', '/api/teacher/tasks/' + id),
      audit:         () => req('GET', '/api/teacher/audit'),

      /* 讲义附件走 multipart，像上传结果那样真落盘 */
      async uploadHandoutFiles(files) {
        const out = [];
        for (const f of files) {
          const fd = new FormData();
          fd.append('file', f);
          const res = await fetch('/api/teacher/handouts/file', { method: 'POST', body: fd });
          if (!res.ok) throw new Error('附件上传失败：' + f.name);
          out.push(await res.json());
        }
        return out;
      },

      /* 讲义 Word 导入：.docx → Markdown。Word 公式是 OMML，纯文本读会碎成
         `_tx ,_ty` 这种碎片；服务端把它转成 $LaTeX$。**只转换、不落库。** */
      async importDocx(file) {
        const fd = new FormData();
        fd.append('file', file);
        const res = await fetch('/api/teacher/handouts/docx', { method: 'POST', body: fd });
        if (!res.ok) {
          let msg = '导入失败：' + file.name;
          try { const j = await res.json(); if (j.detail) msg = j.detail; } catch (e) {}
          throw new Error(msg);
        }
        return res.json();
      },
    },

    /* 复述评分（升级描述 §3.1）：评分在服务端离线算，前端只交答案 */
    learn: {
      recite:  (b) => req('POST', '/api/learn/recite', b),
      records: (q) => req('GET', '/api/learn/records' +
        (q && q.term_id ? '?term_id=' + encodeURIComponent(q.term_id) : '')),
    },

    /* 毕业设计指导页：讲义目录树 + 学生自己的阅读进度（「进程展示」）。
       guide 是老师给的内容，read 是我学到哪了 —— 两者分开存，别混。 */
    guide: {
      get:  (member) => req('GET', '/api/guide' +
        (member ? '?member=' + encodeURIComponent(member) : '')),
      read: (b) => req('POST', '/api/guide/read', b),
    },

    /* 用户反馈（迭代15）：只落本机 dic.db，不联网、不要账号。
       导出用 `exportUrl()` 直接拿 NDJSON —— 形状对齐事件池，导出后能直接进 events.json。 */
    feedback: {
      add:       (b) => req('POST', '/api/feedback', b),
      list:      (q) => req('GET', '/api/feedback'
        + (q && q.status ? '?status=' + encodeURIComponent(q.status) : '')),
      setStatus: (id, b) => req('POST', '/api/feedback/' + id + '/status', b),
      exportUrl: () => '/api/feedback?fmt=ndjson&limit=2000',
    },

    /* 总览实时状态卡墙：只读聚合，全部来自既有表，没有新表 */
    overview: () => req('GET', '/api/overview'),

    /* 文件是真落盘：走 multipart，不进 JSON */
    async uploadFiles(files, meta) {
      const out = [];
      for (const f of files) {
        const fd = new FormData();
        fd.append('file', f);
        fd.append('lab_type', meta.lab_type || 'results');
        fd.append('member', meta.member || 'A');
        fd.append('date', meta.date || '');
        fd.append('version', meta.version || 'v1.0');
        const res = await fetch('/api/uploads/file', { method: 'POST', body: fd });
        if (!res.ok) throw new Error('文件上传失败：' + f.name);
        out.push(await res.json());
      }
      return out;
    },
  };
})();
