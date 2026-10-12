/* ==========================================================================
   latex.js —— 自研极简 LaTeX 渲染器（无依赖 · 无 CDN · 离线红线内）
   --------------------------------------------------------------------------
   只覆盖本课设名词卡用到的子集，不是通用渲染器：
     结构    \begin{bmatrix}…\end{bmatrix}（& 分列，\\ 分行）、pmatrix
     分式    \frac{a}{b}、\tfrac12、\dfrac{a}{b}
     根号    \sqrt{…}
     上下标  a^2、a_{i+1}、h_1^\top、K^{-1}、\sum_{i=1}^{N}、\min_{…}
     文本    \text{…}（ upright ，可写中文）、\mathbf{…}（粗正体）
     重音    \hat{p}、\bar{f}
     符号    \top \nabla \Delta \sim \Rightarrow \leftarrow \to \otimes \in
             \partial \times \cdot \pm \leq \geq \neq \approx \infty \sum
             \prod \int \lambda \sigma \alpha \beta \theta \varphi \hat
     间距    \quad \qquad \; \, \: \  （以及 \left \right 只取分隔符本身）
   行内 markdown：LTX.rich(text) —— **粗体**、`代码`、换行 → <br>
   全部输出经 esc() 转义后再拼 HTML，公式内容不可能注入标签。
   ========================================================================== */
