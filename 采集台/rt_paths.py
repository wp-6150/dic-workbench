# -*- coding: utf-8 -*-
"""采集台的路径基准：程序（只读）与数据（可写）分开。

打包成 exe 后，程序运行时被解压到临时目录，`__file__` 指向那里。
如果照旧用 `HERE.parent / "数据"`，拍的照片会存进临时目录，程序一关就没了。
所以数据目录一律走这里：打包形态 = exe 所在目录；源码形态 = 采集台的上两级。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))

HERE = Path(__file__).resolve().parent          # 程序所在（打包后 = 临时目录里的 采集台/）
APP_ROOT = Path(os.path.dirname(os.path.abspath(sys.executable))) if FROZEN else HERE.parent

DATA_RUNS = APP_ROOT / "数据" / "runs"
# 标定程序与棋盘格图案是只读资源：打包后在 exe 内部（_MEIPASS/标定），不是 exe 旁边。
CALIB_DIR = HERE.parent / "标定"
PRODUCTS = APP_ROOT / "产物"
PROFILE_JSON = HERE / "profile.json"


def profile_json() -> Path:
    """相机配置文件：可写那边有就用它（用户能改），否则用程序自带那份。"""
    override = APP_ROOT / "profile.json"
    if FROZEN and override.exists():
        return override
    return HERE / "profile.json"
