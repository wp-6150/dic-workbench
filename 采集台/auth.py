# -*- coding: utf-8 -*-
"""采集台的口令层（与课设工作台同一套规则、同一批账号）。

口令文件：本文件同目录下的 auth.json，格式 {"users": {"名字": "密码"}}。
没有这个文件就不设防（启动时打印提示）。设置口令请用课设工作台根目录的「设置口令.bat」，
它会把两份 auth.json 一起写好，避免两边不一致。
"""
from __future__ import annotations

import base64
import hmac
import json
import os

# 口令文件放**可写的那一边**（打包后 = exe 旁边），不是程序自己的目录 ——
# 程序目录在 exe 形态下是临时解压目录，写进去关了程序就没了。
try:
    from rt_paths import APP_ROOT as _APP_ROOT
except Exception:                                  # 单独跑 auth.py 时没有 rt_paths
    _APP_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 找口令文件：① 环境变量 DIC_AUTH_FILE  ② 本文件同目录（采集台\auth.json，设置口令.bat 写的就是它）
#             ③ APP_ROOT（打包成 exe 时的可写目录）
# 为什么要有这个顺序：之前只认 ③，结果采集台在 DIC课设工作台\auth.json 找文件，
# 而真正的口令在 采集台\auth.json —— 采集台就静默变成"谁都能进"（2026-12-02 实测踩到）。
_CANDIDATES = [
    os.environ.get("DIC_AUTH_FILE") or "",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "auth.json"),
    os.path.join(str(_APP_ROOT), "auth.json"),
]
AUTH_FILE = next((p for p in _CANDIDATES if p and os.path.exists(p)), _CANDIDATES[1])


def load_users() -> dict:
    try:
        with open(AUTH_FILE, encoding="utf-8") as f:
            users = (json.load(f) or {}).get("users") or {}
        return {str(k): str(v) for k, v in users.items() if str(k) and str(v)}
    except FileNotFoundError:
        return {}
    except Exception as e:
        print("[认证] 口令文件读不出来（本次按未设防处理）：%s" % e)
        return {}


LOCAL_HOSTS = ("127.0.0.1", "::1", "localhost")


def is_local(host) -> bool:
    """本机免口令（本机就是主人）；从本机之外进来的请求要口令（默认只绑 127.0.0.1，一般用不到）。"""
    return (host or "") in LOCAL_HOSTS


def check_basic(header, users) -> bool:
    if not users:
        return True
    if not header or not header.lower().startswith("basic "):
        return False
    try:
        raw = base64.b64decode(header.split(None, 1)[1]).decode("utf-8")
    except Exception:
        return False
    name, _, pwd = raw.partition(":")
    want = users.get(name)
    return bool(want) and hmac.compare_digest(want, pwd)
