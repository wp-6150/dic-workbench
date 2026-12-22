# -*- coding: utf-8 -*-
"""路径分成两类：**只读资源**（打进 exe 内部）与**可写数据**（留在 exe 旁边）。

为什么要分（2026-12-02 打包 exe 时加的）
----------------------------------------
打包成 exe 之后，程序运行时先把自己解压到一个临时目录，`__file__` 指向那里。
如果还照着 `__file__` 往上退一级去找 dic.db 和讲义，结果会去临时目录里找 ——
找不到；就算找到了也是临时的，程序一关就没了。

于是分成两个基准点：

· `RESOURCE_ROOT`（只读）：网页 app/static、种子数据 data/、讲义 handouts/。
    打包形态 = sys._MEIPASS（exe 解压出来的临时目录）
    源码形态 = 项目根目录
· `APP_ROOT`（可写）：dic.db、uploads/、数据/、out/、产物/。
    打包形态 = exe 所在目录 —— 用户看得见、能备份、能整个拷走
    源码形态 = 项目根目录

源码形态下两者是同一个目录，所以这一层对 `启动.bat` 那套用法**零改变**。

首次运行
--------
打包形态下可写目录一开始是空的，第一次启动时把种子数据从只读那边复制过去
（`seed_writable_dir`）。之后只读那一份不再被读，用户改的是自己这一份。
"""
from __future__ import annotations

import os
import shutil
import sys

# 打包后的 exe 里 sys.frozen 为 True，sys._MEIPASS 是解压出来的临时目录。
FROZEN = bool(getattr(sys, "frozen", False))

if FROZEN:
    RESOURCE_ROOT = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    APP_ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    RESOURCE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    APP_ROOT = RESOURCE_ROOT

# 允许外面用环境变量把可写目录挪走（自检脚本 DIC_DB_PATH 之外的第二条路）。
if os.environ.get("DIC_DATA_ROOT"):
    APP_ROOT = os.path.abspath(os.environ["DIC_DATA_ROOT"])

STATIC = os.path.join(RESOURCE_ROOT, "app", "static")

# 只读那一份（打包后就是 exe 内部）
SEED_DATA = os.path.join(RESOURCE_ROOT, "data")
SEED_HANDOUTS = os.path.join(RESOURCE_ROOT, "handouts")
SEED_LIBRARY = os.path.join(RESOURCE_ROOT, "资料库")

# 可写那一份（打包后就是 exe 旁边）
DATA = os.path.join(APP_ROOT, "data")
UPLOADS = os.path.join(APP_ROOT, "uploads")
HANDOUTS = os.path.join(APP_ROOT, "handouts")
LIBRARY = os.path.join(APP_ROOT, "资料库")   # 资料库：按 A/B/C 分工的论文/任务书/讲义
OUT = os.path.join(APP_ROOT, "out")
DB_PATH = os.path.join(APP_ROOT, "dic.db")

def seed_writable_dir() -> list[str]:
    """首次运行时把只读的种子数据补到可写目录里。返回补了哪些项（给启动日志用）。

    只补**缺的**：已经存在的文件一律不覆盖 —— 用户自己改过的东西比种子新。
    """
    done: list[str] = []
    for src_root, dst_root, label in (
        (SEED_DATA, DATA, "data"),
        (SEED_HANDOUTS, HANDOUTS, "handouts"),
        (SEED_LIBRARY, LIBRARY, "资料库"),
    ):
        if os.path.abspath(src_root) == os.path.abspath(dst_root):
            continue                      # 源码形态：本来就是同一个目录，什么也不用做
        if not os.path.isdir(src_root):
            continue
        os.makedirs(dst_root, exist_ok=True)
        for name in os.listdir(src_root):
            if label == "data" and name == "settings.json":
                continue          # 同步位置是本机设置，不随种子拷给别的数据根
            src = os.path.join(src_root, name)
            dst = os.path.join(dst_root, name)
            if os.path.exists(dst):
                continue
            if os.path.isdir(src):
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
            done.append(f"{label}/{name}")
    return done
