#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""DIC 课设工作台 · 布局几何回归（P2：让验证有对照）

为什么有这个脚本
----------------
`scripts/check_formulas.js` 只做**字符串**检查，测不出"分式比旁边的字低了 25px"；
`scripts/shot_ui.py` 只出**截图**，判定靠人眼看，而且只按**宽度**换档。
迭代14 那个"矮窗口里侧栏底部两项滚不到"的缺陷，**按宽度截图全绿也发现不了** ——
它只在**高度**不足时现形，而且要 `elementFromPoint` 命中测试才处理得干净。

这个脚本把三件静态检查做不到的事固化成机器判定：

  1. **高度断点**（P2-1）：1366 宽下 629 / 768 / 900 三档窗口高，把侧栏滚到底之后，
     每一个 `.nav-i` 都必须（a）落在视口内、（b）`elementFromPoint(中心)` 命中它自己。
  2. **公式排版几何**（P2-3）：每个行内 `.frac` 的竖直中心 vs 同容器内相邻文字中心，
     `|Δ|` 超阈值即报红 —— 迭代12 的错位就是几何问题，字符串测不出。
  3. **改前/改后对照**（P2-2）：`--base-ref <ref>` 时用 `git worktree` 把上一版代码拉出来，
     并排跑两个端口、同一套驱动，自动出差异表。这是本项目里 **A/B 的等价形态**
     （无账号、无埋点，做不了线上分流）。

依赖：只用标准库 + 无头 Edge + Node（跑 `scripts/cdp.js`）。
红线：只打 127.0.0.1；记录库用**快照**，绝不碰真 `dic.db`。

用法
----
    .\\.venv\\Scripts\\python.exe scripts\\layout_regression.py
    .\\.venv\\Scripts\\python.exe scripts\\layout_regression.py --viewports 1366x629,1366x768
    .\\.venv\\Scripts\\python.exe scripts\\layout_regression.py --base-ref HEAD~1
    .\\.venv\\Scripts\\python.exe scripts\\layout_regression.py --json-out D:\\Temp\\lx.json

退出码：0 全绿 / 1 有红 / 2 环境不满足（找不到 Edge / Node / 服务起不来）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CDP_JS = os.path.join(ROOT, "scripts", "cdp.js")
PAGE = "#a-terms"  # 既有完整侧栏，又有带 \frac 的公式（t18 / t05）

EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]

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


