# -*- coding: utf-8 -*-
"""写口令文件（一次写两处，保证工作台和采集台用的是同一批账号）。

用法（一般由根目录的「设置口令.bat」调用，不用手敲）：
    python scripts/set_password.py
    ? 每行一个：账号:密码   （直接回车结束）

写两份：
    DIC课设工作台\\data\\auth.json
    05_标定方案\\程序\\采集台\\auth.json
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGETS = [
    os.path.join(ROOT, "data", "auth.json"),
    os.path.join(os.path.dirname(ROOT), "05_标定方案", "程序", "采集台", "auth.json"),
]


def main() -> int:
    print("给同学发账号：一行一个，格式  名字:密码")
    print("例：  小明:abcd1234")
    print("直接回车结束。")
    users = {}
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            break
        line = line.replace("：", ":").replace("　", " ")   # 中文输入法常打出全角冒号
        name, sep, pwd = line.partition(":")
        name, pwd = name.strip(), pwd.strip()
        if not sep or not name or not pwd:
            print("  格式不对，跳过：%s" % line)
            continue
        if len(pwd) < 6:
            print("  密码太短（至少 6 位），跳过：%s" % name)
            continue
        users[name] = pwd
        print("  记下 %s" % name)
    if not users:
        print("\n没有输入任何账号，什么都没改。")
        return 1

    payload = json.dumps({"users": users}, ensure_ascii=False, indent=2)
    for path in TARGETS:
        d = os.path.dirname(path)
        if not os.path.isdir(d):
            print("  跳过（目录不存在）：%s" % path); continue
        with open(path, "w", encoding="utf-8") as f:
            f.write(payload)
        print("  已写入：%s" % path)
    print("\n账号 %d 个：%s" % (len(users), "、".join(users)))
    print("**要重启服务才生效**（关掉黑窗口，重新双击 启动.bat / 0-启动-拍照与处理.bat）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
