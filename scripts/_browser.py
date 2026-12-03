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


def ensure_service(port, argv, health="/", seconds=40):
    """没在跑就自己起一个，跑完由调用方 terminate；在跑就复用（用户正在用的服务不许动）。

    两个网页（工作台 8770 / 采集台 8321）都要这套，所以只写一遍 —— 以前每个测试脚本
    各抄一份，改一处就得改三处。
    """
    if port_open(port):
        say("[服务] %d 已在跑，复用" % port)
        return None
    say("[服务] %d 没在跑，自己起一个（跑完关掉）" % port)
    py = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
    if not os.path.isfile(py):
        py = sys.executable
    tmpdir = os.path.join(ROOT, "out", "_test_tmp")
    os.makedirs(tmpdir, exist_ok=True)
    log = open(os.path.join(tmpdir, "dic-test-%d.log" % port), "w", encoding="utf-8")
    proc = subprocess.Popen([py] + list(argv), cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    if not wait_http("http://127.0.0.1:%d%s" % (port, health), seconds):
        proc.terminate()
        raise SystemExit("[失败] %d 起不来，看 %s" % (port, log.name))
    return proc


def ensure_server():
    """工作台（app/server.py）。留这个名字是因为 test_reading / test_labs 都在用它。"""
    return ensure_service(PORT_WEB, ["app/server.py", "--port", str(PORT_WEB)])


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
    # 不要用 tempfile.gettempdir()：这台机器上它会退回当前目录，把浏览器 profile
    # （几十 MB、上千个文件）丢进仓库根，跑一次测试就多两个 dic-test-edge-* 目录。
    profile = os.path.join(ROOT, "out", "_test_tmp", "edge-%d" % int(time.time()))
    say("[浏览器] 起无头 Edge（临时 profile）")
    # --no-sandbox：本机 Edge 158 的渲染进程在当前登录令牌下起不来（沙箱初始化失败），
    # 症状是 WS 连上了、Browser.getVersion 也答得出来，但 Page.enable / Runtime.enable 一律超时。
    # 实测同一台机加这个开关立刻正常（2026-12-02）。测试用浏览器只开本地页面，不装沙箱不影响结论。
    proc = subprocess.Popen([exe, "--headless=new", "--disable-gpu", "--no-sandbox",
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