# ------------------------------------------------------------------ 环境
def find_browser() -> str | None:
    for p in EDGE_CANDIDATES:
        if p and os.path.isfile(p):
            return p
    return None


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def http_ok(port: int, path: str, timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def wait_up(port: int, timeout: float = 40.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if http_ok(port, "/api/health"):
            return True
        time.sleep(0.4)
    return False


def wait_cdp(port: int, timeout: float = 25.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if http_ok(port, "/json/version"):
            return True
        time.sleep(0.3)
    return False


def snapshot_db(dst: str) -> bool:
    """用 sqlite3 backup() 从真库取一致快照 —— 服务端只读页面，也绝不碰真库。"""
    src = os.path.join(ROOT, "dic.db")
    if not os.path.isfile(src):
        return False
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    d = sqlite3.connect(dst)
    try:
        with d:
            s.backup(d)
    finally:
        s.close()
        d.close()
    return True


def start_server(root: str, port: int, db: str):
    env = dict(os.environ)
    env["DIC_DB_PATH"] = db
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    log = open(os.path.join(os.path.dirname(db), f"server-{port}.log"), "w", encoding="utf-8")
    return subprocess.Popen(
        [sys.executable, os.path.join(root, "app", "server.py"),
         "--host", "127.0.0.1", "--port", str(port)],
        cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT,
    )


def start_browser(browser: str, profile: str, debug_port: int):
    return subprocess.Popen(
        [browser, "--headless=new", "--disable-gpu", "--no-first-run",
         "--no-default-browser-check", "--disable-extensions",
         f"--user-data-dir={profile}", f"--remote-debugging-port={debug_port}",
         "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


# ------------------------------------------------------------------ 驱动
def run_cdp(debug_port: int, ops: list) -> dict:
    fd, path = tempfile.mkstemp(suffix=".json", prefix="lx_ops_")
    os.close(fd)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"port": debug_port, "ops": ops}, f, ensure_ascii=False)
    try:
        p = subprocess.run(["node", CDP_JS, path], capture_output=True, timeout=240)
        raw = p.stdout.decode("utf-8", "replace").strip()
        if not raw:
            raise RuntimeError("cdp.js 没有输出：" + p.stderr.decode("utf-8", "replace")[-300:])
        return json.loads(raw)
    finally:
        os.remove(path)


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
    ops = [{"op": "goto", "url": f"http://127.0.0.1:{port}/{P24_PAGE}", "settle": 3000}]
    labels = []
    for w, h in viewports:
        label = f"{w}x{h}"
        labels.append(label)
        ops.append({"op": "viewport", "width": w, "height": h})
        ops.append({"op": "reload", "settle": 2500})
        ops.append({"op": "eval", "label": label, "js": MEASURE_GUIDE_JS})
    res = run_cdp(debug_port, ops)
    out = {"viewports": {}, "pageErrors": res.get("pageErrors", []), "ops": res.get("results", [])}
    for r in res.get("results", []):
        if r.get("op") == "eval" and r.get("label") in labels:
            if r.get("ok"):
                out["viewports"][r["label"]] = r.get("value")
            else:
                out["viewports"][r["label"]] = {"error": r.get("error")}
    return out


# ------------------------------------------------------------------ 判定
def evaluate(meas: dict, frac_tol: float) -> tuple[list, dict]:
    """返回 (断言列表, 汇总)。断言 = (视口, 项目, 是否通过, 细节)。"""
    checks = []
    summary = {"navBad": {}, "fracMax": 0.0, "fracBad": [], "docOverBad": []}
    for label, m in meas["viewports"].items():
        if not isinstance(m, dict) or "error" in m:
            checks.append((label, "测量", False, str(m)))
            continue
        vw, vh = m["vw"], m["vh"]

        over = m["docOver"]
        ok = over <= 0
        checks.append((label, f"横向不溢出 (docOver={over})", ok, ""))
        if not ok:
            summary["docOverBad"].append(label)

        # 侧栏只在宽屏（>880px）是竖排；≤880 变顶排、≤700 变抽屉，命中测试口径不同
        if vw > 880 and m.get("nav"):
            nv = m["nav"]
            over = nv["scrollHeight"] - nv["clientHeight"]
            if over > 1:
                checks.append((label, f"侧栏内容 {nv['scrollHeight']}px 超出 {nv['clientHeight']}px 时可滚 "
                                      f"(overflow-y={nv['overflowY']})", bool(nv["scrollable"]), "溢出却不可滚"))
                if not nv["scrollable"]:
                    summary["navBad"][label] = ["<不可滚>"]
        if vw > 880 and m.get("navItems"):
            bad = [it for it in m["navItems"] if not (it["inView"] and it["hitSelf"])]
            checks.append((label, f"侧栏 {len(m['navItems'])} 项逐项滚进视野后可达", not bad,
                           "; ".join(f"{b['key']}(inView={b['inView']},hit={b['hitSelf']})" for b in bad)))
            if bad:
                summary["navBad"][label] = [b["key"] for b in bad]

        for fr in m.get("fracs", []):
            if not fr.get("hasText") or fr.get("delta") is None:
                continue
            summary["fracMax"] = max(summary["fracMax"], fr["delta"])
            if fr["delta"] > frac_tol:
                summary["fracBad"].append((label, fr))
    if summary["fracBad"]:
        for label, fr in summary["fracBad"]:
            checks.append((label, f"分式中心偏移 (wrap{fr['wrap']}#{fr['idx']} Δ={fr['delta']}px)", False,
                           f"frac cy={fr['fcy']} vs text cy={fr['tcy']}，阈值 {frac_tol}"))
    else:
        checks.append(("全局", f"分式中心偏移 ≤ {frac_tol}px（最大 {summary['fracMax']}px）", True, ""))
    return checks, summary


def frac_summary(meas: dict) -> dict:
    mx, cnt = 0.0, 0
    for m in meas["viewports"].values():
        if not isinstance(m, dict) or "error" in m:
            continue
        for fr in m.get("fracs", []):
            if fr.get("delta") is None:
                continue
            cnt += 1
            mx = max(mx, fr["delta"])
    return {"max": mx, "n": cnt}


def nav_bad(meas: dict) -> dict:
    out = {}
    for label, m in meas["viewports"].items():
        if not isinstance(m, dict) or "error" in m or not m.get("navItems"):
            continue
        bad = [it["key"] for it in m["navItems"] if not (it["inView"] and it["hitSelf"])]
        out[label] = len(bad)
    return out


# ------------------------------------------------------------- P2-4 对齐基线
# 为什么需要这一族：P2-1/P2-3 都在 `#a-terms` 上，那条路由在 1366 宽恰好落在
# "顶栏与正文差值≈0"的一档 —— 顶栏错位最厉害的 1600/1920 从来不进视野。
# 所以 P2-4 除了换页面（`#guide`，右轨与页头只在这一页），还必须把视口扫宽。
P24_PAGE = "#guide"

# 静态样式契约：这几条属性的取值**必须**来自 token，不允许出现裸长度/时长。
# 白名单式的登记，不是"所有数字都要变成变量" —— 唯一来源指的是设计决定只有一个出处。
# 豁免（在 spec 里显式列出，不靠"看不出来就不报"）：
#   - 画布高度 .anim-cv / 灯箱与图片固有尺寸 .figthumb,.doc-pdf,#lb-img,.lb-arrow
#   - `1px solid var(--line)` 这类描边：值域由 --bw-* 管，属免检形态
#   - `em` 相对字号（公式上下标 .fx-wrap sub/sup 等）：相对量本身就是正确写法
#   - vh/vw 视口单位、`min(var(--x), Nvw)` 这类视口驱动几何


def style_contract(root: str) -> tuple:
    """读样式表文本，找登记属性里的裸长度/时长。不启动浏览器。

    这是「进程外复核」：断言读的是最终样式表，不是生成它的规则，
    所以它能看到"某次改动绕过了 token 直接写了个 132px"这件事。
    """
    # 登记：这些属性出现裸值就是违反契约
    REGISTERED = {
        "height", "min-height", "max-height", "width", "min-width", "max-width",
        "padding", "padding-top", "padding-right", "padding-bottom", "padding-left",
        "padding-inline", "padding-inline-start", "padding-inline-end",
        "margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
        "margin-inline", "margin-inline-start", "margin-inline-end",
        "gap", "row-gap", "column-gap", "border-radius",
        "font-size", "letter-spacing",
        "transition", "transition-duration",
        "grid-template-columns", "grid-auto-columns", "flex-basis", "text-indent",
    }
    # 豁免选择器：内容驱动的几何，不是设计数值
    EXEMPT_SELECTORS = (
        ".anim-", "::-webkit-slider-thumb", "::-moz-range-thumb",
        ".figthumb", ".figgrid", ".figbox", ".figstrip", ".doc-pdf", ".doc-img",
        ".lb-", "#lb-", ".md-img", ".nav-scrim", ".skill-",
    )
    BARE = re.compile(r"(?<![\w.\-#])(\d*\.?\d+)(px|rem|ch|s|ms|em|vw|vh)\b")
    # 免检形态：1px/2px/3px 描边（值本身来自 --bw-*）、em 相对字号、视口单位
    BORDER_OK = re.compile(r"^[1-3]px$")
    # 免检值形态 —— spec 里显式登记的四类，不靠"看不出来就不报"：
    #   ① 1px/2px/3px 描边     → BORDER_OK，值域由 --bw-* 管
    #   ② em 相对字号          → 公式渲染器内部（.fx-wrap 的 sub/sup/.rad/.op/.lims/.hat）
    #                            必须相对父级字号，写成绝对 px 反而会在不同字阶下失调
    #   ③ vh/vw 视口单位       → 视口驱动几何（.shell 撑满一屏、.lightbox 留边）
    #   ④ min(var(--x), Nvw)   → 上界由 token 给，只有视口那一侧是相对的（抽屉宽度）
    EXEMPT_FORMS = (
        (re.compile(r"^\d*\.?\d+em$"), "em 相对字号"),
        (re.compile(r"^\d*\.?\d+v[hw]$"), "vh/vw 视口单位"),
    )

    def exempt_form(v: str):
        for rx, why in EXEMPT_FORMS:
            if rx.match(v):
                return why
        return ""

    out = []
    for rel in ("app/static/css/components.css", "app/static/css/theme.css"):
        path = os.path.join(root, rel)
        if not os.path.isfile(path):
            continue
        raw = open(path, encoding="utf-8").read()
        # 注释换等长空格：保住行号，又不让注释里的数值被扫到
        text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), raw, flags=re.S)
        # 逐条声明地走：切出选择器块 → 切声明 → 只看登记属性
        lineno = 1
        sel = ""
        buf = ""
        in_media = 0
        for ch in text:
            if ch == "\n":
                lineno += 1
            if ch == "{":
                sel = buf.strip()
                buf = ""
                if sel.startswith("@media"):
                    in_media += 1
                continue
            if ch == "}":
                buf = ""
                if in_media:
                    in_media -= 1
                continue
            if ch == ";":
                decl = buf.strip()
                buf = ""
                if ":" not in decl:
                    continue
                prop, _, val = decl.partition(":")
                prop = prop.strip().lower()
                if prop not in REGISTERED:
                    continue
                if any(x in sel for x in EXEMPT_SELECTORS):
                    continue
                # 去掉变量调用后再找裸值
                stripped = re.sub(r"var\([^()]*\)", "", val)
                hits = [h.group(0) for h in BARE.finditer(stripped)]
                hits = [h for h in hits if not BORDER_OK.match(h) and not exempt_form(h)]
                if hits:
                    out.append({
                        "file": rel, "line": lineno, "sel": sel[-60:],
                        "prop": prop, "value": val.strip()[:60], "bare": hits,
                    })
                continue
            buf += ch

    # 裸色值：token 层之外的组件/主题层不许出现 #hex 与 rgba()
    color_hits = []
    for rel in ("app/static/css/components.css", "app/static/css/theme.css"):
        path = os.path.join(root, rel)
        if not os.path.isfile(path):
            continue
        raw = open(path, encoding="utf-8").read()
        text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), raw, flags=re.S)
        for m in re.finditer(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", text):
            color_hits.append({"file": rel, "line": text[:m.start()].count("\n") + 1, "hit": m.group(0)})
    return out, color_hits


def guide_bad(meas: dict) -> dict:
    """给差异表用：每个视口的内容列右边缘差。"""
    out = {}
    for label, m in meas["viewports"].items():
        if not isinstance(m, dict) or "error" in m:
            continue
        c = m.get("col") or {}
        t, b = c.get("top"), c.get("body")
        if not t or not b:
            continue
        out[label] = max(abs(t["left"] - b["left"]), abs(t["right"] - b["right"]))
    return out


def evaluate_p2_4(meas: dict, tol: float = 1.0) -> tuple[list, dict]:
    """断言 = (视口, 项目, 是否通过, 细节)。四组：内容列 / 右轨 / 分段控件 / 页头。"""
    checks = []
    summary = {"colBad": {}, "tailBad": {}, "segBad": [], "headBad": {}, "colMax": 0.0}
    for label, m in meas["viewports"].items():
        if not isinstance(m, dict) or "error" in m:
            checks.append((label, "P2-4 测量", False, str(m)))
            continue

        # (1) 内容列：顶栏内容盒与正文内容盒的左右边缘都该在同一条线上
        c = m.get("col") or {}
        t, b = c.get("top"), c.get("body")
        if not t or not b:
            checks.append((label, "内容列：找得到顶栏 / 正文", False, "缺 .top > .col 或 .body"))
        else:
            dl = round(abs(t["left"] - b["left"]), 1)
            dr = round(abs(t["right"] - b["right"]), 1)
            worst = max(dl, dr)
            summary["colMax"] = max(summary["colMax"], worst)
            ok = worst <= tol
            checks.append((label,
                           f"内容列边线：顶栏 vs 正文 左差 {dl}px 右差 {dr}px（容差 {tol}px）",
                           ok,
                           f"顶栏 l={t['left']} r={t['right']} / 正文 l={b['left']} r={b['right']}"))
            if not ok:
                summary["colBad"][label] = worst

        # (2) 右轨：所有行型的尾巴右边缘落在同一条竖线上
        tails = m.get("tails") or []
        if tails:
            rights = [x["tailRight"] for x in tails]
            spread = round(max(rights) - min(rights), 1)
            ok = spread <= tol
            checks.append((label, f"右轨尾巴列右边缘一致（{len(tails)} 行，散布 {spread}px）", ok,
                           "; ".join(f"{x['kind']}:{x['tailRight']}" for x in tails[:6])))
            if not ok:
                summary["tailBad"][label] = spread
            # 徽章右对齐到固定尾巴列：同一行型里，**自右往左第 N 个**徽章的右边缘必须固定。
            # 不能拿一行内部「左徽章 vs 右徽章」比 —— 并排两个徽章的右边缘天然不同，
            # 那条断言永远红。真正的不变量是「右端被钉住、徽章变宽只往左长」。
            groups = {}
            for x in tails:
                for i, br in enumerate(reversed(x["badgeRights"])):
                    groups.setdefault((x["kind"], i), []).append(br)
            for (kind, idx), vals in sorted(groups.items()):
                if len(vals) < 2:
                    continue
                gspread = round(max(vals) - min(vals), 1)
                if gspread > tol:
                    checks.append((label, f"右轨：{kind} 行自右第 {idx + 1} 个徽章右边缘散布 {gspread}px",
                                   False, f"{len(vals)} 行 → {sorted(set(vals))}"))
                else:
                    checks.append((label, f"右轨：{kind} 行自右第 {idx + 1} 个徽章右边缘钉住"
                                          f"（{len(vals)} 行，散布 {gspread}px）", True, ""))
        else:
            checks.append((label, "右轨：找得到尾巴列 .g-tail", False, "0 行（页面没渲染出来？）"))

        # (3) 分段控件：缝必须为 0，选中前后段宽不许变
        segs = m.get("seg") or []
        if segs:
            worst_gap = max((max(s["gaps"]) if s["gaps"] else 0) for s in segs)
            worst_w = max(s["widthDelta"] for s in segs)
            ok = worst_gap <= 0.5 and worst_w <= 0.5
            checks.append((label,
                           f"阅读状态尺子：{len(segs)} 组，最大段间缝 {worst_gap}px、选中前后段宽最大变化 {worst_w}px",
                           ok, str([s["gaps"] for s in segs[:3]])))
            if not ok:
                summary["segBad"].append((label, worst_gap, worst_w))
        else:
            checks.append((label, "分段控件：找得到 .gstat", False, "0 组"))

        # (4) 页头：入口标记底边 == 章节堆叠底边
        # 只在两列的页头成立（>700px）。≤700px 时 .guide-head 变单列，标记压在堆叠**上面**，
        # 底边对齐本来就不该成立 —— 那时标记用自己的 --h-mark-narrow 高度，几何是另一回事。
        h = m.get("head")
        if h:
            if h.get("stacked"):
                checks.append((label, f"页头：单列堆叠（标记 {h['mark']['h']}px 在堆叠上方），"
                                      f"底边对齐不适用", True, ""))
            else:
                dl = h["delta"]
                ok = dl <= tol
                checks.append((label, f"页头：标记底边 vs 章节堆叠底边 差 {dl}px（容差 {tol}px）", ok,
                               f"mark h={h['mark']['h']} stack h={h['stack']['h']}"))
                if not ok:
                    summary["headBad"][label] = dl
    return checks, summary


# ------------------------------------------------------------------ 主流程
def parse_viewports(s: str) -> list:
    out = []
    for part in s.split(","):
        part = part.strip()
        if not part:
            continue
        w, h = part.lower().split("x")
        out.append((int(w), int(h)))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--viewports", default="1366x629,1366x768,1366x900")
    ap.add_argument("--frac-tol", type=float, default=6.0, help="分式中心偏移阈值 px")
    ap.add_argument("--page", default=PAGE)
    ap.add_argument("--base-ref", default="", help="改前版本（git ref）；给了就并排出差异表")
    ap.add_argument("--json-out", default="", help="把两个站点的原始测量写成 JSON")
    ap.add_argument("--p24-viewports", default="1280x900,1440x900,1600x900,1920x900",
                    help="P2-4 内容列对齐的视口档 —— 必须扫到 1600 以上，宽视口才暴露差值")
    ap.add_argument("--p24-tol", type=float, default=1.0, help="P2-4 边线容差 px")
    args = ap.parse_args()

    page = args.page
    viewports = parse_viewports(args.viewports)
    p24_viewports = parse_viewports(args.p24_viewports)
    browser = find_browser()
    if not browser:
        print("[环境] 找不到 Edge / Chrome。")
        return 2
    if not os.path.isfile(CDP_JS):
        print(f"[环境] 缺少驱动 {CDP_JS}")
        return 2
    print(f"[环境] 浏览器 {browser}")
    print(f"[环境] 视口   {', '.join(f'{w}x{h}' for w, h in viewports)}   页面 {page}")
    print(f"[环境] P2-4   {', '.join(f'{w}x{h}' for w, h in p24_viewports)}   页面 {P24_PAGE}")

    tmp = os.path.join(tempfile.gettempdir(), "dic_layout_regression")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)

    profile = os.path.join(tmp, "edge-profile")
    debug_port = free_port()
    servers, worktree, browser_proc = [], None, None
    try:
        browser_proc = start_browser(browser, profile, debug_port)
        if not wait_cdp(debug_port):
            print("[环境] 无头 Edge 的 CDP 起不来。")
            return 2

        # ---- 改后（当前工作树）
        db_after = os.path.join(tmp, "after.db")
        if not snapshot_db(db_after):
            print("[环境] 真库不存在，用空库（页面全部读资料层，结论仍成立）。")
        port_after = free_port()
        servers.append(start_server(ROOT, port_after, db_after))
        if not wait_up(port_after):
            print("[环境] 改后服务起不来。")
            return 2
        after = measure_site(port_after, viewports, debug_port, page)
        after24 = measure_guide(port_after, p24_viewports, debug_port)

        base = None
        base24 = None
        if args.base_ref:
            worktree = os.path.join(tmp, "base-wt")
            r = subprocess.run(["git", "worktree", "add", "--detach", worktree, args.base_ref],
                               cwd=ROOT, capture_output=True)
            if r.returncode != 0:
                print("[改前] git worktree 失败：" + r.stderr.decode("utf-8", "replace")[-300:])
                return 2
            db_base = os.path.join(tmp, "base.db")
            snapshot_db(db_base)
            port_base = free_port()
            servers.append(start_server(worktree, port_base, db_base))
            if not wait_up(port_base):
                print("[环境] 改前服务起不来。")
                return 2
            base = measure_site(port_base, viewports, debug_port, page)
            base24 = measure_guide(port_base, p24_viewports, debug_port)
    finally:
        for s in servers:
            s.terminate()
            try:
                s.wait(timeout=10)
            except subprocess.TimeoutExpired:
                s.kill()
        if browser_proc:
            browser_proc.terminate()
        if worktree:
            subprocess.run(["git", "worktree", "remove", "--force", worktree], cwd=ROOT, capture_output=True)
            subprocess.run(["git", "worktree", "prune"], cwd=ROOT, capture_output=True)

    checks, summary = evaluate(after, args.frac_tol)
    c24, s24 = evaluate_p2_4(after24, args.p24_tol)
    bare, bare_color = style_contract(ROOT)

    print("\n=== 改后（当前工作树）===")
    for label, name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}  {name}" + (f"  → {detail}" if detail and not ok else ""))

    print(f"\n=== P2-4 对齐基线（{P24_PAGE}）===")
    for label, name, ok, detail in c24:
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}  {name}" + (f"  → {detail}" if detail and not ok else ""))

    print("\n=== 样式契约（静态：登记属性不许裸值）===")
    if not bare and not bare_color:
        print("  [PASS] 组件层/主题层在登记属性里没有裸长度、也没有裸色值")
    for b in bare:
        print(f"  [FAIL] {b['file']}:{b['line']}  {b['sel']}  {b['prop']}: {b['value']}  → 裸值 {b['bare']}")
    for b in bare_color:
        print(f"  [FAIL] {b['file']}:{b['line']}  裸色值 {b['hit']}")

    if base is not None or base24 is not None:
        print(f"\n=== 改前（{args.base_ref}）vs 改后 差异表 ===")
        if base is not None:
            bn, an = nav_bad(base), nav_bad(after)
            bf, af = frac_summary(base), frac_summary(after)
            rows = [
                ("侧栏不可达项（按视口，0 为全绿）", bn, an),
                ("分式中心最大偏移 px", bf["max"], af["max"]),
                ("量到的分式个数", bf["n"], af["n"]),
            ]
            for name, b, a in rows:
                mark = "  " if b == a else "Δ "
                print(f"  {mark}{name}:  改前 {b}   改后 {a}")
            b_over = {l: m.get("docOver") for l, m in base["viewports"].items() if isinstance(m, dict)}
            a_over = {l: m.get("docOver") for l, m in after["viewports"].items() if isinstance(m, dict)}
            print(f"    docOver:  改前 {b_over}   改后 {a_over}")
        if base24 is not None:
            # 这一行就是本次改动的验收数字：内容列右边缘差，宽视口下从 42/202/522 压到容差内
            b24, a24 = guide_bad(base24), guide_bad(after24)
            keys = [l for l in b24 if l in a24] or list(a24)
            for l in keys:
                b, a = b24.get(l), a24.get(l)
                mark = "  " if b == a else "Δ "
                print(f"  {mark}内容列边线最大差 {l} px:  改前 {b}   改后 {a}")
            b_seg = max((max(max(x["gaps"]) if x["gaps"] else 0, x["widthDelta"])
                         for v in base24["viewports"].values() if isinstance(v, dict) and v.get("seg")
                         for x in v["seg"]), default=None)
            a_seg = max((max(max(x["gaps"]) if x["gaps"] else 0, x["widthDelta"])
                         for v in after24["viewports"].values() if isinstance(v, dict) and v.get("seg")
                         for x in v["seg"]), default=None)
            mark = "  " if b_seg == a_seg else "Δ "
            print(f"  {mark}分段控件最大缝/宽变 px:  改前 {b_seg}   改后 {a_seg}")
            b_head = {l: round(v["head"]["delta"], 1) for l, v in base24["viewports"].items()
                      if isinstance(v, dict) and v.get("head")}
            a_head = {l: round(v["head"]["delta"], 1) for l, v in after24["viewports"].items()
                      if isinstance(v, dict) and v.get("head")}
            print(f"  {'  ' if b_head == a_head else 'Δ '}页头标记/堆叠底边差:  改前 {b_head}   改后 {a_head}")

    if args.json_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_out)), exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"base": base, "after": after, "base24": base24, "after24": after24,
                       "viewports": viewports, "p24_viewports": p24_viewports,
                       "style_bare": bare, "style_bare_color": bare_color},
                      f, ensure_ascii=False, indent=2)
        print(f"\n[写出] {args.json_out}")

    nfail = sum(1 for _, _, ok, _ in checks if not ok)
    n24fail = sum(1 for _, _, ok, _ in c24 if not ok)
    nfail += n24fail
    # 静态契约每条失败都算一条红：裸值可以一次冒出一堆，宁可让闸门响
    nfail += len(bare) + len(bare_color)
    print(f"\n[汇总] 改后 {len(checks) - sum(1 for _, _, ok, _ in checks if not ok)}/{len(checks)} 通过"
          f"；P2-4 {len(c24) - n24fail}/{len(c24)} 通过"
          f"；样式契约 {'通过' if not (bare or bare_color) else f'{len(bare) + len(bare_color)} 条裸值'}"
          f"；分式最大偏移 {summary['fracMax']}px")
    if after.get("pageErrors"):
        print(f"[警告] 页面报错 {len(after['pageErrors'])} 条：{after['pageErrors'][:2]}")
        nfail += 1
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())