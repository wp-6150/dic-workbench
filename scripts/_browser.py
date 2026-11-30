# -*- coding: utf-8 -*-
"""真浏览器测试的公共底盘（2026-11-29 从 test_reading.py 抽出）。

两个测试脚本（test_reading / test_labs）都要做同样四件事：确认服务在跑、确认无头 Edge
在跑、把一串操作交给 cdp.js、把结果按「通过/失败」打印。放这里只写一遍。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT_WEB = 8000
PORT_CDP = 9333
EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def say(msg):
    print(msg)
    sys.stdout.flush()


class Checks:
    def __init__(self):
        self.items = []

    def add(self, name, passed, detail=""):
        self.items.append((name, bool(passed), detail))
        say("  %s %s%s" % ("[通过]" if passed else "[失败]", name,
                           ("  —— " + detail) if detail else ""))

    def summary(self):
        bad = [x for x in self.items if not x[1]]
        say("")
        say("[小结] 通过 %d 条，失败 %d 条" % (len(self.items) - len(bad), len(bad)))
        return 0 if not bad else 1


def port_open(port):
    s = socket.socket()
    s.settimeout(0.4)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def wait_http(url, seconds=25):
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def ensure_server():
    if port_open(PORT_WEB):
        say("[服务] 已在 127.0.0.1:%d 上跑" % PORT_WEB)
        return None
    say("[服务] 没在跑，自己起一个（跑完关掉）")
    py = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
    if not os.path.isfile(py):
        py = sys.executable
    tmpdir = os.path.join(ROOT, "out", "_test_tmp")
    os.makedirs(tmpdir, exist_ok=True)
    log = open(os.path.join(tmpdir, "dic-test-server.log"), "w", encoding="utf-8")
    proc = subprocess.Popen([py, "app/server.py", "--port", str(PORT_WEB)], cwd=ROOT,
                            stdout=log, stderr=subprocess.STDOUT)
    if not wait_http("http://127.0.0.1:%d/" % PORT_WEB):
        proc.terminate()
        raise SystemExit("[失败] 服务起不来，看 %s" % log.name)
    return proc


def edge_exe():
    for p in EDGE_CANDIDATES:
        if os.path.isfile(p):
            return p
    return None


def ensure_browser():
    if port_open(PORT_CDP):
        say("[浏览器] CDP %d 端口已开，复用" % PORT_CDP)
        return None
    exe = edge_exe()
    if not exe:
        raise SystemExit("[失败] 找不到 msedge.exe")
    profile = os.path.join(tempfile.gettempdir(), "dic-test-edge-%d" % int(time.time()))
    say("[浏览器] 起无头 Edge（临时 profile）")
    proc = subprocess.Popen([exe, "--headless=new", "--disable-gpu",
                             "--remote-debugging-port=%d" % PORT_CDP,
                             "--user-data-dir=" + profile, "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + 20
    while time.time() < end and not port_open(PORT_CDP):
        time.sleep(0.3)
    if not port_open(PORT_CDP):
        proc.terminate()
        raise SystemExit("[失败] 无头 Edge 没起来")
    return proc


def run_ops(ops):
    cfg = {"port": PORT_CDP, "ops": ops}
    # 这台机器没有 /tmp，tempfile.gettempdir() 会退回当前目录，把临时文件丢进仓库 ——
    # 实测在仓库根留下 dic-browser-ops.json / dic-test-server.log。统一放到 out/_test_tmp。
    tmpdir = os.path.join(ROOT, "out", "_test_tmp")
    os.makedirs(tmpdir, exist_ok=True)
    path = os.path.join(tmpdir, "dic-browser-ops.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False)
    r = subprocess.run(["node", os.path.join(ROOT, "scripts", "cdp.js"), path],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0 or not r.stdout.strip():
        raise SystemExit("[失败] cdp.js 跑不动：%s\n%s" % (r.stdout[-800:], r.stderr[-800:]))
    return json.loads(r.stdout)


def ev(res, label):
    """res 是 cdp.js 的一整包 {results, pageErrors}；按 label 取回页面里返回值。"""
    results = res.get("results") if isinstance(res, dict) else res
    for x in results or []:
        if x.get("op") == "eval" and x.get("label") == label:
            return x.get("value")
    return None


def api(path, method="GET", body=None):
    url = "http://127.0.0.1:%d%s" % (PORT_WEB, path)
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))
