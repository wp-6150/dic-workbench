#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""DIC 课设工作台 · 端到端自检（升级描述 §4.2 验收 11–16 里**能自动化的那一部分**）

为什么有这个脚本
----------------
`out/迭代07-…/verify.md` §0 如实写了：本轮所有断言都是**读代码推出来的**，一行没跑过。
这个脚本是那份欠账的还款工具 —— 它**只依赖标准库**，不需要 pytest、不需要浏览器，
只需要一个能盖到依赖的 Python（项目的 `.venv` 就行）。

它做四件事
----------
1. **真启动服务**（`app/server.py`，临时端口，`DIC_DB_PATH` 指向临时库 —— 不污染真 `dic.db`）。
2. 打**一次真请求链**：`/api/bootstrap`（页面必备）→ `/api/overview`（卡墙）→
   `/api/learn/recite`（复述，好答案 + 作弊答案各一次）→ `/api/learn/records`（掌握进度）。
3. 断**验收 11/12/13/16 的机器可查部分**（无证据不写已掌握 / 离线不发外部请求 /
   接口总数 48 / 记录层表数 14 / `schema_version` 6 / 交接文档 6 小节 / 卡墙只用既有表）。
   这三个数是**人工维护的账**（不是从源码数出来的期望值 —— 那只会算出「现状==现状」），
   账本的构成写在 `static_checks()` 里各自断言的上方；加接口 / 加表 / 升 schema 就改那里。
4. 顺手跑 `scripts/test_learn.py`（纯函数评分单测），把它一起纳入退出码。

用法
----
    cd DIC课设工作台
    .venv/Scripts/python.exe scripts/smoke_api.py        （Windows）
    ./.venv/bin/python scripts/smoke_api.py              （macOS / Linux）
    python scripts/smoke_api.py                           （依赖已装在系统 Python 里时）

退出码：0 全过；1 有失败；2 环境不满足（依赖缺失 / 没找到解释器）。
它**不会**截图、不会开浏览器 —— 视觉回归与 4 档断点截图仍要 `scripts/shot_ui.py` 或手工做。
拆分后：公共层 scripts/smoke_common.py、静态断言 scripts/smoke_static.py、
评分规则自省 scripts/smoke_src_scan.py、运行时断言 scripts/smoke_runtime.py；
本文件只留命令行入口 main()、调度、结论汇总（PASS/FAIL）与退出码。
"""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import smoke_common as sc
from smoke_common import (APP, PY, ROOT, TMP, check, free_port, read,
                          start_server, wait_up)
from smoke_runtime import runtime_checks
from smoke_static import static_checks
# 本机 stdout 默认是 gbk（Windows 中文区，被管道/重定向接住时），而断言名里只要有一个
# GBK 排不下的字符（U+2212 减号、≤、✎…），check() 的 print 就会抛 UnicodeEncodeError ——
# 它发生在**运行时中途**，整轮自检连同汇总行一起没了，用户只看到一段 traceback。
# 修法：把 stdout/stderr 显式重配成 UTF-8（errors='replace' 兜底），断言口径一个字不动。
# 与 scripts/test_learn.py 里既有的同一处理保持一致；真控制台（WriteConsoleW）本来就是
# UTF-8，这一步只影响「被管道/重定向接住」的那条路 —— 而那正是自检被跑的方式。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:      # 老 Python / 特殊流：宁可显示降级，也不能让自检死在这
            pass


def unit_tests() -> None:
    print("\n[单元] scripts/test_learn.py（纯函数评分）")
    p = os.path.join(ROOT, "scripts", "test_learn.py")
    if not os.path.exists(p):
        check("scripts/test_learn.py 存在", False)
        return
    r = subprocess.run([PY, p], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUTF8": "1"})
    tail = (r.stdout or "")[-1500:]
    print(tail)
    check("test_learn.py 全过（退出码 0）", r.returncode == 0,
          f"exit={r.returncode} stderr={(r.stderr or '')[-600:]}")


def main() -> int:
    if not os.path.exists(os.path.join(APP, "server.py")):
        print(f"找不到 app/server.py，ROOT 判定错了？ROOT={ROOT}")
        return 2
    try:
        import fastapi  # noqa: F401
    except Exception:
        print(f"当前解释器没有 fastapi：{PY}")
        print("用项目的虚拟环境跑：.venv/Scripts/python.exe scripts/smoke_api.py")
        return 2

    print("=" * 68)
    print("DIC 课设工作台 · 端到端自检")
    print(f"  python : {PY}")
    print(f"  项目根 : {ROOT}")
    print("=" * 68)

    static_checks()

    port = free_port()
    print(f"\n[启动] python app/server.py --port {port}  (DIC_DB_PATH=scripts/_smoke_tmp/dic.db)")
    proc = start_server(port)
    try:
        if wait_up(port):
            runtime_checks(port)
        else:
            log = os.path.join(TMP, "server.log")
            tail = read(log)[-1200:] if os.path.exists(log) else "(无日志)"
            check("服务在 40s 内起来", False, f"日志尾部：\n{tail}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()

    unit_tests()

    print("\n" + "=" * 68)
    print(f"PASS {sc.PASS} / FAIL {sc.FAIL}")
    if sc.FAILURES:
        print("失败项：")
        for f in sc.FAILURES:
            print(f"  · {f}")
    print("=" * 68)
    return 1 if sc.FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
