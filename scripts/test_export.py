#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""照片 + 实验数据打包导出（共享方式：发 exe + 发 zip）的回归测试。

守的是用户能感受到的两件事：**包里该有的文件都在**、**该报错的时候给中文话**。
不查内部实现（不查函数名、不查调用次数）—— 换个写法只要包没变，它就照样通过。

用法：  .venv/Scripts/python.exe scripts/test_export.py
        加 --quiet 只打印结论（accept.py 里就这么调）

自起服务：临时库 + 临时端口，不碰真 dic.db；造的会话目录跑完自己删。
"""
from __future__ import annotations

import io
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = os.path.join(ROOT, "out", "_test_tmp")


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Checks:
    def __init__(self, quiet: bool):
        self.n = 0
        self.bad = []
        self.quiet = quiet

    def add(self, name: str, ok, detail: str = "") -> None:
        self.n += 1
        if ok:
            if not self.quiet:
                print("  [通过] %s%s" % (name, ("  —— " + detail) if detail else ""))
        else:
            self.bad.append(name)
            print("  [失败] %s%s" % (name, ("  —— " + detail) if detail else ""))

    def summary(self) -> int:
        print("\n[小结] 通过 %d 条，失败 %d 条" % (self.n - len(self.bad), len(self.bad)))
        return 0 if not self.bad else 1


def main() -> int:
    quiet = "--quiet" in sys.argv
    if not quiet:
        print("=" * 60)
        print("照片 + 实验数据打包导出")
        print("=" * 60)
    os.makedirs(TMP, exist_ok=True)
    port = free_port()
    # 每次用唯一库名：Windows 上旧服务可能还攥着上一轮 db 的句柄，os.remove 会抛
    # PermissionError（2026-12-20 实测 accept.py 卡在这一条）。改名而非删旧文件，
    # 与 snapshot_api.py 的做法一致；跑完按后缀清理只删本轮这份，不碰别人的。
    db = os.path.join(TMP, "export_selftest_%d.db" % os.getpid())
    env = dict(os.environ)
    env["DIC_DB_PATH"] = db
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    log = open(os.path.join(TMP, "export_selftest.log"), "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "app", "server.py"),
                             "--port", str(port)], cwd=ROOT, env=env,
                            stdout=log, stderr=subprocess.STDOUT)
    c = Checks(quiet)
    made = []

    def call(path, method="GET", body=None):
        url = "http://127.0.0.1:%d%s" % (port, path)
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    try:
        up = False
        for _ in range(160):
            try:
                if call("/api/health")[0] == 200:
                    up = True; break
            except Exception:
                pass
            time.sleep(0.5)
        if not up:
            print("  [失败] 服务没起来（看 out/_test_tmp/export_selftest.log）")
            return 1

        labs = json.loads(call("/api/labs")[1])
        lid = labs[0]["id"]
        st, body, _ = call("/api/labs/%s/captures" % lid, "POST",
                           {"board_cols": 11, "board_rows": 8, "square_mm": 8})
        cap = json.loads(body)
        dl, dr, sess = cap["dir_l"], cap["dir_r"], cap["session"]
        made += [dl, dr]
        c.add("建组后两个照片文件夹真在磁盘上", os.path.isdir(dl) and os.path.isdir(dr))
        # 造两张假照片 + 采集台的 raw 子目录 + 采集台另存的同名会话目录
        os.makedirs(os.path.join(dl, "raw", "left"), exist_ok=True)
        open(os.path.join(dl, "P0001_L.png"), "wb").write(b"\x89PNG-left")
        open(os.path.join(dl, "raw", "left", "P0001_L.png"), "wb").write(b"\x89PNG-raw")
        open(os.path.join(dr, "P0001_R.png"), "wb").write(b"\x89PNG-right")
        sessdir = os.path.join(os.path.dirname(dl), sess)
        os.makedirs(os.path.join(sessdir, "qc"), exist_ok=True)
        open(os.path.join(sessdir, "session.json"), "w", encoding="utf-8").write("{}")
        made.append(sessdir)

        st, data, _ = call("/api/labs/captures/%s/export" % cap["id"])
        c.add("一组照片能导出（HTTP 200 且是真 zip）",
              st == 200 and data[:2] == b"PK", "HTTP %s，%d 字节" % (st, len(data)))
        names = zipfile.ZipFile(io.BytesIO(data)).namelist() if st == 200 else []
        joined = "\n".join(names)
        c.add("包里有说明.txt（拿到包的人知道这是什么）", any(n.endswith("说明.txt") for n in names))
        c.add("左相机照片在包里", any("/照片/左/P0001_L.png" in n for n in names))
        c.add("右相机照片在包里", any("/照片/右/P0001_R.png" in n for n in names))
        c.add("采集台写进 raw 子目录的照片也在包里",
              any("/照片/左/raw/left/P0001_L.png" in n for n in names))
        c.add("采集台按会话另存的数据进了「采集台数据」",
              any("/采集台数据/session.json" in n for n in names))
        rec = [n for n in names if n.endswith("拍摄记录.json")]
        board_ok = False
        if rec:
            raw = json.loads(zipfile.ZipFile(io.BytesIO(data)).read(rec[0]).decode("utf-8"))
            board_ok = (raw.get("board_cols"), raw.get("board_rows")) == (11, 8) and float(raw.get("square_mm") or 0) == 8.0
        c.add("拍摄记录.json 带着棋盘格规格（11×8 内角点 / 8 mm）", board_ok)

        st2, data2, _ = call("/api/labs/%s/captures/export" % lid)
        names2 = zipfile.ZipFile(io.BytesIO(data2)).namelist() if st2 == 200 else []
        c.add("整条实验能一次性导出（HTTP 200 且含顶层实验记录）",
              st2 == 200 and any(n.count("/") == 1 and n.endswith("实验记录.json") for n in names2),
              "HTTP %s" % st2)

        st3, body3, _ = call("/api/labs/captures/cap-does-not-exist/export")
        detail = b""
        try:
            detail = json.loads(body3).get("detail", "")
        except Exception:
            pass
        c.add("导出不存在的组 → 404 且说人话",
              st3 == 404 and "——" in str(detail), "HTTP %s / %s" % (st3, str(detail)[:60]))

        # 没有照片的实验：建一条空实验再导出，应该是 404 而不是空 zip
        st4, body4, _ = call("/api/labs", "POST", {"name": "导出自检-空实验"})
        eid = json.loads(body4)["id"]
        st5, body5, _ = call("/api/labs/%s/captures/export" % eid)
        detail5 = b""
        try:
            detail5 = json.loads(body5).get("detail", "")
        except Exception:
            pass
        c.add("没有照片的实验导出 → 404 且说人话（不是空包）",
              st5 == 404 and "——" in str(detail5), "HTTP %s / %s" % (st5, str(detail5)[:60]))
        return c.summary()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
        for d in made:
            shutil.rmtree(d, ignore_errors=True)
        for suffix in ("", "-wal", "-shm"):
            p = db + suffix
            if os.path.exists(p):
                try: os.remove(p)
                except OSError: pass
        if not quiet:
            print("[清理] 自检建的会话目录与临时库已删")


if __name__ == "__main__":
    sys.exit(main())