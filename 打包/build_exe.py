# -*- coding: utf-8 -*-
"""打一个可发给同学的 exe。

用法（在项目根目录）：
    .venv\\Scripts\\python.exe 打包\\build_exe.py

产出：
    打包\\dist\\DIC工具.exe          ← 发给同学的就是这一个文件
    （同目录会自动出现 dic.db、data\\、handouts\\、uploads\\，那是它自己的数据，别删）

为什么用 Python 脚本而不是 .bat
------------------------------
本机 PowerShell 读中文路径会乱码，.bat 里写中文目录名时 PyInstaller 找不到文件。
Python 脚本本身就是 UTF-8，路径怎么带中文都没事。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))          # 打包/
ROOT = os.path.dirname(HERE)                               # 项目根
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
ENTRY = os.path.join(HERE, "launcher.py")
DIST = os.path.join(HERE, "dist")
BUILD = os.path.join(HERE, "build")
STAMP = os.path.join(ROOT, "app", "_build_stamp.py")       # 生成物，别手写

# 应用商店版 Python 把 _sqlite3.pyd / sqlite3.dll 放在 base_prefix\DLLs 下，
# PyInstaller 的自动分析扫不到。这里显式问一下 Python 它到底在哪。
import sys as _sys  # noqa: E402
BASE_PY = _sys.base_prefix

# 打进 exe 内部的东西（只读资源）。
# data/、handouts/、资料库/ 是"种子"：程序第一次运行时会把它们复制到 exe 旁边，
# 之后用户改的是自己那份，exe 内部的这份只是初始值。
ADD = [
    ("app", "app"),            # 网页、讲义图片、程序本体
    ("data", "data"),          # 种子数据（课程、流程、名词卡…）
    ("handouts", "handouts"),  # 讲义 markdown
    ("资料库", "资料库"),        # 资料库：按 A/B/C 分工的种子资料（首次运行复制到 exe 旁）
    ("采集台", "采集台"),        # 采集台程序（包一打开就能用）
    ("标定", "标定"),             # 命令行标定（采集台处理后要调它）
]
# 明确不打的：数据/ 是 2.7 GB 原始照片、.venv/上传物/产物/out 都不该进包。


def app_version() -> str:
    # 版本号只有 app/version.py 一个出处；这里 import 而不是抄一份字符串，
    # 免得改了一处忘了另一处（发新版第一步就是改那个常量）。
    app_dir = os.path.join(ROOT, "app")
    if app_dir not in sys.path:
        sys.path.insert(0, app_dir)
    import version
    return version.APP_VERSION


def write_stamp() -> tuple:
    """把当前时刻写进 app/_build_stamp.py，返回 (路径, 日期串)。

    只写一行：app/version.build_date() 直接 import 这个模块拿 BUILD_DATE，
    多写东西只会多一个可以被改歪的地方。
    """
    stamp = time.strftime("%Y-%m-%d %H:%M")
    with open(STAMP, "w", encoding="utf-8") as f:
        f.write('BUILD_DATE = "%s"\n' % stamp)
    return STAMP, stamp


def stamp_only() -> int:
    path, stamp = write_stamp()
    print("版本戳已写入（--stamp-only，没跑 PyInstaller）")
    print("版本号：%s" % app_version())
    print("打包日期：%s" % stamp)
    print("版本戳文件：%s" % path)
    return 0


def main() -> int:
    # 自检用：只戳一下日期，不动 PyInstaller。
    if "--stamp-only" in sys.argv[1:]:
        return stamp_only()

    if not os.path.exists(PY):
        print("找不到 .venv 里的 Python：%s" % PY)
        print("先双击一次「启动.bat」把环境准备好，再跑本脚本。")
        return 2

    # 打包前先盖戳：晚于这一步就只在源码里是新的，打进去的还是旧日期。
    stamp_path, stamp = write_stamp()
    print("打包日期：%s → %s" % (stamp, stamp_path))

    args = [
        PY, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onefile",
        "--console",
        "--name", "DIC工具",
        # 网页框架是"动态导入"的，PyInstaller 靠静态分析看不全，这里直接整包收进来。
        "--collect-submodules", "uvicorn",
        "--collect-submodules", "fastapi",
        "--collect-submodules", "starlette",
        "--hidden-import", "uvicorn.logging",
        "--hidden-import", "uvicorn.loops.auto",
        "--hidden-import", "uvicorn.protocols.http.auto",
        "--hidden-import", "uvicorn.protocols.websockets.auto",
        "--hidden-import", "uvicorn.lifespan.on",
        # 采集台：接两台相机拍照那部分（cv2 / numpy / flask）
        "--hidden-import", "web_capture",
        "--hidden-import", "pair_capture_v8",
        "--hidden-import", "process_api",
        "--hidden-import", "traj_api",
        "--hidden-import", "traj_core",
        "--hidden-import", "traj_stereo",
        "--hidden-import", "traj_geom",
        "--hidden-import", "traj_truth",
        "--hidden-import", "safe_io",
        "--hidden-import", "qc_release",
        "--collect-submodules", "cv2",
        "--collect-submodules", "numpy",
        "--collect-submodules", "flask",
        "--collect-submodules", "jinja2",
        "--collect-data", "flask",
        # 本机的 Python 是「应用商店版」，它的扩展模块和 DLL 放在别的目录里，
        # PyInstaller 靠自动分析找不到 sqlite3 —— 不打进去的话 exe 一开就报
        # "No module named 'sqlite3'"，而这个模块正是数据库的地基。
        "--hidden-import", "sqlite3",
        # 应用商店版 Python 的标准库也常被漏收（实测 xml.etree 漏了），
        # 这里把这类"标准库但常被漏"的包显式收进来。
        "--collect-submodules", "xml",
        "--hidden-import", "xml.etree.ElementTree",
        "--hidden-import", "xml.etree.cElementTree",
        "--add-binary", "%s%s." % (os.path.join(BASE_PY, "DLLs", "_sqlite3.pyd"), os.pathsep),
        "--add-binary", "%s%s." % (os.path.join(BASE_PY, "DLLs", "sqlite3.dll"), os.pathsep),
        # 让 PyInstaller 能在 采集台/ 里找到要打包的模块
        "--paths", os.path.join(ROOT, "app"),
        "--paths", os.path.join(ROOT, "采集台"),
        "--distpath", DIST,
        "--workpath", BUILD,
        "--specpath", HERE,
    ]
    for src, dst in ADD:
        full = os.path.join(ROOT, src)
        if not os.path.isdir(full):
            print("跳过不存在的目录：%s" % src)
            continue
        args += ["--add-data", "%s%s%s" % (full, os.pathsep, dst)]
    args.append(ENTRY)

    print("开始打包，约 1-3 分钟……")
    print("工作目录：%s" % ROOT)
    rc = subprocess.call(args, cwd=ROOT)
    if rc != 0:
        print("打包失败，退出码 %d" % rc)
        return rc

    exe = os.path.join(DIST, "DIC工具.exe")
    if not os.path.exists(exe):
        print("打包说成功了，但没看到 exe：%s" % exe)
        return 1
    size_mb = os.path.getsize(exe) / 1024 / 1024
    print("=" * 62)
    print("打包完成：%s" % exe)
    print("大小：%.0f MB" % size_mb)
    print("=" * 62)
    print("发给同学之前，自己先双击试一次：能不能打开页面、记一条实验、关掉重开数据还在。")
    print("=" * 62)
    print("发新版三步：")
    print("  1  改 app/version.py 的 APP_VERSION")
    print("  2  把新 exe 传到公开仓库的 Releases")
    print("  3  跑 打包\\make_version_json.py 生成 version.json，再提交推送")
    return 0


if __name__ == "__main__":
    sys.exit(main())
