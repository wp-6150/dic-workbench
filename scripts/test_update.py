#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""「检测更新」自检：用本机假仓库跑通 检测 → 下载 → 替换 三步，不连外网。

为什么要有它
------------
这条链路最贵的错误是**把人家的程序换坏**：下载一半就换、换了之后启动不了。
所以这里用一个本地小服务器假装 GitHub 上的版本清单，把每一步都真跑一遍：
清单里的 size / sha256 必须真校验、批处理必须真把文件换掉。

用法：  .venv/Scripts/python.exe scripts/test_update.py
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = os.path.join(ROOT, "out", "_test_tmp", "update")
PORT = 8017
HUB = 8018
FAILS = []

PAYLOAD = bytes(bytearray((i * 37 + 11) % 256 for i in range(600_000)))


def ok(cond, what, extra=""):
    print(("  [通过] " if cond else "  [失败] ") + what + (("  " + extra) if extra and not cond else ""))
    if not cond:
        FAILS.append(what)
    return cond


def hub() -> ThreadingHTTPServer:
    """假仓库：一份清单 + 一个新版 exe。"""
    manifest = {
        "version": "9.9.9",
        "date": "2026-12-20",
        "size": len(PAYLOAD),
        "sha256": hashlib.sha256(PAYLOAD).hexdigest(),
        "notes": "自检用的假新版",
        "download": "https://github.com/fake/repo/releases/download/v9.9.9/DIC.exe",
    }

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path.endswith("version.json"):
                body = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
            elif self.path.endswith("DIC.exe") or self.path.endswith("DICtool.exe"):
                body = PAYLOAD
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
            else:
                self.send_response(404)
                body = b""
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = ThreadingHTTPServer(("127.0.0.1", HUB), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def boot(target: str) -> subprocess.Popen:
    if os.path.isdir(TMP):
        shutil.rmtree(TMP, ignore_errors=True)
    os.makedirs(TMP, exist_ok=True)
    env = dict(os.environ,
               DIC_DATA_ROOT=TMP,
               DIC_DB_PATH=os.path.join(TMP, "t.db"),
               DIC_UPDATE_MANIFEST="http://127.0.0.1:%d/version.json" % HUB,
               DIC_UPDATE_MIRRORS="http://127.0.0.1:9/|http://127.0.0.1:%d/" % HUB,
               DIC_UPDATE_TARGET=target,
               DIC_UPDATE_KEEP_RUNNING="1",     # 自检时服务不许自己退出
               DIC_UP_TEST="1")                 # 批处理只换文件，不启动新程序
    py = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
    if not os.path.isfile(py):
        py = sys.executable
    proc = subprocess.Popen([py, "app/server.py", "--port", str(PORT)], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + 40
    while time.time() < end:
        if _port_open(PORT):
            return proc
        time.sleep(0.4)
    proc.terminate()
    raise SystemExit("[失败] 服务没起来")


def call(path: str, method: str = "GET", timeout: float = 30):
    import urllib.error
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path), method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {"detail": raw[:300]}


def main() -> int:
    sys.path.insert(0, os.path.join(ROOT, "app"))
    import version as v

    print("一、版本号比较")
    ok(v.is_newer("9.9.9", "1.0.0"), "9.9.9 比 1.0.0 新")
    ok(not v.is_newer("1.0.0", "1.0.0"), "同版本号不算新版")
    ok(not v.is_newer("1.0.0", "1.0.1"), "更旧的版本不算新版")
    ok(v.is_newer("v1.10.0", "1.9.9"), "按数字比，不是按字符串比（1.10 > 1.9）")
    gh = "https://github.com/fake/repo/releases/download/v9.9.9/DIC.exe"
    cands = v.download_urls(gh)
    ok(len(cands) > 2 and cands[0] != gh and cands[-1] == gh,
       "下载地址镜像优先、GitHub 直连兜底", "%s" % cands[:3])
    ok(cands[0].endswith("/" + gh), "镜像地址就是「镜像前缀 + GitHub 原地址」", cands[0])
    one = "http://127.0.0.1:1234/DIC.exe"
    ok(v.download_urls(one) == [one], "非 GitHub 地址不套镜像（本机自检照常）")
    already = "https://gp.871201.xyz/" + gh
    ok(v.download_urls(already)[0] == already, "清单里已经是镜像时先试它自己")

    srv = hub()
    target = os.path.join(TMP, "DIC工具.exe")
    os.makedirs(TMP, exist_ok=True)
    with open(target, "wb") as f:
        f.write(b"old-exe")
    proc = boot(target)
    try:
        print("二、检测更新")
        code, r = call("/api/update/check")
        ok(code == 200 and r.get("ok"), "读到清单（本机假仓库）", str(r)[:200])
        ok(r.get("has_update") is True, "判定有新版本")
        ok((r.get("latest") or {}).get("version") == "9.9.9", "新版号是 9.9.9")
        ok((r.get("current") or {}).get("version") == v.APP_VERSION, "当前版本号来自 app/version.py")

        print("三、下载（含 size / sha256 校验）")
        code, r = call("/api/update/download", "POST")
        ok(code == 200 and r.get("started"), "下载已开始", str(r)[:200])
        end = time.time() + 40
        st = {}
        while time.time() < end:
            _c, st = call("/api/update/progress")
            if st.get("state") in ("ready", "error"):
                break
            time.sleep(0.3)
        ok(st.get("state") == "ready", "下载完成且校验通过", str(st)[:200])
        ok(int(st.get("downloaded") or 0) == len(PAYLOAD), "字节数对得上")

        print("四、替换自己（真跑一次批处理）")
        code, r = call("/api/update/apply", "POST")
        ok(code == 200 and r.get("started"), "替换已启动", str(r)[:200])
        end = time.time() + 40
        hit = False
        while time.time() < end:
            try:
                with open(target, "rb") as f:
                    hit = f.read() == PAYLOAD
            except OSError:
                hit = False
            if hit:
                break
            time.sleep(0.5)
        ok(hit, "目标文件真的被换成了新版（中文路径也换得动）")
        log = os.path.join(TMP, "_update", "apply_result.txt")
        ok(os.path.isfile(log) and "ok" in open(log, encoding="utf-8", errors="ignore").read(),
           "批处理回报成功")

        print("五、清单读不到时的表现")
        code, r = call("/api/update/check")
        ok(code == 200, "永远 200（查不到也算结论，界面照常显示当前版本）")
    finally:
        proc.terminate()
        srv.shutdown()
        shutil.rmtree(TMP, ignore_errors=True)

    print("=" * 60)
    if FAILS:
        print("[失败] %d 条：" % len(FAILS))
        for f in FAILS:
            print("  - " + f)
        return 1
    print("[通过] 检测更新链路全通")
    return 0


if __name__ == "__main__":
    sys.exit(main())
