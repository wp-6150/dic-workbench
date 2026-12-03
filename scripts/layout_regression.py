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
拆分后：环境层 scripts/layout_env.py、测量 scripts/layout_measure.py、判定 scripts/layout_checks.py；
本文件只留命令行入口 main()、参数解析、结论汇总与退出码。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

from layout_checks import (evaluate, evaluate_p2_4, frac_summary, guide_bad,
                           nav_bad, style_contract)
from layout_env import (CDP_JS, ROOT, find_browser, free_port, run_cdp,
                        snapshot_db, start_browser, start_server, wait_cdp,
                        wait_up)
from layout_measure import P24_PAGE, measure_guide, measure_site

PAGE = "#a-terms"  # 既有完整侧栏，又有带 \frac 的公式（t18 / t05）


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

    # 不要用 tempfile.gettempdir()：这台机器上它会退回当前目录，把浏览器的 profile
    # （几百个缓存文件）铺进仓库根，还差点被 git 一起提交（2026-12-03 实际踩到）。
    tmp = os.path.join(ROOT, "out", "_test_tmp", "layout-regression")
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
    p24_ok = not (after24 or {}).get("missing")
    c24, s24 = evaluate_p2_4(after24, args.p24_tol) if p24_ok else ([], {})
    bare, bare_color = style_contract(ROOT)

    print("\n=== 改后（当前工作树）===")
    for label, name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}  {name}" + (f"  → {detail}" if detail and not ok else ""))

    print(f"\n=== P2-4 对齐基线（{P24_PAGE}）===")
    if not p24_ok:
        print(f"  [跳过] {P24_PAGE} 视图已下线（迭代24 把毕业设计指导页并进概览，index.html 里没有 #v-guide）")
        print("         要恢复这套对齐基线，先把该视图加回 index.html —— 否则量到的只是空壳，红的是空壳不是回归。")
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
        if base24 is not None and not base24.get("missing"):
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
    p24txt = f"P2-4 {len(c24) - n24fail}/{len(c24)} 通过" if p24_ok else "P2-4 跳过（页面已下线）"
    print(f"\n[汇总] 改后 {len(checks) - sum(1 for _, _, ok, _ in checks if not ok)}/{len(checks)} 通过"
          f"；{p24txt}"
          f"；样式契约 {'通过' if not (bare or bare_color) else f'{len(bare) + len(bare_color)} 条裸值'}"
          f"；分式最大偏移 {summary['fracMax']}px")
    if after.get("pageErrors"):
        print(f"[警告] 页面报错 {len(after['pageErrors'])} 条：{after['pageErrors'][:2]}")
        nfail += 1
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
