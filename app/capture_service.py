# -*- coding: utf-8 -*-
"""后台拉起 / 查看 / 关闭「双目采集台」（Flask，端口 8321）。

为什么要这个模块（2026-12-03）
------------------------------
实验页原来把采集台整个 iframe 进来，采集台没起就是一片白 +「127.0.0.1 拒绝连接」，
用户看到的"又打不开了"就是这个。现在页面上有「启动采集台」按钮：点一下由工作台
在后台把它拉起来，并且把"到底起没起、没起是为什么"写成一句人话 + 它的输出尾巴。

范围只有一件事：采集台**进程**的生命周期。采集台自己的代码不在这里改。
"""
from __future__ import annotations

import collections
import os
import socket
import subprocess
import sys
import threading
import time

import paths

HOST = "127.0.0.1"
PORT = 8321
URL = "http://%s:%d" % (HOST, PORT)

_LOG_MAX = 200      # 环形缓冲：进程输出只留最近这么多行
_LOG_SHOW = 20      # 起失败时贴给用户看的行数
_WAIT_UP = 45.0     # 等它占上端口的上限（秒）：实测开机扫相机要二十几秒，这里给足

_lock = threading.RLock()
_proc = None                                   # type: subprocess.Popen | None
_log = collections.deque(maxlen=_LOG_MAX)      # type: collections.deque


# ---------------------------------------------------------------- 小工具

def capture_dir():
    """采集台目录。源码形态 = APP_ROOT/采集台；打包形态按 exe 旁边找。

    找不到返回 None —— 调用方把它翻成一句人话，这里不抛异常
    （页面上显示的是"找不到采集台目录"，不是一段 traceback）。
    """
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    seen = set()
    for base in (paths.APP_ROOT, paths.RESOURCE_ROOT, exe_dir):
        if not base:
            continue
        d = os.path.abspath(os.path.join(base, "采集台"))
        if d in seen:
            continue
        seen.add(d)
        if os.path.isfile(os.path.join(d, "web_capture.py")):
            return d
    return None


def _alive():
    p = _proc
    return p is not None and p.poll() is None


def _port_busy():
    """8321 上有没有人在 listen（只认这一个端口）。"""
    s = socket.socket()
    s.settimeout(0.35)
    try:
        return s.connect_ex((HOST, PORT)) == 0
    finally:
        s.close()


def _tail(n=_LOG_SHOW):
    with _lock:
        return list(_log)[-n:]


def _view(ok=True, already=False, started=False, error=""):
    """三个接口共用一个形状，前端只认这一套键。"""
    with _lock:
        alive = _alive()
        pid = _proc.pid if alive else None
    return {
        "ok": bool(ok),
        "already": bool(already),
        "started": bool(started),
        "running": alive,
        "port_busy": _port_busy(),
        "url": URL,
        "pid": pid,
        "log_tail": _tail(),
        "error": error,
    }


def _pump(proc):
    """把采集台的 stdout/stderr 一行行收进环形缓冲（只留最近 _LOG_MAX 行）。"""
    try:
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            if not line:
                continue
            with _lock:
                _log.append(line)
    except Exception:
        pass
    finally:
        try:
            proc.stdout.close()
        except Exception:
            pass


# ---------------------------------------------------------------- 三个动作

def start():
    """拉起采集台。已在跑 / 端口被别人占 / 起失败，都返回同一个形状。"""
    global _proc
    with _lock:
        if _alive():
            if _port_busy():
                return _view(ok=True, already=True, started=True)
            return _view(ok=False, already=True,
                         error="采集台进程在跑（进程号 %d），但端口 8321 还没起来 —— "
                               "多半是相机没就绪。下面是它最后说的话。" % _proc.pid)

        d = capture_dir()
        if not d:
            return _view(ok=False,
                         error="找不到采集台目录 —— 源码形态要求「工作台根目录\\采集台\\web_capture.py」"
                               "存在；打包版请把「采集台」文件夹放在 exe 旁边，再点一次「启动采集台」。")

        # 相机是独占资源：别人占着 8321 就绝不硬起第二个。
        if _port_busy():
            return _view(ok=False,
                         error="端口 8321 已被占用 —— 采集台可能已经在别的窗口里跑着，"
                               "相机同时只能给一个程序用。先关掉那个窗口，再点「启动采集台」；"
                               "想接着用已经跑着的那个，就点「重新加载画面」。")

    # 下面不加锁：等端口要二十几秒，而收日志的线程也要拿这把锁 ——
    # 一头独占住，日志就一行也进不来，失败时就变成"起了但没有任何原因"（踩过）。
    script = os.path.join(d, "web_capture.py")
    cmd = [sys.executable, script, "--auto", "--no-browser",
           "--host", HOST, "--port", str(PORT)]
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"     # 不缓冲才能把失败原因及时读出来
    env["PYTHONIOENCODING"] = "utf-8"

    with _lock:
        _log.clear()
    try:
        p = subprocess.Popen(
            cmd, cwd=d, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError as e:
        return _view(ok=False,
                     error="采集台进程没起来 —— %s。请确认工作台的 Python 能跑起来，"
                           "再点一次「启动采集台」。" % e)
    with _lock:
        _proc = p
    threading.Thread(target=_pump, args=(p,), daemon=True).start()

    # 等它真的 listen：进程活着不等于页面能打开。
    end = time.time() + _WAIT_UP
    while time.time() < end:
        if p.poll() is not None:
            break
        if _port_busy():
            return _view(ok=True, started=True)
        time.sleep(0.25)

    if p.poll() is None:
        return _view(ok=False, started=False,
                     error="采集台进程起来了，但 %d 秒内没占上 8321 端口 —— "
                           "通常是两台相机没插好或被别的程序占着。下面是它的输出尾巴。"
                           % int(_WAIT_UP))
    return _view(ok=False, started=False,
                 error="采集台刚启动就退出了（退出码 %s）—— "
                       "下面是它的输出尾巴，最后一行一般就是原因。" % p.poll())


def status():
    """现在到底什么状态。只读，不起进程。"""
    return _view(ok=True)


def stop():
    """关掉采集台：terminate → 等 3 秒 → kill。没起也不算错。"""
    global _proc
    with _lock:
        p = _proc
        if p is None or p.poll() is not None:
            _proc = None
            return _view(ok=True)
        try:
            p.terminate()
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
        except OSError:
            pass
        _proc = None
        return _view(ok=True)
