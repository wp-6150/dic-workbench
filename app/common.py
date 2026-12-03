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
import shutil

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
# 一律走 `_err()`，由 `scripts/smoke_api.py` 的「错误口径」断言机器把关。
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

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VER_RE = re.compile(r"^v\d+(\.\d+)*$")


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


# ---- 老师模块：行转换 + 「改资料」的安全动作 -------------------------------

def handout_row(r) -> dict:
    d = dict(r)
    d["files"] = _jloads(d.get("files"), [])
    return d


def draft_row(r) -> dict:
    d = dict(r)
    for k in ("prereq", "needs"):
        d[k] = _jloads(d.get(k), [])
    d["evidence"] = _jloads(d.get("evidence"), {})
    d["quiz_auto"] = bool(d.get("quiz_auto"))
    return d


def task_row(r) -> dict:
    d = dict(r)
    d["steps"] = _jloads(d.get("steps"), [])
    return d


def _seq_of(conn, table: str) -> int:
    """取下一序号。表名只可能是下面几处常量，不来自输入。"""
    return int(conn.execute(
        f"SELECT COALESCE(MAX(seq),0)+1 s FROM {table}").fetchone()["s"])


def _backup_data_file(name: str) -> str:
    """改资料层之前先备份 —— 这是《数据质量记录》流程的第一条铁律。"""
    src = os.path.join(DATA, name)
    if not os.path.exists(src):
        return ""
    bdir = os.path.join(DATA, "_backup")
    os.makedirs(bdir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = f"{name}.bak-{stamp}"
    shutil.copy2(src, os.path.join(bdir, dest))
    return f"_backup/{dest}"


def _audit(conn, action: str, target: str, ref: str = "", source: str = "",
           backup: str = "", detail: str = "", actor: str = "teacher") -> None:
    conn.execute(
        "INSERT INTO content_audit(action,target,ref,source,backup,detail,actor,created_at)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (action, target, ref, source, backup, detail, actor, now()))


def _clean_draft(payload: dict) -> dict:
    term = (payload.get("term") or "").strip()
    if not term:
        raise _err(400, "术语名必填", "请填一个学生能看懂的术语名，再点保存")
    part = (payload.get("part") or "A").strip().upper()
    if part not in ("A", "B", "C"):
        part = "A"
    def txt(k):
        return (payload.get(k) or "").strip()
    return {
        "part": part,
        "grp": txt("grp") or "讲义提取",
        "term": term,
        "en": txt("en"),
        "prereq": payload.get("prereq") if isinstance(payload.get("prereq"), list) else [],
        "def": txt("def"), "plain": txt("plain"),
        "formula": txt("formula"), "code": txt("code"), "quiz": txt("quiz"),
    }


def _confidence_of(d, plain, formula, code, quiz) -> tuple[int, list, str]:
    """覆盖度与缺失段 —— 抽不到的段落如实标出来，不拿模板话术填满。

    卡片模型是「定义 + 通俗化解释」（见 GLOSSARY.md 名词解释）：
    `def` 由引擎从讲义抽（`X：Y` / `X 是指 Y`），`plain` 由人手写。
    两者都进 needs/coverage —— `plain` 引擎**永远留空**，所以草稿必然带一条 needs，
    这正是"抽完必须有人工复核"的可视化信号，不是缺陷。
    `analogy` 已废除，不再参与计算。
    """
    needs = [k for k, v in (("def", d), ("plain", plain),
                            ("formula", formula), ("code", code)) if not v]
    coverage = sum(1 for v in (d, plain, formula, code, quiz) if v)
    conf = "high" if coverage >= 4 and not needs else ("mid" if coverage >= 3 else "low")
    return coverage, needs, conf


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


DEFAULT_UPLOAD_TYPES = [
    {"id": "calibration", "name": "标定参数", "ext": ["json"], "desc": "内参 / 畸变 / 外参"},
    {"id": "speckle", "name": "散斑图像", "ext": ["png", "jpg", "tif"], "desc": "原始散斑图"},
    {"id": "displacement", "name": "位移场", "ext": ["csv", "mat", "png"], "desc": "U / V 位移场"},
    {"id": "strain", "name": "应变场", "ext": ["csv", "mat", "png"], "desc": "Exx / Eyy / Exy"},
    {"id": "correlation", "name": "相关系数云图", "ext": ["png", "tif"], "desc": "ZNCC 相关云图"},
]
