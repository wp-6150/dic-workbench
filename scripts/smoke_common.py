#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""端到端自检 · 公共层（起服务 / 等健康检查 / 发请求 / 读文本 + PASS/FAIL 计数）。

从 smoke_api.py 抽出来的：起服务、等健康检查、发一个不跟随重定向的请求、读文本。
计数（PASS / FAIL / FAILURES）也住在这里 —— 断言分散在 smoke_static / smoke_runtime
里，但计数只能有一份，主脚本从本模块读结论。

注意：check() 改的是本模块的 PASS/FAIL，主脚本不能 from-import 这两个数
（那只是快照），要 import smoke_common as sc 之后读 sc.PASS / sc.FAIL。
"""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
DATA = os.path.join(ROOT, "data")
TMP = os.path.join(ROOT, "scripts", "_smoke_tmp")
PY = sys.executable

PASS = FAIL = 0
FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> bool:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        FAILURES.append(name)
        print(f"  [FAIL] {name}  {detail}")
    return bool(cond)


# ----------------------------------------------------------------- 服务
def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_server(port: int) -> subprocess.Popen:
    # 每次自检都从空库开始：临时库留在原地会让第二次跑出「attempt=2」，结论不可复现
    if os.path.isdir(TMP):
        import shutil
        shutil.rmtree(TMP, ignore_errors=True)
    os.makedirs(TMP, exist_ok=True)
    env = dict(os.environ)
    env["DIC_DB_PATH"] = os.path.join(TMP, "dic.db")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    log = open(os.path.join(TMP, "server.log"), "w", encoding="utf-8")
    proc = subprocess.Popen(
        [PY, os.path.join(APP, "server.py"), "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    return proc


def wait_up(port: int, timeout: float = 40.0) -> bool:
    url = f"http://127.0.0.1:{port}/api/health"
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """页面路由是 RedirectResponse（/pipeline → /#a-flow），自检要看状态码本身。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        return None


_OPENER = urllib.request.build_opener(NoRedirect)


def call(port: int, path: str, method: str = "GET", body=None):
    """返回 (状态码, 解析后的 body 或原文)。4xx/3xx 不抛异常，交给断言判。"""
    url = f"http://127.0.0.1:{port}{path}"
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with _OPENER.open(req, timeout=15) as r:
            raw = r.read().decode("utf-8", "replace")
            code = r.status
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        code = e.code
    except Exception as e:  # 连不上 = 服务没起来
        return 0, str(e)
    try:
        return code, json.loads(raw)
    except Exception:
        return code, raw


# ----------------------------------------------------------------- 静态断言
def read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def grep_count(path: str, needle: str) -> int:
    return sum(1 for line in read(path).splitlines() if needle in line)
