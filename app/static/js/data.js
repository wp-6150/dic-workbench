/* data.js —— 与本地服务的唯一通道（没有构建链、没有依赖，所有函数返回 Promise） */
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
      // 服务端的失败提示统一是「出了什么事 —— 下一步怎么办」（见 common._err）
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
    get: (u) => req('GET', u),
    bootstrap: () => req('GET', '/api/bootstrap'),
    labs: {
      list:   () => req('GET', '/api/labs'),
      create: (b) => req('POST', '/api/labs', b),
      update: (id, b) => req('PUT', '/api/labs/' + id, b),
      remove: (id) => req('DELETE', '/api/labs/' + id),
    },
    /* 用户反馈：只落本机 dic.db，不联网、不要账号 */
    feedback: { add: (b) => req('POST', '/api/feedback', b) },
  };
})();
