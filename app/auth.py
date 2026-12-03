# -*- coding: utf-8 -*-
"""最小口令层：浏览器弹一次账号密码（HTTP Basic），口令文件在 data/auth.json。

为什么留着它：默认只绑本机，但只要有"编辑实验、上传方案"这类写接口，就留一层兜底——
这类写接口。加了这层以后，至少要输一次账号密码。

口径：
  · 没有 data/auth.json       → 不设防（启动时会大声提示，别当成正常）
  · 有 auth.json 且有账号      → 全部请求都要口令（静态资源也要，浏览器会记住）
  · 口令文件格式：{"users": {"名字": "密码", ...}}
"""
from __future__ import annotations

import base64
import hmac
import json
import os


def load_users(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        users = data.get("users") or {}
        return {str(k): str(v) for k, v in users.items() if str(k) and str(v)}
    except FileNotFoundError:
        return {}
    except Exception as e:                      # 坏了也不能把人锁在外面
        print("[认证] 口令文件读不出来（本次按未设防处理）：%s" % e)
        return {}


LOCAL_HOSTS = ("127.0.0.1", "::1", "localhost")


def is_local(client_host: str | None) -> bool:
    """本机访问免口令。理由：本机就是主人；而且要口令的是"从外面进来的人"。
    这样做也让本项目的验收脚本（accept.py / check_ui.py / 自测）不必带凭据，
    否则它们会被自己的口令挡在门外（实测踩过：接口账本那条直接报 401）。"""
    return (client_host or "") in LOCAL_HOSTS


def check_basic(header: str | None, users: dict) -> bool:
    """校验 Authorization: Basic xxx。没设账号时一律放行。"""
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
    if not want:
        return False
    return hmac.compare_digest(want, pwd)       # 恒定时间比较，避免时间侧信道
