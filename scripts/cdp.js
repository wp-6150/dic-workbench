// DIC 课设工作台 · 最小 CDP 驱动（零新增依赖，用 Node 22 内置 WebSocket）
// 用法: node cdp.js <ops.json>
// ops.json = { "port": 9333, "ops": [ {...}, ... ] }
// 前置: msedge.exe --headless=new --remote-debugging-port=9333 about:blank
'use strict';
const fs = require('fs');

const cfg = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const port = cfg.port || 9333;

function httpJson(path) {
  return new Promise((resolve, reject) => {
    const req = require('http').get({ host: '127.0.0.1', port, path }, (res) => {
      let b = '';
      res.on('data', (d) => (b += d));
      res.on('end', () => { try { resolve(JSON.parse(b)); } catch (e) { reject(e); } });
    });
    req.on('error', reject);
    req.setTimeout(5000, () => req.destroy(new Error('timeout ' + path)));
  });
}

async function findPage() {
  for (let i = 0; i < 40; i++) {
    try {
      const list = await httpJson('/json/list');
      const pages = list.filter((t) => t.type === 'page' && t.webSocketDebuggerUrl);
      const p = pages.find((t) => /^https?:/.test(t.url)) ||
                pages.find((t) => !/^edge:|^chrome:/.test(t.url)) ||
                pages[0];
      if (p) return p;
    } catch (e) { /* 还没起来 */ }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error('找不到可调试的 page target');
}

class CDP {
  constructor(ws) {
    this.ws = ws; this.id = 0; this.pending = new Map();
    this.consoleMsgs = []; this.requests = []; this.errors = [];
    ws.addEventListener('message', (ev) => {
      const m = JSON.parse(ev.data);
      if (m.id && this.pending.has(m.id)) {
        const { res, rej } = this.pending.get(m.id); this.pending.delete(m.id);
        m.error ? rej(new Error(JSON.stringify(m.error))) : res(m.result);
      } else if (m.method === 'Runtime.consoleAPICalled') {
        this.consoleMsgs.push({ type: m.params.type,
          text: (m.params.args || []).map((a) => a.value !== undefined ? String(a.value) : (a.description || a.type)).join(' ') });
      } else if (m.method === 'Runtime.exceptionThrown') {
        this.errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
      } else if (m.method === 'Network.requestWillBeSent') {
        this.requests.push(m.params.request.url);
      } else if (m.method === 'Log.entryAdded') {
        const e = m.params.entry;
        // 带上出错的 URL：只写一句"Failed to load resource"没法判断是哪个请求、该不该修
        if (e.level === 'error') this.errors.push('[' + e.source + '] ' + e.text + (e.url ? '  ← ' + e.url : ''));
      }
    });
  }
  send(method, params) {
    const id = ++this.id;
    return new Promise((res, rej) => {
      this.pending.set(id, { res, rej });
      this.ws.send(JSON.stringify({ id, method, params: params || {} }));
      setTimeout(() => { if (this.pending.has(id)) { this.pending.delete(id); rej(new Error('CDP 超时: ' + method)); } }, 30000);
    });
  }
  async evalJs(expr, awaitPromise) {
    const r = await this.send('Runtime.evaluate', {
      expression: expr, returnByValue: true, awaitPromise: !!awaitPromise, userGesture: true,
    });
    if (r.exceptionDetails) throw new Error('JS 异常: ' + (r.exceptionDetails.exception?.description || r.exceptionDetails.text));
    return r.result.value;
  }
}

(async () => {
  const page = await findPage();
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.addEventListener('open', res); ws.addEventListener('error', rej); });
  const cdp = new CDP(ws);
  await cdp.send('Page.enable');
  await cdp.send('Runtime.enable');
  await cdp.send('Network.enable');
  await cdp.send('Network.setCacheDisabled', { cacheDisabled: true });
  await cdp.send('Log.enable');

  const out = [];
  const clientside = [];  // 页面自己发的请求（分析外链用）
  for (const op of cfg.ops) {
    const t = op.op;
    try {
      if (t === 'media') {
        await cdp.send('Emulation.setEmulatedMedia', { media: '', features: op.features || [] });
        out.push({ op: t, ok: true, features: op.features });
      } else if (t === 'viewport') {
        await cdp.send('Emulation.setDeviceMetricsOverride', {
          width: op.width, height: op.height, deviceScaleFactor: 1, mobile: !!op.mobile,
        });
        out.push({ op: t, ok: true, width: op.width, height: op.height });
      } else if (t === 'reload') {
        // 同一 URL 只改 hash 的 Page.navigate **不会重载文档**，
        // 于是 DOM 一直是最初那一份（旧 HTML/JS/CSS）。这里强制整页重载。
        await cdp.send('Page.reload', { ignoreCache: true });
        await new Promise((r) => setTimeout(r, op.settle || 2500));
        out.push({ op: t, ok: true });
      } else if (t === 'goto') {
        cdp.requests.length = 0;
        // 换页就清空控制台/错误缓冲：Chrome 会把本标签页**之前**的日志重放给新接上的 CDP 会话，
        // 不清就会把上一步页面（比如工作台里嵌的拍照页 iframe 轮询 /api/state）的旧报错算到这一步头上。
        cdp.errors.length = 0;
        cdp.consoleMsgs.length = 0;
        await cdp.send('Page.navigate', { url: op.url });
        await new Promise((r) => setTimeout(r, op.settle || 1200));
        out.push({ op: t, ok: true, url: op.url });
      } else if (t === 'eval') {
        out.push({ op: t, label: op.label || '', ok: true, value: await cdp.evalJs(op.js, op.await) });
      } else if (t === 'click') {
        const js = op.sel
          ? `(()=>{const e=document.querySelector(${JSON.stringify(op.sel)});if(!e)return 'NOELEM';e.click();return 'CLICKED';})()`
          : `(()=>{const n=[...document.querySelectorAll('a,button,[role=button],.nav-item,.tab,li,span,div')].filter(e=>e.textContent.trim()===${JSON.stringify(op.text)});if(!n.length)return 'NOTEXT';n[n.length-1].click();return 'CLICKED';})()`;
        const r = await cdp.evalJs(js);
        await new Promise((rr) => setTimeout(rr, op.settle || 700));
        out.push({ op: t, ok: r === 'CLICKED', result: r, target: op.sel || op.text });
      } else if (t === 'type') {
        const js = `(()=>{const e=document.querySelector(${JSON.stringify(op.sel)});if(!e)return 'NOELEM';e.focus();e.value=${JSON.stringify(op.text)};e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));return 'TYPED';})()`;
        const r = await cdp.evalJs(js);
        await new Promise((rr) => setTimeout(rr, op.settle || 300));
        out.push({ op: t, ok: r === 'TYPED', result: r, sel: op.sel });
      } else if (t === 'setFiles') {
        // 往 <input type=file> 塞真文件 —— 这是 JS 做不到的（安全限制），
        // 必须走 CDP 的 DOM.setFileInputFiles。用来验"选文件"这类真实交互。
        const doc = await cdp.send('DOM.getDocument', { depth: -1, pierce: true });
        const node = await cdp.send('DOM.querySelector', { nodeId: doc.root.nodeId, selector: op.sel });
        if (!node || !node.nodeId) throw new Error('找不到 ' + op.sel);
        await cdp.send('DOM.setFileInputFiles', { files: op.files, nodeId: node.nodeId });
        const n = await cdp.evalJs(
          `(()=>{const e=document.querySelector(${JSON.stringify(op.sel)});` +
          `e.dispatchEvent(new Event('change',{bubbles:true}));return e.files?e.files.length:-1;})()`);
        await new Promise((rr) => setTimeout(rr, op.settle || 800));
        out.push({ op: t, ok: n > 0, filesSet: n, sel: op.sel });
      } else if (t === 'wait') {
        await new Promise((r) => setTimeout(r, op.ms || 500));
        out.push({ op: t, ok: true });
      } else if (t === 'waitSel') {
        const js = `(async()=>{const end=Date.now()+${op.ms || 5000};while(Date.now()<end){if(document.querySelector(${JSON.stringify(op.sel)}))return 'FOUND';await new Promise(r=>setTimeout(r,100));}return 'TIMEOUT';})()`;
        const r = await cdp.evalJs(js, true);
        out.push({ op: t, ok: r === 'FOUND', result: r, sel: op.sel });
      } else if (t === 'shot') {
        const r = await cdp.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: !!op.full });
        fs.mkdirSync(require('path').dirname(op.path), { recursive: true });
        fs.writeFileSync(op.path, Buffer.from(r.data, 'base64'));
        out.push({ op: t, ok: true, path: op.path, kb: Math.round(fs.statSync(op.path).size / 1024) });
      } else if (t === 'console') {
        out.push({ op: t, ok: true, messages: cdp.consoleMsgs.slice(-30), errors: cdp.errors.slice(-20) });
      } else if (t === 'net') {
        clientside.push(...cdp.requests);
        out.push({ op: t, ok: true, requests: [...new Set(cdp.requests)] });
      } else {
        out.push({ op: t, ok: false, result: '未知 op' });
      }
    } catch (e) {
      out.push({ op: t, ok: false, error: String(e.message || e) });
    }
  }
  console.log(JSON.stringify({ results: out, pageErrors: cdp.errors.slice(-20) }, null, 2));
  ws.close();
  process.exit(0);
})().catch((e) => { console.error(JSON.stringify({ fatal: String(e.message || e) })); process.exit(1); });
