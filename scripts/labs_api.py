#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""相机标定页验收 · 取数层（只回状态码的请求 / multipart 上传 / 直接读库 / 截图参数）。

从 test_labs.py 抽出来的「怎么取数」：请求只回 HTTP 状态码、按 multipart 传一个文件、
按 sqlite3.Row 读一行一段、给 cdp.js 的截图 ops、以及这一套共用的常量。
本模块不判定、不打印 —— 判定与文案都在各 check_* 模块里，账最后回主脚本汇总。
"""
from __future__ import annotations

import json
import os
import sqlite3
import urllib.error
import urllib.request

from _browser import ROOT

PORT_WEB = 8000
VIEW_W, VIEW_H = 1440, 900
SHOTS = os.path.join(ROOT, "out", "迭代27-相机标定页重构", "evidence")
DB = os.path.join(ROOT, "dic.db")
BASE = "http://127.0.0.1:%d" % PORT_WEB


def status_of(path, method="GET", body=None):
    """只回状态码 —— 用来验「后端会不会拦住」这种行为的。"""
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def _post_file_status(path, fname):
    """把一个文件按 multipart 传给接口，只返回 HTTP 状态码（验证格式/体积上限）。"""
    boundary = "----dictest%s" % os.getpid()
    body = b""
    body += ("--%s\r\n" % boundary).encode()
    body += ('Content-Disposition: form-data; name="file"; filename="%s"\r\n'
             % os.path.basename(fname)).encode()
    body += b"Content-Type: application/octet-stream\r\n\r\n"
    with open(fname, "rb") as f:
        body += f.read()
    body += ("\r\n--%s--\r\n" % boundary).encode()
    req = urllib.request.Request(BASE + path, data=body, method="POST")
    req.add_header("Content-Type", "multipart/form-data; boundary=%s" % boundary)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def db_rows(sql, args=()):
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(sql, args).fetchall()]
    conn.close()
    return rows


def db_exec(sql, args=()):
    conn = sqlite3.connect(DB)
    conn.execute(sql, args)
    conn.commit()
    conn.close()


def js_shot(name):
    return {"op": "shot", "path": os.path.join(SHOTS, name)}
