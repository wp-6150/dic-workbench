# -*- coding: utf-8 -*-
"""接口层共用的工具与运行期常量（2026-12-03 从 server.py 拆出）。

只放"谁都要用、且不做业务判断"的东西：统一的错误口径 _err()、资料层读写（data/*.json）、
行转换（lab_row / upload_row / ...）、台账与备份、序号与校验小工具。
依赖方向是单向的：本模块**不 import 任何 api_* / pages / bootstrap 模块**，否则绕回去就是循环导入。
"""
from __future__ import annotations

import json
import os
import re

from datetime import datetime
from typing import Any

from fastapi import HTTPException

import paths

ROOT = paths.APP_ROOT                       # 可写数据所在目录（打包后 = exe 旁边）
STATIC = paths.STATIC
DATA = paths.DATA
UPLOADS = paths.UPLOADS
HANDOUTS = paths.HANDOUTS
OUT = paths.OUT


# ---------------------------------------------------------------------------
# 统一的失败提示口径（迭代17 · P3-3）
# ---------------------------------------------------------------------------
# 规则只有一条：**说清楚出了什么事 + 下一步怎么办**，两者用「 —— 」隔开。
# 为什么非要两段：这个工作台的三个人都只见过界面、没读过代码，报错只说
# "参数引用必填" 会让人去猜"那我该填什么"；只说"请填一个路径" 又不知道刚才错在哪。
# 前端 `data.js` 把 `detail` 原样弹成 toast，所以这里写成一句人话就能直接用。
#
# 纪律：`app/server.py` 里**不许再直接 `raise HTTPException`** ——
# 一律走 `_err()`（统一写成「出了什么事 —— 下一步怎么办」）。
def _err(status: int, what: str, todo: str) -> HTTPException:
    """构造一条两段式错误：出了什么事 —— 下一步怎么办。"""
    return HTTPException(status, f"{what} —— {todo}")


# ---------------------------------------------------------------------------
# 资料层：data/*.json（可以随时重新生成，不含任何记录）
# ---------------------------------------------------------------------------


def _read_json(name: str, default: Any) -> Any:
    path = os.path.join(DATA, name)
    if not os.path.exists(path):
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(default, f, ensure_ascii=False, indent=2)
        except OSError:
            pass
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return default


def _write_json(name: str, obj: Any) -> None:
    path = os.path.join(DATA, name)
    os.makedirs(DATA, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _jloads(s: Any, default: Any) -> Any:
    if s in (None, ""):
        return default
    if isinstance(s, (list, dict)):
        return s
    try:
        return json.loads(s)
    except (json.JSONDecodeError, TypeError):
        return default


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------

def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def archive_path(lab_type: str, member: str, date: str, version: str) -> str:
    """归档路径自动拼接 —— 不许手填（② 页的硬规则）。"""
    safe = lambda s: re.sub(r"[^\w\-.\u4e00-\u9fff]+", "-", (s or "unknown")).strip("-. ")
    return f"results/{safe(lab_type)}/{safe(member)}/{safe(date)}_{safe(version)}/"


def lab_row(r) -> dict:
    d = dict(r)
    for k in ("steps", "data", "results", "tags"):
        d[k] = _jloads(d.get(k), [])
    return d


def upload_row(r) -> dict:
    d = dict(r)
    d["files"] = _jloads(d.get("files"), [])
    return d


def _audit(conn, action: str, target: str, ref: str = "", source: str = "",
           backup: str = "", detail: str = "", actor: str = "teacher") -> None:
    conn.execute(
        "INSERT INTO content_audit(action,target,ref,source,backup,detail,actor,created_at)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (action, target, ref, source, backup, detail, actor, now()))


def _next_seq(conn) -> int:
    r = conn.execute("SELECT COALESCE(MAX(seq),0)+1 s FROM lab").fetchone()
    return int(r["s"])


def _clean_lab(payload: dict) -> dict:
    def arr(key):
        v = payload.get(key) or []
        return v if isinstance(v, list) else []

    name = (payload.get("name") or "").strip()
    if not name:
        raise _err(400, "项目名称必填", "实验列表按名称区分，请填一个能认出来的名字")
    status = payload.get("status") or "planned"
    if status not in ("planned", "running", "done", "blocked", "dropped"):
        status = "planned"
    part = (payload.get("part") or "A").strip().upper()
    if part not in ("A", "B", "C"):
        part = "A"
    return {
        "part": part,
        "name": name,
        "goal": (payload.get("goal") or "").strip(),
        "method": (payload.get("method") or "").strip(),
        "steps": arr("steps"),
        "data": arr("data"),
        "results": arr("results"),
        "status": status,
        "owner": (payload.get("owner") or "").strip(),
        "tags": arr("tags"),
    }


