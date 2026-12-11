#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""DIC 课设工作台 · 本地服务（FastAPI 入口）

接口按主题拆在 app/ 下的同级模块里（2026-12-03 拆的：两千行单文件会让"一个文件看完全部接口"失效）：
  common.py     共用工具与运行期常量（错误口径 _err / 资料层读写 / 行转换 / 台账）
  api_base.py   健康检查、bootstrap、总览          api_labs.py    实验增删改查与导入导出
  bootstrap.py  启动期灌数据（labs.json / handouts）
  api_sync.py   参数引用候选 + 用户反馈          api_export.py  交付包导出
  api_drafts.py 讲义与名词卡草稿与发布             api_tasks.py   任务看板与内容台账
  api_learn.py  复述评分 / 学习进度 / 讲义正文      pages.py       页面路由 + favicon + 404
  api_export_photos.py  照片与实验数据打包 zip（发给同学用）
每个模块都有 register(app)，由本文件调用一次；这里只剩 app 创建、中间件、各模块注册、
静态目录挂载、启动灌数据与 main()。

设计纪律（照抄英语工作台，理由一致）：
  · 无构建链：前端是原生 HTML/CSS/JS，不引任何 npm 依赖，十几二十年后还能跑。
  · 离线可用：不发出任何外部请求，断网照跑。
  · 资料 / 记录分离：资料在 data/*.json，记录在 dic.db。
  · 实验板块**初始为空**，内容由使用者自己添加（项目名称 / 流程 / 实验数据 / 结果）。

启动：  python app/server.py            （默认 http://127.0.0.1:8770）
        python app/server.py --port 8123
"""
from __future__ import annotations

import argparse
import mimetypes
import os
import sys

from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

# 讲义配图里有 .webp（迭代20 换回正确的那份 docx 后出现的）。
# Python 的 mimetypes 认不出 webp（guess_type('a.webp') → (None, None)），
# Starlette 的 StaticFiles 会把认不出的类型发成 application/octet-stream，
# 而浏览器对 octet-stream 的 <img> 是**拒绝渲染**的 —— 图会变成裂图标。
# 一行注册，零依赖。
mimetypes.add_type("image/webp", ".webp")

import seed as _seed

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402

import paths  # noqa: E402  （同目录的 app/paths.py：只读资源 vs 可写数据）

# 拆分后的同级模块：server.py 只负责创建与挂载，模块之间单向依赖 common / db / seed / paths。
import api_base  # noqa: E402
import api_drafts  # noqa: E402
import api_export  # noqa: E402
import api_labs  # noqa: E402
import api_learn  # noqa: E402
import api_sync  # noqa: E402
import api_update  # noqa: E402
import api_tasks  # noqa: E402  （任务/台账的处理函数，拆分前就没有挂路由，这里照样不挂）
import api_export_photos  # noqa: E402
import pages  # noqa: E402
from bootstrap import _bootstrap_handouts, _bootstrap_labs  # noqa: E402
from common import DATA, DEFAULT_UPLOAD_TYPES, HANDOUTS, OUT, STATIC, UPLOADS  # noqa: E402
from common import _read_json  # noqa: E402


app = FastAPI(title="DIC 课设工作台", docs_url=None, redoc_url=None)


# ---- 口令层（2026-12-01）--------------------------------------------------
# 默认只绑 127.0.0.1，但写接口（编辑实验、上传方案）仍留一层兜底：万一有人用 --host 开放，也还有口令。
# 账号在 data/auth.json（用根目录的「设置口令.bat」写），没有这个文件就不设防。
import auth as _auth  # noqa: E402  （app/auth.py，与本文件同目录）

_AUTH_USERS = _auth.load_users(os.path.join(DATA, "auth.json"))


@app.middleware("http")
async def _require_login(request: Request, call_next):
    if not _auth.is_local(request.client.host if request.client else None) and \
            not _auth.check_basic(request.headers.get("authorization"), _AUTH_USERS):
        return Response("需要登录（账号密码是「设置口令.bat」里设的那份）", status_code=401,
                        # 注意：HTTP 头只能放 ASCII。realm 里写中文会让这条 401 自己变成 500（已踩过）。
                        headers={"WWW-Authenticate": 'Basic realm="DIC Workbench"'})
    return await call_next(request)


@app.middleware("http")
async def _no_cache_static(request: Request, call_next):
    """静态资源一律 no-cache。
    为什么：这是本机单人工作台，改一行 JS 就要立刻看到效果；浏览器按启发式缓存
    app.js 时，新代码要等好几分钟才生效（实测在重构里踩过：页面一直停在旧骨架）。
    """
    resp = await call_next(request)
    if request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


# ---- 各模块挂载（顺序＝拆分前这些接口在文件里出现的先后）-------------------
api_base.register(app)
api_labs.register(app)
api_sync.register(app)
api_export.register(app)
api_export_photos.register(app)
api_drafts.register(app)
api_learn.register(app)
api_update.register(app)
pages.register(app)

app.mount("/static", StaticFiles(directory=STATIC), name="static")

if os.path.isdir(UPLOADS):
    app.mount("/uploads", StaticFiles(directory=UPLOADS), name="uploads")

# 讲义附件：目录可能是首次启动才建的，这里先建再挂，避免"第一次跑就 404"
os.makedirs(HANDOUTS, exist_ok=True)
app.mount("/handouts", StaticFiles(directory=HANDOUTS), name="handouts")

# 实验的「能改」这一层放在单独模块里（2026-11-29）：归档删除 / 拍摄文件夹 / 方案上传。
# 在这里注册一次；路径都以 /api/labs/... 开头，与上面已有的实验接口不冲突。
import lab_extra as _lab_extra

_lab_extra.install(app)

# 采集台（Flask，8321）的生命周期也单独一层：实验页上的「启动采集台」按钮打这三条。
import capture_service as _capture

app.post("/api/capture/start")(_capture.start)
app.get("/api/capture/status")(_capture.status)
app.post("/api/capture/stop")(_capture.stop)


def main():
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1",
                    help="只给本机用。分享给同学请直接发打包好的 exe，不要把服务开放到网络上")
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--reload", action="store_true")
    args = ap.parse_args()

    # 打包成 exe 时，可写目录一开始是空的 —— 先把种子数据从 exe 内部补过来。
    # 源码形态（启动.bat）下这是空操作：两边本来就是同一个目录。
    seeded = paths.seed_writable_dir()
    if seeded:
        print("  首次运行      已铺好 %d 项种子数据到 %s" % (len(seeded), paths.APP_ROOT))

    db.init_db()
    os.makedirs(UPLOADS, exist_ok=True)
    os.makedirs(HANDOUTS, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    # 首次启动把资料层落盘，方便直接改 JSON
    _read_json("course.json", _seed.DEFAULT_COURSE)
    for _pid in ("A", "B", "C"):
        _read_json(f"pipeline-{_pid.lower()}.json",
                   {"part": _pid, "steps": _seed.DEFAULT_FLOWS[_pid]})
    _read_json("terms.json", _seed.DEFAULT_TERMS)
    _read_json("animations.json", _seed.DEFAULT_ANIMATIONS)
    _read_json("upload_types.json", DEFAULT_UPLOAD_TYPES)
    _bootstrap_labs()
    _bootstrap_handouts()

    print("=" * 62)
    print("  DIC 课设工作台")
    print("  打开这个地址  http://127.0.0.1:%d" % args.port)
    if _AUTH_USERS:
        print("  访问口令      已启用，账号 %d 个：%s" % (len(_AUTH_USERS), "、".join(_AUTH_USERS)))
    else:
        print("  访问口令      **没设**：谁连进来都能改数据，给同学用之前先双击「设置口令.bat」")
    print(f"  数据库 {db.DB_PATH}")
    print("=" * 62)
    # 关工作台时顺带把采集台也关掉：它开着就一直占着两台相机，下次启动会"打不开"。
    import atexit
    atexit.register(_capture.stop)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()