(function (root) {
'use strict';

const esc = (s) => String(s == null ? '' : s)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

/* 符号表：命令 → 输出（普通尺寸，非斜体） */
const SYM = {
  top: '⊤', nabla: '∇', Delta: 'Δ', delta: 'δ', Sigma: 'Σ', sigma: 'σ',
  lambda: 'λ', Lambda: 'Λ', alpha: 'α', beta: 'β', gamma: 'γ', Gamma: 'Γ',
  theta: 'θ', phi: 'φ', varphi: 'φ', epsilon: 'ε', varepsilon: 'ε', rho: 'ρ', tau: 'τ',
  omega: 'ω', Omega: 'Ω', mu: 'μ', pi: 'π',
  sim: '∼', simeq: '≃', Rightarrow: '⇒', rightarrow: '→', leftarrow: '←', to: '→',
  Leftrightarrow: '⇔', otimes: '⊗', oplus: '⊕', in: '∈', notin: '∉',
  subset: '⊂', cup: '∪', cap: '∩', emptyset: '∅', forall: '∀',
  partial: '∂', times: '×', cdot: '·', cdots: '⋯', ldots: '…',
  pm: '±', mp: '∓', leq: '≤', le: '≤', geq: '≥', ge: '≥', neq: '≠', ne: '≠',
  approx: '≈', equiv: '≡', propto: '∝', infty: '∞', angle: '∠', circ: '∘',
  mapsto: '↦', star: '⋆', dagger: '†', perp: '⊥', parallel: '∥',
  mid: '|', vert: '|', Vert: '‖',
};

/* 间距表：命令 → 空白字符 */
const SP = { quad: '\u2003', qquad: '\u2003\u2003', ';': '\u2005', ',': '\u2009', ':': '\u2009', ' ': '\u2009' };

/* 正体函数名 */
const FN = { min: 'min', max: 'max', log: 'log', ln: 'ln', exp: 'exp', sin: 'sin', cos: 'cos', tan: 'tan', det: 'det', arg: 'arg', diag: 'diag', tr: 'tr', rank: 'rank' };

const ENVS = ['bmatrix', 'pmatrix', 'Bmatrix', 'vmatrix'];

function render(src) {
  const S = String(src == null ? '' : src);
  let pos = 0;

  /* ---- 语法单元 ---- */

  // 读到与当前 '{' 配对的 '}'，返回内部原始文本（不解析）
  function readRawGroup() {
    if (S[pos] !== '{') { // 无花括号就取单字符
      const c = S[pos]; pos++; return c;
    }
    let depth = 0, start = ++pos;
    while (pos < S.length) {
      const c = S[pos];
      if (c === '\\') { pos += 2; continue; }   // \{ \} \\ 等成对跳过
      if (c === '{') depth++;
      else if (c === '}') { depth--; if (depth < 0) { const raw = S.slice(start, pos); pos++; return raw; } }
      pos++;
    }
    return S.slice(start);
  }

  // 解析一段（遇 '}' 且 inGroup 时返回）
  function seq(inGroup) {
    const nodes = [];
    let letters = null; // 连续斜体字母合并缓冲

    const flushLetters = () => { letters = null; };
    const push = (n) => { flushLetters(); nodes.push(n); };

    while (pos < S.length) {
      const c = S[pos];

      if (c === '}') { if (inGroup) break; pos++; continue; }

      if (c === '\\') {
        const n1 = S[pos + 1];
        if (n1 === '\\') { // 行分隔
          pos += 2; push({ h: inGroup ? ' \u2003 ' : '<br>' }); continue;
        }
        if (n1 === undefined) { pos++; push({ h: '\\' }); continue; }
        flushLetters();
        if (!cmd(nodes)) break; // false = 要求外层停止（\end 已由矩阵逻辑处理）
        continue;
      }

      if (c === '{') {
        pos++; const inner = seq(true);
        if (S[pos] === '}') pos++;
        push({ h: inner }); continue;
      }

      if (c === '^' || c === '_') {
        pos++; flushLetters();
        const arg = readArg();
        const t = nodes[nodes.length - 1];
        if (t) { if (c === '_') t.sub = arg; else t.sup = arg; }
        else nodes.push(c === '_' ? { h: '', sub: arg } : { h: '', sup: arg });
        continue;
      }

      if (c === '&') { pos++; push({ h: ' \u2003 ' }); continue; } // 游离 & —— 按空格处理

      pos++;
      if (/[a-zA-Z]/.test(c)) {
        if (letters) letters.push(c);
        else { letters = [c]; nodes.push({ h: '', _letters: letters }); }
        continue;
      }
      if (c === ' ') { push({ h: ' ' }); continue; }
      push({ h: esc(c) });
    }

    return nodes.map((n) => {
      if (n._letters) return `<i>${n._letters.join('')}</i>` + subSup(n);
      if (n.big) return subSup(n); // 大算子的完整 HTML 在 subSup 里生成，不能重复拼 n.h
      return n.h + subSup(n);
    }).join('');
  }

  function subSup(n) {
    const sub = n.sub != null ? `<sub>${n.sub}</sub>` : '';
    const sup = n.sup != null ? `<sup>${n.sup}</sup>` : '';
    if (n.big) { // 大算子：上下限竖排贴在算子右侧
      const lims = (n.sup != null || n.sub != null)
        ? `<span class="lims">${n.sup != null ? `<span>${n.sup}</span>` : ''}${n.sub != null ? `<span>${n.sub}</span>` : ''}</span>` : '';
      return `<span class="bigop"><span class="op">${n.h}</span>${lims}</span>`;
    }
    return sub + sup;
  }

  // 读 ^/_ 的参数：{组}、\命令 或 单字符
  function readArg() {
    while (S[pos] === ' ') pos++;
    if (S[pos] === '{') { pos++; const h = seq(true); if (S[pos] === '}') pos++; return h; }
    const nodes = [];
    if (S[pos] === '\\') { cmd(nodes); return nodes.map((n) => n.big ? subSup(n) : n.h + subSup(n)).join(''); }
    const c = S[pos]; pos++;
    if (c === undefined) return '';
    return /[a-zA-Z]/.test(c) ? `<i>${c}</i>` : esc(c);
  }

  /* ---- 命令处理。返回 false 表示遇到不认识的 \end（应停止） ---- */
  function cmd(nodes) {
    pos++; // 吃掉 '\'
    const m = /^[a-zA-Z]+/.exec(S.slice(pos));
    if (!m) { // 单字符命令：\, \; \: \| \\ 等
      const c = S[pos]; pos++;
      if (c in SP) nodes.push({ h: `<span class="sp">${SP[c]}</span>` });
      else if (c === '|') nodes.push({ h: '‖' });
      else if (c === '{') nodes.push({ h: '{' });
      else if (c === '}') nodes.push({ h: '}' });
      else if (c === '!') { /* 负间距，忽略 */ }
      else nodes.push({ h: esc(c) });
      return true;
    }
    const name = m[0]; pos += name.length;

    // 环境：矩阵
    if (name === 'begin') {
      const env = readRawGroup().trim();
      if (ENVS.includes(env)) { nodes.push({ h: matrix(env) }); return true; }
      // 不认识的环境：原样吐出文字，保证不吞内容
      nodes.push({ h: `<span class="txt">\\begin{${esc(env)}}</span>` });
      return true;
    }
    if (name === 'end') { const env = readRawGroup().trim(); nodes.push({ h: `<span class="txt">\\end{${esc(env)}}</span>` }); return true; }

    if (name === 'frac' || name === 'dfrac' || name === 'tfrac') {
      let a, b;
      if (name === 'tfrac' && /\d/.test(S[pos] || '') && /\d/.test(S[pos + 1] || '')) {
        a = S[pos]; b = S[pos + 1]; pos += 2; // \tfrac12
      } else { a = readArg(); b = readArg(); }
      nodes.push({ h: `<span class="frac"><span class="num">${a}</span><span class="den">${b}</span></span>` });
      return true;
    }
    if (name === 'sqrt') {
      if (S[pos] === '[') { while (S[pos] !== ']' && pos < S.length) pos++; pos++; } // 忽略 [n]
      const a = readArg();
      nodes.push({ h: `<span class="sqrt"><span class="rad">√</span><span class="rud">${a}</span></span>` });
      return true;
    }
    if (name === 'text' || name === 'mathrm' || name === 'operatorname' || name === 'mbox') {
      nodes.push({ h: `<span class="txt">${esc(readRawGroup())}</span>` });
      return true;
    }
    if (name === 'mathbf' || name === 'bm' || name === 'boldsymbol') {
      nodes.push({ h: `<b class="bf">${esc(readRawGroup())}</b>` });
      return true;
    }
    if (name === 'hat') { nodes.push({ h: `<span class="hat">${esc(readRawGroup())}</span>` }); return true; }
    if (name === 'bar') { nodes.push({ h: `<span class="ovl">${esc(readRawGroup())}</span>` }); return true; }
    if (name === 'vec') { nodes.push({ h: `<span class="hat arr">${esc(readRawGroup())}</span>` }); return true; }

    if (name === 'left' || name === 'right') { // 取后面的分隔符本身
      if (S[pos] === '.') pos++;               // \left. → 空
      else if (S[pos] === '\\') { /* \left\{ 等 */ const c2 = S[pos + 1]; pos += 2; nodes.push({ h: esc(c2 === '{' ? '{' : c2 === '}' ? '}' : c2) }); }
      else { nodes.push({ h: esc(S[pos] || '') }); pos++; }
      return true;
    }

    if (name === 'sum' || name === 'prod' || name === 'int') {
      const op = name === 'sum' ? '∑' : name === 'prod' ? '∏' : '∫';
      nodes.push({ h: op, big: true });
      return true;
    }
    // min/max：行内下标（教材样式），不用竖排上下限 —— 竖排是 ∑/∏ 专属
    if (name === 'min' || name === 'max') {
      nodes.push({ h: `<span class="txt">${name}</span>` });
      return true;
    }

    if (name in FN) { nodes.push({ h: `<span class="txt">${FN[name]}</span>` }); return true; }
    if (name in SYM) { nodes.push({ h: `<span>${SYM[name]}</span>` }); return true; }
    if (name in SP) { nodes.push({ h: `<span class="sp">${SP[name]}</span>` }); return true; }

    // 未知命令：以正体显示，宁可看见源码也别吞掉
    nodes.push({ h: `<span class="txt">\\${esc(name)}</span>` });
    return true;
  }

  /* ---- 矩阵：读取到 \end{env}，按 \\ 行 & 列拆开，每个单元格递归渲染 ---- */
  function matrix(env) {
    const endTag = '\\end{' + env + '}';
    let depth = 0, i = pos;
    while (i < S.length) {
      const c = S[i];
      if (c === '\\') { // 命令整体跳过，避免误伤
        if (S.startsWith(endTag, i)) break;
        if (/^[a-zA-Z]/.test(S[i + 1] || '')) { i += 1 + (/^[a-zA-Z]+/.exec(S.slice(i + 1)) || [''])[0].length; continue; }
        i += 2; continue;
      }
      if (c === '{') depth++;
      else if (c === '}') { depth--; if (depth < 0) break; }
      i++;
    }
    const inner = S.slice(pos, i);
    if (S.startsWith(endTag, i)) pos = i + endTag.length;

    const rows = inner.split(/\\\\/).filter((r) => r.trim() !== '' || inner.indexOf('\\\\') < 0)
      .map((r) => r.split('&').map((cell) => render(cell)));
    const cols = Math.max(1, ...rows.map((r) => r.length));
    const bars = env === 'bmatrix' || env === 'Bmatrix'
      ? ['brk', 'brk'] : env === 'pmatrix' ? ['par', 'par'] : ['bar', 'bar'];
    return `<span class="mtx ${bars[0]}"><span class="mtx-in" style="grid-template-columns:repeat(${cols},auto)">` +
      rows.map((r) => r.map((c) => `<span class="mc">${c}</span>`).join('')).join('') +
      `</span></span>`;
  }

  return seq(false);
}

/* ---- 行内 markdown：**粗体**、`代码`、换行 ---- */
function rich(text) {
  let h = esc(text);
  h = h.replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>');
  h = h.replace(/`([^`\n]+)`/g, '<code class="t">$1</code>');
  return h.replace(/\n/g, '<br>');
}

root.LTX = { render, rich };
})(typeof window !== 'undefined' ? window : globalThis);
