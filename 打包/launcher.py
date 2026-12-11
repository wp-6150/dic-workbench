# -*- coding: utf-8 -*-
"""打包成 exe 时的入口：选一个要开的服务，然后把浏览器打开。

为什么要有这个文件
------------------
`启动.bat` 是给"装了 Python 的人"用的；exe 是给"什么都没有的人"用的。
两者跑的是同一份代码，区别只在入口 —— 所以这个文件里不写任何业务逻辑，
只做三件事：问一句要开哪个、起服务、打开浏览器。

改服务端口：工作台默认 8770，采集台默认 8321。
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser

# 打包后 exe 把自己解压到临时目录，app/ 里的模块已经在里面了；
# 源码形态下要从 app/ 目录里 import。这一行两种形态都对。
_BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _sub in ("app", "采集台"):
    _p = os.path.join(_BASE, _sub)
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

WORKBENCH_PORT = int(os.environ.get("DIC_WORKBENCH_PORT") or 8770)
CAPTURE_PORT = int(os.environ.get("DIC_CAPTURE_PORT") or 8321)
# 自检时用：设了就不开浏览器，省得试跑时弹一堆窗口。
NO_BROWSER = os.environ.get("DIC_NO_BROWSER") == "1"


def _port_busy(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.4)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _open_browser_later(url: str, delay: float = 1.5) -> None:
    if NO_BROWSER:
        return

    def run() -> None:
        time.sleep(delay)
        try:
            webbrowser.open(url)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()


def run_workbench() -> None:
    import uvicorn
    import server

    if _port_busy(WORKBENCH_PORT):
        print(f"端口 {WORKBENCH_PORT} 已经被占用 —— 多半是上一次开的窗口还没关。")
        print(f"直接打开 http://127.0.0.1:{WORKBENCH_PORT} 试试；不行就关掉那个黑窗口再双击一次。")
        _open_browser_later(f"http://127.0.0.1:{WORKBENCH_PORT}", 0.3)
        if not NO_BROWSER:
            input("按回车关闭本窗口...")
        return

    print("=" * 62)
    print("  DIC 课设工作台 · 正在启动，请稍候（首次启动约 10 秒）")
    print("=" * 62)
    # 直接调 server.main()，让它的启动日志、建库、铺种子数据全都照旧走一遍。
    sys.argv = ["server.py", "--host", "127.0.0.1", "--port", str(WORKBENCH_PORT)]
    _open_browser_later(f"http://127.0.0.1:{WORKBENCH_PORT}", 3.0)
    server.main()


def run_capture() -> None:
    import web_capture
    sys.argv = ["web_capture.py", "--auto", "--host", "127.0.0.1", "--port", str(CAPTURE_PORT)]
    _open_browser_later(f"http://127.0.0.1:{CAPTURE_PORT}", 3.0)
    web_capture.main()


def _version_line() -> str:
    # 发出去的 exe 一堆同名文件，得能在菜单上看出手上这个是哪一版；
    # 读不出来就少印一行 —— 版本号读失败不该变成打不开程序。
    try:
        import version
        return "  版本 %s · 打包于 %s" % (version.APP_VERSION, version.build_date())
    except Exception:
        return "  版本：读不出来（app/version.py 不在包里）"


def _print_menu() -> None:
    print("=" * 62)
    print("  DIC 课设工具")
    print(_version_line())
    print("=" * 62)
    print("  1  工作台（看讲义、记实验、导入导出数据）")
    print("  2  采集台（接两台相机拍照 —— 先插好相机再选这个）")
    print("=" * 62)


def _run(choice: str) -> None:
    if choice == "2":
        run_capture()
    else:
        run_workbench()


def _argv_choice(argv: list) -> str:
    # app/api_update.py 生成的批处理用 start "" "%TARGET%" --workbench 重启新 exe，
    # 那一刻没人在键盘前，所以带参数就必须跳过菜单。
    for arg in argv:
        if arg == "--workbench":
            return "1"
        if arg == "--capture":
            return "2"
    return ""


def main() -> None:
    direct = _argv_choice(sys.argv[1:])
    if direct:
        _run(direct)
        return
    _print_menu()
    try:
        choice = input("输入 1 或 2，回车确认：").strip()
    except (EOFError, KeyboardInterrupt):
        choice = os.environ.get("DIC_CHOICE") or "1"
    _run(choice)


if __name__ == "__main__":
    main()
