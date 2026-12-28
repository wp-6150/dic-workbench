# -*- coding: utf-8 -*-
"""免黑窗启动器的后台部分：确保工作台（8770）在后台跑着，并守着它。

由 启动-DIC.vbs 用 pythonw.exe（没有窗口的 Python）运行：
  · 工作台没在跑 → 用 pythonw.exe 在后台起 app/server.py（天生没有控制台窗口，不会弹黑框）
  · 已经在跑 → 什么都不做，只写一行日志
  · 起来以后留在后台每 10 秒问一次 /api/health，连续 30 秒不通才在日志里记一笔
打开浏览器那一步由 启动-DIC.vbs 自己做（经 wscript 用系统方式打开网址，实测最稳）。
日志写到 数据/日志/工作台.log。
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PORT = int(os.environ.get("DIC_WORKBENCH_PORT") or 8770)
URL = "http://127.0.0.1:%d/" % PORT
LOG_DIR = ROOT / "数据" / "日志"


def _log_file():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    p = LOG_DIR / "工作台.log"
    try:
        if p.stat().st_size > 2_000_000:          # 超过 2 MB 就把旧的挪开，免得越写越长
            old = LOG_DIR / "工作台-旧.log"
            if old.exists():
                old.unlink()
            p.replace(old)
    except OSError:
        pass
    return open(p, "a", encoding="utf-8", buffering=1)


def _stamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _busy():
    s = socket.socket()
    s.settimeout(0.4)
    try:
        return s.connect_ex(("127.0.0.1", PORT)) == 0
    finally:
        s.close()


def _healthy():
    """/api/health 通不通（工作台是不是真的还能应答）。"""
    try:
        with urllib.request.urlopen(URL + "api/health", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def _wait(seconds):
    end = time.time() + seconds
    while time.time() < end:
        if _healthy():
            return True
        time.sleep(0.3)
    return False


def _server_exe():
    """跑工作台的 Python：用 pythonw.exe（没有控制台）。"""
    pw = Path(sys.executable).with_name("pythonw.exe")
    if pw.is_file():
        return pw
    return ROOT / ".venv" / "Scripts" / "pythonw.exe"


def main():
    log = _log_file()
    if _busy():
        log.write("[%s] 工作台已经在运行（端口 %d）\n" % (_stamp(), PORT))
        return 0
    py = _server_exe()
    server = ROOT / "app" / "server.py"
    if not py.is_file() or not server.is_file():
        log.write("[%s] 找不到运行环境（%s）或入口（%s）\n" % (_stamp(), py, server))
        return 1
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    log.write("\n[%s] 启动工作台：%s\n" % (_stamp(), py))
    try:
        subprocess.Popen([str(py), str(server), "--host", "127.0.0.1", "--port", str(PORT)],
                         cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                         env=env, creationflags=flags, close_fds=True)
    except OSError as exc:
        log.write("[%s] 启动失败：%s\n" % (_stamp(), exc))
        return 1
    ok = _wait(45)
    log.write("[%s] %s\n" % (_stamp(), "工作台已就绪" if ok else "等了 45 秒还没就绪，请看上面的日志"))
    if not ok:
        return 1
    # 留在后台守着工作台：每 10 秒问一次 /api/health，连续 3 次不通（约 30 秒）才写日志退出。
    misses = 0
    while True:
        time.sleep(10)
        if _healthy():
            misses = 0
            continue
        misses += 1
        if misses >= 3:
            log.write("[%s] 工作台连续 30 秒没有响应，请重新双击启动。\n" % _stamp())
            return 1


if __name__ == "__main__":
    sys.exit(main())
