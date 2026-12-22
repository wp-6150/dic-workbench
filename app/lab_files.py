# -*- coding: utf-8 -*-
"""实验编辑层的文件侧：路径常量、拍摄文件夹、方案落盘。

2026-12 从 app/lab_extra.py 纯搬家而来：被搬的代码逐字未改。
lab_extra.py 的 install() 会把这些名字 import 回去，对外名字照旧可用。
"""
from __future__ import annotations

import json
import os
import paths as _paths
from datetime import datetime
from fastapi import HTTPException


ROOT = _paths.APP_ROOT                      # 可写数据所在目录（打包后 = exe 旁边）
DATA = _paths.DATA
UPLOADS = _paths.UPLOADS
FILE_ROOT = os.path.join(UPLOADS, "lab-files")

MAX_BYTES = 50 * 1024 * 1024
ALLOW_EXT = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
             ".png", ".jpg", ".jpeg", ".webp", ".md", ".txt"}
PHOTO_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _err(status: int, what: str, todo: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": what, "todo": todo})


def _capture_root() -> str:
    """照片根目录：沿用 data/capture.json 里已经配好的 out，没配就落到 uploads/runs。

    capture.json 里记的是**绝对路径**（当初在谁电脑上配的，就写着谁的盘符）。
    打包发给同学之后那个路径当然不存在 —— 这时候退回本机的 数据/runs，
    否则实验页会连着几秒钟去访问一个不存在的盘，然后显示"0 张"。
    """
    p = os.path.join(DATA, "capture.json")
    try:
        with open(p, encoding="utf-8") as f:
            out = (json.load(f) or {}).get("out") or ""
    except Exception:
        out = ""
    if out:
        if not os.path.isabs(out):
            out = os.path.join(_paths.APP_ROOT, out)
        if os.path.isdir(out):
            return out
    local = os.path.join(_paths.APP_ROOT, "数据", "runs")
    return local if os.path.isdir(local) else os.path.join(UPLOADS, "runs")


def _side_dir(d: str, side: str) -> str:
    """在 d 底下找「这一侧」的图片目录。

    真实采集会话是一整个目录（20261126T154734_L1R2/），左右两张图分别在
    raw\\left 与 raw\\right 里；本工作台自己建的组是 xxx_L / xxx_R 两个平铺目录。
    两种都要能数：先找名字就是 left / right 的最浅一层子目录，找不到就用 d 本身。
    """
    want = "left" if side == "L" else "right"
    if not d or not os.path.isdir(d):
        return ""
    hits = []
    for cur, subs, _files in os.walk(d):
        for s in subs:
            if s.lower() == want:
                hits.append(os.path.join(cur, s))
        if hits:
            break          # 取最浅的一层，别钻进更深处的同名目录
    return hits[0] if hits else d


def _count_photos(d: str, side: str = "L") -> int:
    """这一侧的照片张数：**递归数**（raw\\left 这类子目录里的也算），不写死。"""
    base = _side_dir(d, side)
    if not base:
        return 0
    n = 0
    for _cur, _subs, files in os.walk(base):
        for name in files:
            if os.path.splitext(name)[1].lower() in PHOTO_EXT:
                n += 1
    return n


def _write_board(dirs, cols: int, rows: int, square_mm: float, lid: str, session: str) -> None:
    """把棋盘格规格各写一份到左右目录，供采集台 / 标定程序直接读。"""
    body = json.dumps({"cols": cols, "rows": rows, "square_mm": square_mm,
                       "lab_id": lid, "session": session}, ensure_ascii=False, indent=1)
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        try:
            with open(os.path.join(d, "board.json"), "w", encoding="utf-8") as f:
                f.write(body)
        except OSError as e:
            raise _err(500, "棋盘格规格写不进文件夹", "%s 不可写：%s" % (d, e))


def _board_spec(payload) -> dict:
    """取出三个必填的棋盘格字段。缺一个就不许建组 —— 没规格的组标定不出毫米。"""
    p = payload or {}
    out = {}
    for key, cn, kind in (("board_cols", "列方向内角点", int),
                          ("board_rows", "行方向内角点", int),
                          ("square_mm", "方格边长 mm", float)):
        raw = p.get(key)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            raise _err(400, "棋盘格规格没填全（缺「%s」）" % cn,
                       "列方向内角点 / 行方向内角点 / 方格边长 三样都要填 —— "
                       "棋盘格规格决定照片里的像素怎么换算成毫米，缺一个就标不出来")
        try:
            val = kind(str(raw).strip())
        except (TypeError, ValueError):
            raise _err(400, "「%s」不是数字" % cn, "填纯数字，例如列 9 / 行 6 / 方格 25")
        if val <= 0:
            raise _err(400, "「%s」要大于 0" % cn, "填纯数字，例如列 9 / 行 6 / 方格 25")
        out[key] = val
    if out["board_cols"] < 2 or out["board_rows"] < 2:
        raise _err(400, "内角点太少（每边至少 2 个）",
                   "棋盘格内角点 = 格数减一：9×6 的板就填列 9、行 6")
    return out


def _need_lab(conn, lid: str):
    row = conn.execute("SELECT * FROM lab WHERE id=? AND deleted_at IS NULL", (lid,)).fetchone()
    if not row:
        raise _err(404, "实验不存在或已归档", "刷新页面后重试；已归档的实验先恢复再操作")
    return row
