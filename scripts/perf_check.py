#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""DIC 课设工作台 · 首屏耗时预算（P3-2）

为什么要有这个
--------------
讲义的 `.docx` 导进来以后，`#docs` 那一页会同时渲染几百个公式
（实测一份真实讲义：**346 个 `.fx-wrap` / 179 个矩阵 / 52 个分式**）。
那是全站最重的一页，而它此前**只有一个模糊的感觉**："打开好像有点慢"。
"有点慢"不是指标 —— 这个脚本把它变成一个能在 CI/交接时复跑的数。

它做两件事：
  ① （可选）往**影子库**里塞一份**压测用**讲义（`--fixture N`，默认按 346 个公式造）；
  ② 打开页面、等 `readyState === 'complete'`，读 `PerformanceNavigationTiming`，
     再隔 400ms 数一次 `.fx-wrap`，确认公式已经渲完、没有继续增长；
  ③ 断预算：DCL / load 超上限即红。

**压测讲义是构造数据，不是真实讲义**（红线要求"不许编内容"指的是产物里的名词卡；
这里是拿影子库做负载夹具，用完即弃，不写进 `data/`、不碰真 `dic.db`）。

用法
----
    .\\.venv\\Scripts\\python.exe scripts\\perf_check.py
    .\\.venv\\Scripts\\python.exe scripts\\perf_check.py --page "#overview" --fixture 0
    .\\.venv\\Scripts\\python.exe scripts\\perf_check.py --budget-dcl 1500 --budget-load 3000

退出码：0 全绿 / 1 超预算 / 2 环境不满足。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import layout_regression as lx  # noqa: E402  （复用起服务 / 起浏览器 / 跑 CDP 的那套）

ROOT = lx.ROOT

# 读页面耗时。等 load 事件真的到齐再读，否则 loadEventEnd 会是 0。
PERF_JS = r"""
(async () => {
  if (document.readyState !== 'complete') {
    await new Promise((res) => {
      const t = setTimeout(res, 5000);
      addEventListener('load', () => { clearTimeout(t); res(); }, { once: true });
      setTimeout(() => { if (document.readyState === 'complete') { clearTimeout(t); res(); } }, 50);
    });
  }
  const nav = performance.getEntriesByType('navigation')[0] || {};
  const R = (v) => (v ? Math.round(v) : null);
  const c1 = document.querySelectorAll('.fx-wrap').length;
  await new Promise((r) => setTimeout(r, 400));
  const c2 = document.querySelectorAll('.fx-wrap').length;
  return {
    responseEnd: R(nav.responseEnd),
    dcl: R(nav.domContentLoadedEventEnd),
    load: R(nav.loadEventEnd),
    domNodes: document.getElementsByTagName('*').length,
    fx1: c1, fx2: c2,
    htmlKB: Math.round(document.documentElement.outerHTML.length / 1024),
  };
})()
"""


def build_fixture(n_formula: int) -> str:
    """造一份压测讲义：小节标题 + 真实公式（取自 data/terms.json），凑到 n_formula 个公式。

    只用真公式、不做非线性排版技巧 —— 要的是"渲染量"，不是"内容质量"。
    """
    with open(os.path.join(ROOT, "data", "terms.json"), encoding="utf-8") as f:
        terms = json.load(f)
    formulas = [t["formula"] for t in terms if t.get("formula")] or [r"x=\frac{a}{b}"]
    lines = ["# 压测讲义（构造数据 · 影子库专用）", ""]
    per_sec, i, sec = 8, 0, 0
    while i < n_formula:
        sec += 1
        lines += [f"## 9.{sec} 压测小节 {sec}", "",
                  "这一段是负载夹具：只为把公式渲染量堆到目标值，不代表任何教学内容。", ""]
        for _ in range(per_sec):
            if i >= n_formula:
                break
            lines.append(f"$${formulas[i % len(formulas)]}$$")
            i += 1
        lines.append("")
    return "\n".join(lines)


