#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""DIC 课设工作台 · 断点截图（无头 Edge）

用途：验收 15「4 档断点复测」与 4.3「改 index.html 影响全部路由页，留新旧对照」。
本脚本只做一件事：按给定宽度把**真页面**截成 PNG，不做判断 —— 判定留给人看图。

用法（在项目根 `DIC课设工作台` 下跑）：
    .\\.venv\\Scripts\\python.exe scripts\\shot_ui.py
    .\\.venv\\Scripts\\python.exe scripts\\shot_ui.py --port 8771 --out D:\\Temp\\dic_shots
    .\\.venv\\Scripts\\python.exe scripts\\shot_ui.py --pages overview,a-flow --widths 1080,700

服务：默认打 http://127.0.0.1:8770；若没人在跑，本脚本会自己起一个（真 dic.db，
页面全是只读 GET，不会写记录层），跑完关掉。也可以用 `--no-start` 要求它别自己起。

为什么写到 ASCII 目录：Edge 的 `--screenshot=` 传中文路径不稳，默认落在 D:\\Temp\\dic_shots，
再由人（或下面的 copy 提示）搬进 `out/迭代08-自检失败项修复/evidence/`。

退出码：0 全部截到 / 1 有缺 / 2 环境不满足（找不到 Edge）。
"""
from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]

# 4 档既有断点（css 里的 1080 / 880 / 760 / 700），外加 1440（看分栏对照）、
# 1081（分栏那一档的第一像素）、390（手机参考）。
WIDTHS_ALL = [("1440", 1440), ("1081", 1081), ("1080", 1080), ("880", 880),
              ("760", 760), ("700", 700), ("390", 390)]

PAGES = {
    "overview": ("#overview", WIDTHS_ALL),
    "a-flow": ("#a-flow", [("1081", 1081), ("1080", 1080), ("880", 880), ("700", 700)]),
    "a-terms": ("#a-terms", [("1080", 1080), ("700", 700)]),
}


def find_browser() -> str | None:
    for p in EDGE_CANDIDATES:
        if p and os.path.isfile(p):
            return p
    return None


def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.4)
        return s.connect_ex(("127.0.0.1", port)) == 0


def wait_health(port: int, seconds: float = 20.0) -> bool:
    end = time.time() + seconds
    url = f"http://127.0.0.1:{port}/api/health"
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def shot(browser: str, url: str, out_png: str, width: int, height: int,
         profile: str, budget: int) -> tuple[bool, str]:
    if os.path.exists(out_png):
        os.remove(out_png)
    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        f"--user-data-dir={profile}",
        f"--window-size={width},{height}",
        f"--virtual-time-budget={budget}",
        f"--screenshot={out_png}",
        url,
    ]
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=90)
    except subprocess.TimeoutExpired:
        return False, "超时"
    if os.path.exists(out_png) and os.path.getsize(out_png) > 0:
        return True, f"{os.path.getsize(out_png) // 1024} KB"
    tail = (p.stderr or b"").decode("utf-8", "replace").strip().splitlines()
    return False, (tail[-1] if tail else f"退出码 {p.returncode}，没生成文件")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--out", default=r"D:\Temp\dic_shots")
    ap.add_argument("--pages", default="overview,a-flow,a-terms")
    ap.add_argument("--widths", default="")
    ap.add_argument("--budget", type=int, default=4000, help="virtual-time-budget 毫秒")
    ap.add_argument("--no-start", action="store_true", help="不在 8770 时自己起服务")
    args = ap.parse_args()

    browser = find_browser()
    if not browser:
        print("[环境] 找不到 Edge / Chrome，没法截图。")
        return 2
    print(f"[环境] 浏览器 : {browser}")
    print(f"[环境] 项目根 : {ROOT}")

    server = None
    if port_open(args.port):
        print(f"[服务] {args.port} 已经有人在跑，直接用。")
    else:
        if args.no_start:
            print(f"[服务] {args.port} 没人在跑，--no-start 要求不自己起 → 退出。")
            return 2
        print(f"[服务] {args.port} 没人在跑，自己起一个（真 dic.db，只读页面）…")
        log = open(os.path.join(tempfile.gettempdir(), "dic_shot_server.log"), "ab")
        server = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "app", "server.py"), "--port", str(args.port)],
            cwd=ROOT, stdout=log, stderr=log,
        )
        if not wait_health(args.port):
            print("[服务] 起了 20 秒还没活着，放弃。日志在 %TEMP%\\dic_shot_server.log")
            server.kill()
            return 2
        print("[服务] 活着了。")

    os.makedirs(args.out, exist_ok=True)
    profile = os.path.join(tempfile.gettempdir(), "dic_shot_profile")
    shutil.rmtree(profile, ignore_errors=True)

    want_pages = [p.strip() for p in args.pages.split(",") if p.strip()]
    forced = {w.strip() for w in args.widths.split(",") if w.strip()}

    ok = bad = 0
    rows = []
    try:
        for name in want_pages:
            if name not in PAGES:
                print(f"[跳过] 不认识的页面 {name}（只有 {', '.join(PAGES)}）")
                continue
            frag, widths = PAGES[name]
            for label, w in widths:
                if forced and label not in forced:
                    continue
                h = 844 if w < 500 else 900
                out_png = os.path.join(args.out, f"{name}-{label}.png")
                url = f"http://127.0.0.1:{args.port}/{frag}"
                good, info = shot(browser, url, out_png, w, h, profile, args.budget)
                rows.append((f"{name}-{label}", f"{w}x{h}", "OK" if good else "FAIL", info))
                ok += 1 if good else 0
                bad += 0 if good else 1
                print(f"  [{'OK ' if good else 'FAIL'}] {name}-{label}.png  {w}x{h}  {info}")
    finally:
        if server:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
            print("[服务] 已关掉自己起的服务。")

    print()
    print(f"[汇总] 截到 {ok} 张 / 失败 {bad} 张 → {args.out}")
    if ok:
        print("[提醒] 判定不要看文件大小，要一张张看图：")
        print("       窄屏 ≤880 看侧栏是否变成顶排、≤700 看抽屉与遮罩是否只在点开时出现、")
        print("       ≥1081 看流程页右侧分栏是否并排（≤1080 要落回上下）。")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
