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
    args = ap.parse_args()

    page = args.page
    viewports = parse_viewports(args.viewports)
    browser = find_browser()
    if not browser:
        print("[环境] 找不到 Edge / Chrome。")
        return 2
    if not os.path.isfile(CDP_JS):
        print(f"[环境] 缺少驱动 {CDP_JS}")
        return 2
    print(f"[环境] 浏览器 {browser}")
    print(f"[环境] 视口   {', '.join(f'{w}x{h}' for w, h in viewports)}   页面 {PAGE}")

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

        base = None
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

    print("\n=== 改后（当前工作树）===")
    for label, name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}  {name}" + (f"  → {detail}" if detail and not ok else ""))

    if base is not None:
        print(f"\n=== 改前（{args.base_ref}）vs 改后 差异表 ===")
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

    if args.json_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_out)), exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"base": base, "after": after, "viewports": viewports}, f, ensure_ascii=False, indent=2)
        print(f"\n[写出] {args.json_out}")

    nfail = sum(1 for _, _, ok, _ in checks if not ok)
    print(f"\n[汇总] 改后 {len(checks) - nfail}/{len(checks)} 通过；分式最大偏移 {summary['fracMax']}px")
    if after.get("pageErrors"):
        print(f"[警告] 页面报错 {len(after['pageErrors'])} 条：{after['pageErrors'][:2]}")
        nfail += 1
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())