def seed_handout(db: str, title: str, body: str, part: str = "A") -> None:
    c = sqlite3.connect(db)
    try:
        with c:
            c.execute("DELETE FROM handout WHERE id='ho-fixture'")
            c.execute(
                "INSERT INTO handout(id,seq,title,part,body,files,author,created_at,updated_at)"
                " VALUES('ho-fixture',9999,?,?,?,'[]','压测夹具','2026-10-07','2026-10-07')",
                (title, part, body))
    finally:
        c.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--page", default="#docs")
    ap.add_argument("--fixture", type=int, default=346, help="压测讲义里的公式数；0 表示不塞夹具")
    ap.add_argument("--budget-dcl", type=float, default=1500.0, help="DOMContentLoaded 上限 ms")
    ap.add_argument("--budget-load", type=float, default=3000.0, help="load 上限 ms")
    ap.add_argument("--min-fx", type=int, default=-1, help="公式数下限；默认 = fixture 的 0.9")
    ap.add_argument("--json-out", default="")
    args = ap.parse_args()

    min_fx = args.min_fx if args.min_fx >= 0 else int(args.fixture * 0.9)

    browser = lx.find_browser()
    if not browser:
        print("[环境] 找不到 Edge / Chrome。")
        return 2

    tmp = os.path.join(tempfile.gettempdir(), "dic_perf_check")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp, exist_ok=True)
    db = os.path.join(tmp, "perf.db")
    if not lx.snapshot_db(db):
        # 没真库就现建一个空库（服务端 init_db 会建表）
        sqlite3.connect(db).close()

    fixture_chars = 0
    if args.fixture > 0:
        body = build_fixture(args.fixture)
        fixture_chars = len(body)
        # 表要先存在：起一次服务即可建表；这里直接借 db.init_db
        sys.path.insert(0, os.path.join(ROOT, "app"))
        os.environ["DIC_DB_PATH"] = db
        import db as _db
        _db.init_db()
        seed_handout(db, "压测讲义（构造数据）", body)

    profile = os.path.join(tmp, "edge-profile")
    debug_port = lx.free_port()
    server = None
    proc = None
    try:
        proc = lx.start_browser(browser, profile, debug_port)
        if not lx.wait_cdp(debug_port):
            print("[环境] 无头 Edge 的 CDP 起不来。")
            return 2
        port = lx.free_port()
        server = lx.start_server(ROOT, port, db)
        if not lx.wait_up(port):
            print("[环境] 服务起不来。")
            return 2

        ops = [
            {"op": "viewport", "width": 1440, "height": 900},
            {"op": "goto", "url": f"http://127.0.0.1:{port}/{args.page}", "settle": 1200},
            {"op": "eval", "label": "perf", "js": PERF_JS, "await": True},
        ]
        res = lx.run_cdp(debug_port, ops)
        perf = next((r.get("value") for r in res.get("results", [])
                     if r.get("op") == "eval" and r.get("label") == "perf"), None)
        if not isinstance(perf, dict):
            print("[环境] 没量到耗时：" + json.dumps(res, ensure_ascii=False)[:300])
            return 2
    finally:
        if server:
            server.terminate()
        if proc:
            proc.terminate()

    print(f"[环境] 页面 {args.page} · 视口 1440x900 · 夹具公式 {args.fixture} 个"
          f"（{fixture_chars} 字）")
    print(f"  响应结束   responseEnd  {perf['responseEnd']} ms")
    print(f"  DOM 就绪   DCL          {perf['dcl']} ms   （上限 {args.budget_dcl:g}）")
    print(f"  完全加载   load         {perf['load']} ms   （上限 {args.budget_load:g}）")
    print(f"  DOM 节点   {perf['domNodes']} 个 · 页面 HTML {perf['htmlKB']} KB")
    print(f"  公式渲染   {perf['fx1']} → {perf['fx2']} 个（两次采样相同才算渲完）")

    fails = []
    if perf["dcl"] is None or perf["dcl"] > args.budget_dcl:
        fails.append(f"DCL {perf['dcl']}ms > 上限 {args.budget_dcl:g}ms")
    if perf["load"] is None or perf["load"] > args.budget_load:
        fails.append(f"load {perf['load']}ms > 上限 {args.budget_load:g}ms")
    if perf["fx2"] < min_fx:
        fails.append(f"公式只渲出 {perf['fx2']} 个 < 期望 ≥{min_fx}（夹具没生效？）")
    if perf["fx1"] != perf["fx2"]:
        fails.append(f"公式数还在长（{perf['fx1']} → {perf['fx2']}）＝ 首屏没渲完")

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"page": args.page, "fixture": args.fixture, "perf": perf}, f,
                      ensure_ascii=False, indent=2)
        print(f"[写出] {args.json_out}")

    if fails:
        print("\n[FAIL] 超预算：")
        for f in fails:
            print("  ×", f)
        return 1
    print("\n[PASS] 首屏在预算内")
    return 0


if __name__ == "__main__":
    sys.exit(main())