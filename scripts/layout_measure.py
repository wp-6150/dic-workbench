#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""布局回归 · 页面测量（在页面里量几何，只回数据，不做判定）。

两段注入页面的 JS 与两个测量函数：#a-terms（横向溢出 / 侧栏可达 / 分式偏移）
与 #guide（P2-4 内容列对齐 / 分段控件 / 页头）。阈值判断一律留在
layout_checks.py —— 页面里出现阈值就会出现「改一处忘另一处」。
"""
from __future__ import annotations

from layout_env import run_cdp

# 在页面里量三个几何量：横向溢出 / 侧栏每项的可达性 / 分式相对相邻文字的中心偏移。
# 返回纯数据，判定全部放在 Python 侧 —— 页面里不做任何阈值判断。
MEASURE_JS = r"""
(() => {
  const vw = innerWidth, vh = innerHeight;
  const de = document.documentElement;
  const docOver = Math.max(de.scrollWidth, document.body ? document.body.scrollWidth : 0) - vw;

  let nav = null, navItems = [];
  const navEl = document.querySelector('.nav');
  if (navEl) {
    const cs = getComputedStyle(navEl);
    nav = {
      clientHeight: navEl.clientHeight,
      scrollHeight: navEl.scrollHeight,
      overflowY: cs.overflowY,
      // 能不能滚 = 有溢出且不是 visible/hidden
      scrollable: navEl.scrollHeight > navEl.clientHeight + 1 &&
                  (cs.overflowY === 'auto' || cs.overflowY === 'scroll'),
    };
    // 逐项判定「可达」：把这一项滚进视野（nearest 只做最小滚动），再看它在不在视口内、
    // 以及 elementFromPoint(中心) 是否命中它自己。
    // —— 迭代14 的教训：e.click() 对屏幕外元素照样有效，所以"能点"不能证明"用户点得到"。
    navItems = [...document.querySelectorAll('.nav-i[data-v]')].map((e) => {
      try { e.scrollIntoView({ block: 'nearest', inline: 'nearest' }); } catch (_) {}
      const r = e.getBoundingClientRect();
      const cx = Math.round((r.left + r.right) / 2);
      const cy = Math.round((r.top + r.bottom) / 2);
      let hit = null;
      try { hit = document.elementFromPoint(cx, cy); } catch (_) {}
      const hitSelf = !!hit && (hit === e || e.contains(hit));
      return {
        key: e.dataset.v,
        top: Math.round(r.top), bottom: Math.round(r.bottom),
        w: Math.round(r.width), h: Math.round(r.height),
        inView: r.width > 0 && r.height > 0 &&
                r.top >= -0.5 && r.bottom <= vh + 0.5 &&
                r.left >= -0.5 && r.right <= vw + 0.5,
        hitSelf,
        hitKey: hit ? (hit.dataset && hit.dataset.v) || hit.tagName : null,
      };
    });
  }

  // 公式几何：对每个行内 .fx-wrap 里的每个 .frac，取"同容器内、不在分式/根号/矩阵子树里"
  // 的最近文字节点，比较两者竖直中心。差值大 = 分式浮起来或掉下去了。
  const fracs = [];
  document.querySelectorAll('.fx-wrap').forEach((wrap, wi) => {
    const fr = [...wrap.querySelectorAll('.frac')];
    if (!fr.length) return;
    const texts = [];
    const tw = document.createTreeWalker(wrap, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = tw.nextNode())) {
      if (!n.textContent.trim()) continue;
      const pe = n.parentElement;
      if (pe && pe.closest('.frac,.sqrt,.mtx,.bigop')) continue;
      const rg = document.createRange();
      rg.selectNodeContents(n);
      const b = rg.getBoundingClientRect();
      if (b.width === 0 && b.height === 0) continue;
      texts.push({ cx: (b.left + b.right) / 2, cy: (b.top + b.bottom) / 2 });
    }
    const wrapH = Math.round(wrap.getBoundingClientRect().height);
    fr.forEach((f, fi) => {
      const b = f.getBoundingClientRect();
      const fcx = (b.left + b.right) / 2, fcy = (b.top + b.bottom) / 2;
      let best = null;
      for (const t of texts) {
        const d = Math.abs(t.cx - fcx);
        if (!best || d < best.d) best = { d, t };
      }
      const round = (v) => Math.round(v * 10) / 10;
      fracs.push({
        wrap: wi, idx: fi, w: Math.round(b.width), h: Math.round(b.height),
        fcy: round(fcy), tcy: best ? round(best.t.cy) : null,
        delta: best ? round(Math.abs(fcy - best.t.cy)) : null,
        wrapH, hasText: texts.length > 0,
      });
    });
  });

  return { vw, vh, docOver, nav, navItems, fracs };
})()
"""


# P2-4 的测量：内容列边线 / 右轨尾巴列 / 分段控件的缝与宽度 / 页头两列底边。
# 同样只返回纯数据，阈值判定全在 Python 侧。
# 为什么量「渲染后的几何」而不是读样式表：`.gstat` 那条 2px 缝是 gap 与「相邻段去左框」
# 两条声明冲突的结果，只读样式表看不出来 —— 只能让它渲染出来再量。
MEASURE_GUIDE_JS = r"""
(() => {
  const vw = innerWidth, vh = innerHeight;
  const rd = (v) => Math.round(v * 10) / 10;
  const rect = (e) => {
    const b = e.getBoundingClientRect();
    return { l: rd(b.left), r: rd(b.right), t: rd(b.top), b: rd(b.bottom), w: rd(b.width), h: rd(b.height) };
  };
  // 内容盒 = 边框盒去掉内边距。--w-body 是**含内边距**的盒子宽（box-sizing: border-box），
  // 所以要比较的是去掉内边距之后的那条线，不是 border box 的边。
  // 改前版本没有 `.top > .col` 这一层（它是本次唯一的结构改动），退回量 `.top` 本身 ——
  // 它的内边距也是 --sp-6，所以两条路量出的是同一条内容线，改前改后可比。
  const contentBox = (sel) => {
    const e = document.querySelector(sel);
    if (!e) return null;
    const cs = getComputedStyle(e), b = e.getBoundingClientRect();
    const pl = parseFloat(cs.paddingLeft) || 0, pr = parseFloat(cs.paddingRight) || 0;
    return { left: rd(b.left + pl), right: rd(b.right - pr), padL: rd(pl), padR: rd(pr), w: rd(b.width) };
  };
  const topBox = () => contentBox('.top > .col') || contentBox('.top');

  const col = { vw, top: topBox(), body: contentBox('.body') };

  // 右轨：每个行型的固定尾巴列。行型不同、内容不同，但右边缘必须落在同一条竖线上。
  const tails = [];
  const grab = (rowSel, kind) => {
    document.querySelectorAll(rowSel).forEach((row) => {
      const t = row.querySelector('.g-tail');
      if (!t) return;
      const last = t.lastElementChild;
      tails.push({
        kind,
        rowRight: rd(row.getBoundingClientRect().right),
        tailLeft: rect(t).l, tailRight: rect(t).r,
        badgeRights: [...t.querySelectorAll('.badge')].map((b) => rect(b).r),
        lastRight: last ? rect(last).r : null,
      });
    });
  };
  grab('.gchap', 'chap');
  grab('.gbook-h', 'book');
  grab('.gsec-h', 'sec');

  // 分段控件：一是相邻段之间的水平缝，二是「选中」前后段的宽度会不会变。
  // 选中态直接切 class（不触发应用重画 —— 整块重画会让先拿到的引用失效），量完原样恢复。
  const seg = [];
  document.querySelectorAll('.gstat').forEach((g) => {
    const bs = [...g.querySelectorAll('button')];
    if (bs.length < 2) return;
    const gaps = [], widths0 = [], borderLefts = [];
    bs.forEach((b, i) => {
      const r = rect(b);
      widths0.push(r.w);
      borderLefts.push(getComputedStyle(b).borderLeftWidth);
      if (i) gaps.push(rd(r.l - rect(bs[i - 1]).r));
    });
    const wasOn = bs.map((b) => b.classList.contains('on'));
    const target = bs[bs.length - 1];
    bs.forEach((b) => b.classList.remove('on'));
    target.classList.add('on');
    const widths1 = bs.map((b) => rect(b).w);
    bs.forEach((b, i) => b.classList.toggle('on', wasOn[i]));
    seg.push({
      n: bs.length, gaps: gaps.map(rd),
      widths0, widths1,
      widthDelta: rd(Math.max(...widths0.map((w, i) => Math.abs(w - widths1[i])))),
      borderLefts,
    });
  });

  // 页头：入口标记的底边 vs 章节堆叠的底边（标记高度跟随堆叠，不写死）
  // 检测单列堆叠：标记的左右边与堆叠几乎重合即视为换行 —— 那时底边对齐不适用。
  const mark = document.querySelector('.dic-btn');
  const stack = document.querySelector('.guide-chaps');
  const head = (mark && stack)
    ? (() => {
        const mr = rect(mark), sr = rect(stack);
        const stacked = Math.abs(mr.l - sr.l) < 2 && mr.b <= sr.t + 1;
        return { mark: mr, stack: sr, stacked, delta: rd(Math.abs(mr.b - sr.b)) };
      })()
    : null;

  return { vw, vh, col, tails, seg, head };
})()
"""


# ------------------------------------------------------------- P2-4 对齐基线
# 为什么需要这一族：P2-1/P2-3 都在 `#a-terms` 上，那条路由在 1366 宽恰好落在
# "顶栏与正文差值≈0"的一档 —— 顶栏错位最厉害的 1600/1920 从来不进视野。
# 所以 P2-4 除了换页面（`#guide`，右轨与页头只在这一页），还必须把视口扫宽。
P24_PAGE = "#guide"


def measure_site(port: int, viewports: list, debug_port: int, page: str) -> dict:
    """用同一套驱动量一个站点：每个视口 reload 一次（只改 hash 不会重载布局）。"""
    ops = [{"op": "goto", "url": f"http://127.0.0.1:{port}/{page}", "settle": 3000}]
    labels = []
    for w, h in viewports:
        label = f"{w}x{h}"
        labels.append(label)
        ops.append({"op": "viewport", "width": w, "height": h})
        ops.append({"op": "reload", "settle": 2500})
        ops.append({"op": "eval", "label": label, "js": MEASURE_JS})
    res = run_cdp(debug_port, ops)
    out = {"viewports": {}, "pageErrors": res.get("pageErrors", []), "ops": res.get("results", [])}
    for r in res.get("results", []):
        if r.get("op") == "eval" and r.get("label") in labels:
            if r.get("ok"):
                out["viewports"][r["label"]] = r.get("value")
            else:
                out["viewports"][r["label"]] = {"error": r.get("error")}
    return out


def measure_guide(port: int, viewports: list, debug_port: int) -> dict:
    """P2-4：量毕业设计指导页（`#guide`）的内容列 / 右轨 / 分段控件 / 页头。

    与 measure_site 同一套驱动，只是换了测量脚本与页面。必须把视口扫到 1600 以上 ——
    顶栏与正文的差值在 1440 以下本来就接近 0，只有宽视口才暴露（1440=42px / 1600=202px / 1920=522px）。
    """
    ops = [{"op": "goto", "url": f"http://127.0.0.1:{port}/{P24_PAGE}", "settle": 3000},
           # 先问一句「这个视图还在不在」：指导页已在迭代24 并进概览，#v-guide 从 index.html 移除。
           # 视图没了的时候量出来的是空壳（0 行 .g-tail、边线差几百 px），那不是回归、是页面不存在。
           {"op": "eval", "label": "__exists", "js": "!!document.getElementById('v-guide')"}]
    labels = []
    for w, h in viewports:
        label = f"{w}x{h}"
        labels.append(label)
        ops.append({"op": "viewport", "width": w, "height": h})
        ops.append({"op": "reload", "settle": 2500})
        ops.append({"op": "eval", "label": label, "js": MEASURE_GUIDE_JS})
    res = run_cdp(debug_port, ops)
    if not any(x.get("label") == "__exists" and x.get("ok") and x.get("value")
               for x in res.get("results") or []):
        return {"missing": True, "viewports": {}}
    out = {"viewports": {}, "pageErrors": res.get("pageErrors", []), "ops": res.get("results", [])}
    for r in res.get("results", []):
        if r.get("op") == "eval" and r.get("label") in labels:
            if r.get("ok"):
                out["viewports"][r["label"]] = r.get("value")
            else:
                out["viewports"][r["label"]] = {"error": r.get("error")}
    return out
