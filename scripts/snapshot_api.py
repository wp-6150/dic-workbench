# -*- coding: utf-8 -*-
"""后端「接口账本」：用临时库起一次服务，把每个 GET 接口的返回形状拍成快照。

为什么要有它（评审 S0）：server.py 两千行、三十多条路由，接下来要拆成 repos/services/api。
拆的时候最怕「状态码变了 / 字段名变了 / 少了个键」这种静默漂移 —— 前端不会报错，只是显示空白。
这份快照只记形状（键名与类型、数组元素形状），不记数值，所以改数据不会误报。

用法：
    .venv/Scripts/python.exe scripts/snapshot_api.py --write   # 首次或有意改接口后重拍
    .venv/Scripts/python.exe scripts/snapshot_api.py --check   # 日常/提交前；有漂移退出码 1

约束：只在临时库副本上跑（DIC_DB_PATH 指到 out/_test_tmp/），不碰真 dic.db。
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 8011
SNAP = os.path.join(ROOT, "scripts", "api_snapshot.json")
TMPDIR = os.path.join(ROOT, "out", "_test_tmp")
# 每次运行用唯一临时库名：既不删旧文件（避开 Windows 句柄延迟 / 沙箱 os.remove 拦截），
# 也保证两次检查互不干扰。旧的 snap*.db 留在 out/_test_tmp 里，不影响任何东西。
TMPDB = os.path.join(TMPDIR, "snap_%d.db" % os.getpid())


def shape(v, depth=0):
    if depth > 6:
        return "deep"
    if isinstance(v, dict):
        return {k: shape(x, depth + 1) for k, x in sorted(v.items())}
    if isinstance(v, list):
        return [shape(v[0], depth + 1)] if v else []
    if isinstance(v, bool):
        return "bool"
    if v is None:
        return "null"
    if isinstance(v, (int, float)):
        return "number"
    return "string"


def same(a, b):
    """形状是否一致。**空数组视作「列表的通配」**：数组里有没有元素取决于数据库当前有几条记录，
    那是数据差异、不是接口形状漂移。不加这一条，账本会在「库被清空的那一瞬间」假报红
    （2026-12-02 真踩过：/api/calib/{lid} 的 items 在自检清库时是 []，之后有 4 条 → 误判）。"""
    if isinstance(a, list) or isinstance(b, list):
        if not (isinstance(a, list) and isinstance(b, list)):
            return False
        if not a or not b:
            return True
        return same(a[0], b[0])
    if isinstance(a, dict) or isinstance(b, dict):
        if not (isinstance(a, dict) and isinstance(b, dict)):
            return False
        return sorted(a) == sorted(b) and all(same(a[k], b[k]) for k in a)
    return a == b


def http(path):
    url = "http://127.0.0.1:%d%s" % (PORT, path)
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            body = r.read()
            try:
                return r.status, shape(json.loads(body.decode("utf-8")))
            except Exception:
                return r.status, "not-json"
    except urllib.error.HTTPError as e:
        try:
            return e.code, shape(json.loads(e.read().decode("utf-8")))
        except Exception:
            return e.code, "error-body"


def port_open(p):
    s = socket.socket()
    s.settimeout(0.4)
    try:
        return s.connect_ex(("127.0.0.1", p)) == 0
    finally:
        s.close()


def _stop(proc):
    """结束临时服务并等它真正退出，否则下次 boot 删库会撞上未释放的句柄（D41 同类问题）。"""
    if proc is None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
            proc.wait(timeout=5)
        except Exception:
            pass


def boot():
    os.makedirs(TMPDIR, exist_ok=True)
    src = os.path.join(ROOT, "dic.db")
    if os.path.isfile(src):
        shutil.copy2(src, TMPDB)
    # 更新检查会连外网：账本只关心形状，把它指到本地死端口（立刻失败、不联网、不拖慢）
    env = dict(os.environ, DIC_DB_PATH=TMPDB, DIC_UPDATE_TIMEOUT="0.3",
               DIC_UPDATE_MANIFEST="http://127.0.0.1:9/version.json")
    py = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
    if not os.path.isfile(py):
        py = sys.executable
    proc = subprocess.Popen([py, "app/server.py", "--port", str(PORT)], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + 30
    while time.time() < end:
        if port_open(PORT):
            return proc
        time.sleep(0.4)
    _stop(proc)
    raise SystemExit("[失败] 临时库服务没起来")


def main():
    write = "--write" in sys.argv
    proc = boot()
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/openapi.json" % PORT, timeout=10) as r:
            spec = json.loads(r.read().decode("utf-8"))
        gets = sorted(p for p, m in spec["paths"].items()
                      if "get" in m and p.startswith("/api/"))
        probe = []
        for p in gets:
            url = (p.replace("{lid}", "lab-0001").replace("{fid}", "f-nope")
                    .replace("{sid}", "s-1").replace("{cid}", "c-nope"))
            if "{" in url:
                continue
            probe.append((p, url))
        # 注意：json 读回来是 list、这里是 tuple，直接比永远不等（第一版就这么假报了）
        cur = {"routes": {p: list(http(u)) for p, u in probe}, "route_count": len(spec["paths"])}
    finally:
        _stop(proc)

    if write:
        with open(SNAP, "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False, indent=1, sort_keys=True)
        print("[写盘] %d 个 GET 接口、%d 条路由 → %s" % (len(cur["routes"]), cur["route_count"], SNAP))
        return 0

    if not os.path.isfile(SNAP):
        print("[失败] 没有快照：先跑 --write")
        return 1
    old = json.load(open(SNAP, encoding="utf-8"))
    bad = []
    if old.get("route_count") != cur["route_count"]:
        bad.append("路由总数变了：%s → %s" % (old.get("route_count"), cur["route_count"]))
    for p, nowv in cur["routes"].items():
        nowv = list(nowv)
        was = (old.get("routes") or {}).get(p)
        if was is None:
            bad.append("新增接口 %s：%s" % (p, nowv[0]))
        elif was[0] != nowv[0] or not same(was[1], nowv[1]):
            bad.append("形状/状态变了 %s：%s → %s" % (
                p, json.dumps(was[1], ensure_ascii=False, sort_keys=True)[:220],
                json.dumps(nowv[1], ensure_ascii=False, sort_keys=True)[:220]))
    for p in (old.get("routes") or {}):
        if p not in cur["routes"]:
            bad.append("接口没了 %s" % p)
    if bad:
        print("[失败] 接口账本对不上，共 %d 处：" % len(bad))
        for b in bad[:12]:
            print("  - " + b)
        return 1
    print("[通过] 接口账本一致：%d 条路由 / %d 个 GET 接口形状未变" % (cur["route_count"], len(cur["routes"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
