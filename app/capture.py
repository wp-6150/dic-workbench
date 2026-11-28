# -*- coding: utf-8 -*-
"""拍照程序（pair_capture_v8.py）的进程管理：起、看、停、列会话。

## 为什么是"黑盒调用"

pair_capture_v8.py 是唯一被实拍验证过的环节（它自己的文件头写着「同步链路照搬已验证
做法，一个字不改」）。所以这里**不 copy、不改写、不 import** 它，只做三件事：
  1. 用装了 opencv 的 Python 起一个子进程，把页面上的参数拼成它的命令行参数；
  2. 把子进程的 stdout/stderr 收进环形缓冲，页面轮询着看；
  3. 采集结束后，扫它写出的会话目录（<out>/<会话id>/），把照片清单交给页面。

它要打开一个 OpenCV 预览窗口（imshow + waitKey），所以子进程不能带 CREATE_NO_WINDOW；
窗口出来后按 q 或 Ctrl+C 可提前结束。

## 配置

读 data/capture.json（可选），字段：
  {"script": "D:/daxue/毕设/05_标定方案/tools/pair_capture_v8.py",
   "python": "python",            # 或 "py -3.11"
   "out": "D:/daxue/毕设/05_标定方案/data/runs"}
缺省值见 DEFAULT_CFG；文件不存在时用缺省值，不报错（断网、换机器都能跑）。
"""
from __future__ import annotations

import collections
import json
import os
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")

DEFAULT_CFG = {
    "script": r"D:\daxue\毕设\05_标定方案\tools\pair_capture_v8.py",
    "python": "python",
    "out": r"D:\daxue\毕设\05_标定方案\data\runs",
}

MAX_LINES = 600


def config() -> dict:
    path = os.path.join(DATA, "capture.json")
    cfg = dict(DEFAULT_CFG)
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                cfg.update({k: v for k, v in json.load(f).items() if v})
        except Exception:
            pass
    return cfg


def _py_argv(py: str) -> list:
    """'py -3.11' 要拆成两个参数；'python' 就是一个。允许带引号。"""
    return [p.strip().strip('"') for p in py.split() if p.strip()]


class CaptureManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc = None
        self._lines = collections.deque(maxlen=MAX_LINES)
        self._session = ""
        self._started = 0.0
        self._exit = None
        self._argv = []
        self._out_root = ""
        self._before = set()
        self._reader = None

    # ---------------- 内部 ----------------
    def _read(self, proc) -> None:
        try:
            for raw in iter(proc.stdout.readline, ""):
                line = raw.rstrip("\r\n")
                with self._lock:
                    self._lines.append(line)
                if not self._session:
                    cand = self._newest_session()
                    if cand:
                        self._session = cand
        except Exception:
            pass
        try:
            code = proc.wait()
        except Exception:
            code = None
        with self._lock:
            self._exit = code

    def _session_dirs(self, root: str = ""):
        root = root or self._out_root
        if not root or not os.path.isdir(root):
            return []
        return [d for d in sorted(os.listdir(root)) if os.path.isdir(os.path.join(root, d))]

    def _newest_session(self) -> str:
        for d in reversed(self._session_dirs()):
            if d not in self._before:
                return d
        return ""

    # ---------------- 对外 ----------------
    def state(self) -> dict:
        cfg = config()
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None
            lines = list(self._lines)
            session, started, exit_code = self._session, self._started, self._exit
            argv = list(self._argv)
            out_root = self._out_root
        return {
            "running": running,
            "session": session,
            "session_dir": os.path.join(out_root, session) if session and out_root else "",
            "started_at": started,
            "elapsed": int(time.time() - started) if running and started else 0,
            "exit_code": exit_code,
            "argv": argv,
            "lines": lines,
            "config": {"script": cfg["script"], "python": cfg["python"], "out": cfg["out"]},
            "script_exists": os.path.isfile(cfg["script"]),
        }

    def start(self, params: dict) -> dict:
        cfg = config()
        script = cfg["script"]
        if not os.path.isfile(script):
            return {"ok": False, "error": "找不到拍照程序 —— 检查 data/capture.json 里的 script 路径"}
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return {"ok": False, "error": "已经在采集了 —— 先停止再开始"}

        left = str(params.get("left") or "").strip()
        right = str(params.get("right") or "").strip()
        note = str(params.get("note") or "").strip()
        try:
            pairs = int(params.get("pairs") or 0)
            interval = float(params.get("interval") or 1.0)
        except (TypeError, ValueError):
            return {"ok": False, "error": "连拍对数要填整数，间隔要填数字"}
        if pairs <= 0:
            return {"ok": False, "error": "连拍对数至少 1 —— 手动模式要敲键盘，网页里敲不到子进程窗口之外"}
        if pairs > 200:
            return {"ok": False, "error": "连拍对数最多 200 —— 再多容易把卡写满"}

        out_root = str(params.get("out") or cfg["out"]).strip()
        argv = _py_argv(cfg["python"]) + [script]
        if left:
            argv += ["--left", left]
        if right:
            argv += ["--right", right]
        argv += ["--pairs", str(pairs), "--interval", str(interval), "--out", out_root]
        if note:
            argv += ["--note", note]

        try:
            proc = subprocess.Popen(
                argv,
                cwd=os.path.dirname(script) or None,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
        except FileNotFoundError:
            return {"ok": False,
                    "error": "起不来：%s 这个 Python 找不到 —— 在 data/capture.json 里把 python 改成"
                             "带 opencv 的那个（例如 py -3.11）" % cfg["python"]}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": "起不来：%s" % e}

        with self._lock:
            self._proc = proc
            self._lines.clear()
            self._session = ""
            self._started = time.time()
            self._exit = None
            self._argv = argv
            self._out_root = out_root
            self._before = set(self._session_dirs())
        self._reader = threading.Thread(target=self._read, args=(proc,), daemon=True)
        self._reader.start()
        return {"ok": True, "argv": argv, "out": out_root}

    def stop(self) -> dict:
        with self._lock:
            proc = self._proc
        if proc is None or proc.poll() is not None:
            return {"ok": True, "note": "没有在跑的采集"}
        try:
            proc.terminate()
            for _ in range(30):
                if proc.poll() is not None:
                    break
                time.sleep(0.1)
            if proc.poll() is None:
                proc.kill()
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e)}
        return {"ok": True}

    def sessions(self, limit: int = 20) -> list:
        cfg = config()
        root = cfg["out"]
        if not os.path.isdir(root):
            return []
        out = []
        for name in reversed(self._session_dirs(root)[-limit:]):
            d = os.path.join(root, name)
            # 采集程序的实际布局（2026-11-24 实拍会话）：<会话>/{session.json, manifest.jsonl,
            # raw/left/*.jpg, raw/right/*.jpg, qc/}。老版本可能是 left/ right/ 或 L/ R/，一并兜住。
            files = []
            for sub in ("raw/left", "raw/right", "left", "right", "L", "R"):
                sd = os.path.join(d, *sub.split("/"))
                if os.path.isdir(sd):
                    files += [sub + "/" + f for f in sorted(os.listdir(sd))
                              if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))]
            if not files:
                files = [f for f in sorted(os.listdir(d)) if f.lower().endswith((".jpg", ".jpeg", ".png"))]
            meta = {}
            for mf in ("session.json", "meta.json"):
                p = os.path.join(d, mf)
                if os.path.isfile(p):
                    try:
                        with open(p, encoding="utf-8") as fh:
                            meta = json.load(fh)
                    except Exception:
                        meta = {}
                    break
            pairs = len([f for f in files if f.startswith("raw/left") or f.startswith("left/") or f.startswith("L/")])
            out.append({
                "id": name, "dir": d, "photos": len(files), "pairs": pairs,
                "first": files[0] if files else "", "last": files[-1] if files else "",
                "meta": meta,
                "mtime": int(os.path.getmtime(d)) if os.path.isdir(d) else 0,
            })
        return out


MANAGER = CaptureManager()
