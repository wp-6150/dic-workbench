#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""布局回归 · 环境层（找浏览器 / 挑端口 / 起临时服务 / 快照库 / 跑 cdp.js）。

从 layout_regression.py 抽出来的「不判定」的那一半：把环境支起来，把一个 ops 列表
丢给 scripts/cdp.js 跑回 JSON。阈值与判定在 layout_checks.py，汇总与退出码在主脚本。

scripts/perf_check.py 用 import layout_regression as lx 复用这里的
ROOT / find_browser / free_port / snapshot_db / start_browser / wait_cdp /
start_server / run_cdp —— 主脚本把这些名字原样再导出一遍，改名会打断它。
"""
from __future__ import annotations

import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CDP_JS = os.path.join(ROOT, "scripts", "cdp.js")

EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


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
        # --no-sandbox 见 _browser.ensure_browser 里的同一条注释：本机 Edge 158 渲染进程
        # 在当前登录令牌下起不来，表现为 Page.enable 超时（WS 与 Browser 域都正常）。
        [browser, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-first-run",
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
