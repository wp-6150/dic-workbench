# -*- coding: utf-8 -*-
"""API · 检测更新：读仓库里的版本清单，比版本号，下载新版 exe 并换掉自己。

为什么是这个形状
----------------
同学拿到的只有一个 exe，「程序有改动再发新的」全靠人去传文件 —— 于是有人用着半年前
的版本问「怎么没有那个按钮」。这里让程序自己说：**我是哪个版本、仓库里最新是哪个、
点一下就下载并替换**。

四条纪律
--------
1. **只在你点按钮时联网**。开机、翻页、改实验一律不发出外部请求（server.py 的
   「离线可用」照旧成立），连不上就明说连不上，不重试到天荒地老。
2. **不覆盖你的数据**：替换的只有 exe 本身，exe 旁边的 dic.db / data / 数据 / 产物 一律不动。
3. **坏包不上台**：清单里写了 size / sha256 就逐个核，对不上就报错、绝不替换。
4. **替换由一个小批处理代劳**：正在跑的 exe 锁着自己这个文件，必须先退出、再由外部
   程序换文件，然后重新启动 —— 这就是 apply_update.bat 存在的唯一理由。
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import paths
import version as _version
from common import _err

# 下载与替换都发生在这个目录（exe 旁边，看得见、好清理）；失败时它只是个残留。
UPDATE_DIR = os.path.join(paths.APP_ROOT, "_update")
UA = {"User-Agent": "DIC-Workbench/%s (update-check)" % _version.APP_VERSION}

_LOCK = threading.Lock()
_STATE = {"state": "idle", "downloaded": 0, "total": 0, "msg": "", "file": ""}
_CACHE: dict = {}            # 上一次 check 的结论，download 直接复用


# ---------------------------------------------------------------------------
# 网络：直连 → 系统代理（很多人浏览器能开是因为挂在代理上，urllib 默认不吃系统代理）
# ---------------------------------------------------------------------------

def _proxy_from_registry() -> str:
    """Windows「Internet 选项」里配的代理地址；读不到就返回空串。"""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
        with key:
            if not winreg.QueryValueEx(key, "ProxyEnable")[0]:
                return ""
            raw = str(winreg.QueryValueEx(key, "ProxyServer")[0] or "")
    except Exception:
        return ""
    # 形如 "127.0.0.1:7890" 或 "http=1.2.3.4:80;https=..." —— 只要 http 那一段
    for part in raw.split(";"):
        if "=" in part:
            name, _, value = part.partition("=")
            if name.strip().lower() in ("http", "https"):
                return value.strip()
    return raw.strip()


def _ascii_url(url: str) -> str:
    """把非 ASCII 字符转成 %XX。

    GitHub 上那个 exe 叫 DIC工具.exe，清单里的下载地址带着中文 —— urllib 只吃 ASCII 地址，
    不转就会在发请求前抛 UnicodeEncodeError（命令行里 curl 会自动帮你转，所以这条只在这里）。
    """
    try:
        url.encode("ascii")
        return url
    except UnicodeEncodeError:
        from urllib.parse import quote
        return quote(url, safe=":/?#[]@!$&'()*+,;=%")


def _open(url: str, timeout: float, retry_proxy: bool = True):
    url = _ascii_url(url)
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout)
    except Exception:
        if not retry_proxy:
            raise
        proxy = _proxy_from_registry()
        if not proxy:
            raise
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        return opener.open(urllib.request.Request(url, headers=UA), timeout=timeout)


def _why(e: Exception) -> str:
    if isinstance(e, urllib.error.HTTPError):
        return "仓库返回 %d（多半是仓库名写错，或者仓库不是公开的）" % e.code
    if isinstance(e, urllib.error.URLError):
        return "连不上这台服务器（没网，或 GitHub 被墙）"
    if isinstance(e, socket.timeout):
        return "等太久没回应（网慢或被墙）"
    return str(e)[:60] or e.__class__.__name__


def _get_json(url: str, timeout: float = 6.0) -> dict:
    with _open(url, timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# ---------------------------------------------------------------------------
# 版本清单
# ---------------------------------------------------------------------------

def _clean_manifest(data: dict) -> dict:
    """只挑认识的字段，字段写错不至于把整个界面搞崩。"""
    if not isinstance(data, dict):
        return {}
    out = {
        "version": str(data.get("version") or "").strip(),
        "date": str(data.get("date") or "").strip(),
        "notes": str(data.get("notes") or "").strip(),
        "download": str(data.get("download") or "").strip(),
        "size": int(data.get("size") or 0),
        "sha256": str(data.get("sha256") or "").strip().lower(),
    }
    return out if out["version"] else {}


def _current() -> dict:
    return {"version": _version.APP_VERSION, "build": _version.build_date(),
            "repo": _version.repo_name(), "exe": _exe_path() or ""}


def _timeout() -> float:
    try:
        return max(0.3, float(os.environ.get("DIC_UPDATE_TIMEOUT") or 3.0))
    except ValueError:
        return 3.0


def _read_manifest(timeout: float = 0.0) -> tuple:
    """(清单, 用到的地址, 失败原因列表)。全部地址都不通时清单是 None。

    三个地址**同时问**、按顺序取第一个成功的：串行问的话，一条被墙的地址要等满超时，
    同学点一下按钮得干等九秒才看到「没读到」。
    """
    timeout = timeout or _timeout()
    urls = _version.manifest_urls()
    got: dict = {}
    errs: dict = {}

    def probe(u: str) -> None:
        try:
            m = _clean_manifest(_get_json(u, timeout))
        except Exception as e:
            errs[u] = "%s —— %s" % (u, _why(e))
            return
        if m:
            got[u] = m
        else:
            errs[u] = "%s —— 清单里没有 version 字段（文件内容不对）" % u

    threads = [threading.Thread(target=probe, args=(u,), daemon=True) for u in urls]
    for t in threads:
        t.start()
    # 一个总截止时间：挨个 join(timeout) 的话三条都卡住时要等三倍时间（实测 10 秒）
    deadline = time.monotonic() + timeout + 0.6
    for t in threads:
        t.join(max(0.0, deadline - time.monotonic()))
    for u in urls:                      # 按清单里的先后取：直连优先，镜像兜底
        if u in got:
            return got[u], u, [errs[x] for x in urls if x in errs]
    return None, "", [errs.get(x, "%s —— 没能在这台电脑上问到" % x) for x in urls]


def api_update_check():
    """GET /api/update/check —— 永远 200：查不到也是一种结论，界面照常显示当前版本。"""
    cur = _current()
    latest, url, errs = _read_manifest()
    if not latest:
        return {
            "ok": False, "current": cur, "latest": {}, "has_update": False,
            "source": "", "tried": errs,
            "error": "没读到更新清单 —— 先确认这台电脑能上网；还不行就把当前版本（v%s）"
                     "告诉发你程序的人，他手里有新的话会发你。" % cur["version"],
        }
    _CACHE.clear()
    _CACHE.update({"latest": latest, "source": url})
    return {
        "ok": True, "current": cur, "latest": latest,
        "has_update": _version.is_newer(latest["version"], cur["version"]),
        "source": url, "tried": errs, "error": "",
    }


# ---------------------------------------------------------------------------
# 下载
# ---------------------------------------------------------------------------

def _exe_path() -> str:
    """要替换的那个文件。测试用 DIC_UPDATE_TARGET 指到别处。"""
    forced = os.environ.get("DIC_UPDATE_TARGET")
    if forced:
        return os.path.abspath(forced)
    return os.path.abspath(sys.executable) if getattr(sys, "frozen", False) else ""


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(latest: dict, part: str) -> None:
    expected = int(latest.get("size") or 0)
    urls = _version.download_urls(latest.get("download") or "")
    if not urls:
        with _LOCK:
            _STATE.update({"state": "error", "msg": "下载失败 —— 清单里没写新版 exe 的下载地址。可以点「手动下载」用浏览器拿。"})
        return
    last_err = None
    for url in urls:
        got = 0
        total = expected
        try:
            os.makedirs(UPDATE_DIR, exist_ok=True)
            with _open(url, 25.0, retry_proxy=False) as r, open(part, "wb") as f:
                total = expected or int(r.headers.get("Content-Length") or 0)
                with _LOCK:
                    _STATE.update({"state": "downloading", "downloaded": 0, "total": total})
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    with _LOCK:
                        _STATE["downloaded"] = got
            if total and got != total:
                raise IOError("下载不完整（%d / %d 字节）" % (got, total))
            want = latest.get("sha256") or ""
            if want and _sha256(part) != want:
                raise IOError("下载下来的文件和清单里的校验值对不上")
            with _LOCK:
                _STATE.update({"state": "ready", "downloaded": got, "total": total or got,
                               "msg": "新版已下载好，可以更新了"})
            return
        except Exception as e:
            last_err = e
            try:
                if os.path.exists(part):
                    os.remove(part)
            except OSError:
                pass
    with _LOCK:
        _STATE.update({"state": "error", "msg": "下载失败 —— %s。可以点「手动下载」用浏览器拿。" % _why(last_err)})


def api_update_download():
    """POST /api/update/download —— 后台下载新版。同一时刻只跑一个。"""
    with _LOCK:
        if _STATE["state"] == "downloading":
            return {"started": False, "msg": "正在下载，别重复点"}
    latest = (_CACHE.get("latest") or {})
    if not latest:
        latest, _url, _errs = _read_manifest()
    if not latest:
        raise _err(400, "还没有可下载的新版清单", "先点一次「检测更新」，或者确认这台电脑能上网")
    if not latest.get("download"):
        raise _err(400, "清单里没写新版 exe 的下载地址", "让发你程序的人补上 download 字段")
    if not _version.is_newer(latest["version"], _version.APP_VERSION):
        raise _err(400, "现在就是最新版 v%s" % _version.APP_VERSION, "不用重复下载")
    target = _exe_path()
    name = os.path.basename(target) if target else "DIC工具.exe"
    part = os.path.join(UPDATE_DIR, name + ".new")
    with _LOCK:
        _STATE.update({"state": "downloading", "downloaded": 0,
                       "total": int(latest.get("size") or 0), "msg": "", "file": part})
    threading.Thread(target=_download, args=(latest, part), daemon=True).start()
    return {"started": True, "msg": "开始下载 %.0f MB" % ((latest.get("size") or 0) / 1048576.0)}


def api_update_progress():
    with _LOCK:
        out = dict(_STATE)
    total = out.get("total") or 0
    out["pct"] = round(100.0 * (out.get("downloaded") or 0) / total, 1) if total else 0.0
    return out


# ---------------------------------------------------------------------------
# 替换自己
# ---------------------------------------------------------------------------

_BAT = r"""@echo off
rem Replace the running exe: wait for it to exit, overwrite, relaunch. Generated, deletes itself.
setlocal
set "TARGET=%DIC_UP_TARGET%"
set "NEW=%DIC_UP_NEW%"
set "LOG=%DIC_UP_LOG%"
set /a N=0
:retry
timeout /t 1 /nobreak >nul
move /y "%NEW%" "%TARGET%" >nul 2>&1
if errorlevel 1 (
  set /a N+=1
  if %N% lss 45 goto retry
  echo fail> "%LOG%"
  goto done
)
echo ok> "%LOG%"
if not "%DIC_UP_TEST%"=="1" start "" "%TARGET%" --workbench
:done
endlocal
del "%~f0"
"""


def _apply_script() -> str:
    """写 apply_update.bat。

    批处理里**一个中文都不写**：路径全从中文环境变量传进来（Windows 的环境变量是 UTF-16，
    不受控制台代码页影响），脚本本身只有 ASCII，存成 UTF-8/GBK 都不会乱。
    """
    os.makedirs(UPDATE_DIR, exist_ok=True)
    bat = os.path.join(UPDATE_DIR, "apply_update.bat")
    with open(bat, "w", encoding="ascii", newline="\r\n") as f:
        f.write(_BAT)
    return bat


def api_update_apply():
    """POST /api/update/apply —— 换成新版并重新启动（当前进程会在 1 秒后退出）。"""
    with _LOCK:
        state = dict(_STATE)
    if state.get("state") != "ready":
        raise _err(400, "新版还没下载好", "先点「立即更新」，等进度条走完")
    part = state.get("file") or ""
    if not part or not os.path.exists(part):
        raise _err(400, "下载好的文件不见了", "重新点一次「检测更新」，它会重新下载")
    target = _exe_path()
    if not target:
        raise _err(400, "现在是源码形态运行，替换 exe 这一项用不上",
                   "把程序打包成 exe 之后再试；源码改版本号请直接改 app/version.py")
    bat = _apply_script()
    env = dict(os.environ)
    env.update({"DIC_UP_TARGET": target, "DIC_UP_NEW": part,
                "DIC_UP_LOG": os.path.join(UPDATE_DIR, "apply_result.txt")})
    # DETACHED_PROCESS：批处理不跟着本进程一起被关掉
    subprocess.Popen(["cmd", "/c", bat], env=env, close_fds=True,
                     creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    with _LOCK:
        _STATE.update({"state": "applying", "msg": "正在替换程序并重新启动"})
    if os.environ.get("DIC_UPDATE_KEEP_RUNNING") == "1":
        return {"started": True, "msg": "批处理已启动（自检模式：本进程不退出）"}
    threading.Timer(1.2, lambda: os._exit(0)).start()
    return {"started": True, "msg": "正在替换程序…这个窗口会在几秒后自己重新打开"}


def register(app) -> None:
    """把本模块的接口挂到 app 上 —— server.py 里只调用一次。"""
    app.get("/api/update/check")(api_update_check)
    app.post("/api/update/download")(api_update_download)
    app.get("/api/update/progress")(api_update_progress)
    app.post("/api/update/apply")(api_update_apply)
