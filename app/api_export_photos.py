# -*- coding: utf-8 -*-
"""API · 照片与实验数据打包导出（/api/labs/captures/{cid}/export 与 /api/labs/{lid}/captures/export）。

为什么要有这一层：共享方式已改成「发 exe + 发 zip」——
同学拿到的不该是一串网址，而是一份解压就能看的东西。
本模块只读不写：照片原样拷进 zip，记录从库里取，不动任何文件。

包里的结构（解压后）：
    <会话名>/
        说明.txt          这份包是什么、怎么复现
        拍摄记录.json      这一组的棋盘格规格、张数、文件夹
        实验记录.json      实验本身 + 三步标定状态
        照片/左/…  照片/右/…   原始照片（含采集台写进去的 raw 子目录）
        采集台数据/…        采集台按会话名另存的目录（存在才收）
"""
from __future__ import annotations

import io
import json
import os
import zipfile

import db

from common import _err, lab_row, now

SKIP_DIRS = {"__pycache__", ".git"}
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}


def _add_tree(z: "zipfile.ZipFile", root: str, arc: str) -> tuple:
    """把 root 下的文件按原目录结构塞进 zip。返回 (文件数, 字节数)。"""
    n = 0
    size = 0
    if not root or not os.path.isdir(root):
        return 0, 0
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            full = os.path.join(base, f)
            rel = os.path.relpath(full, root)
            z.write(full, os.path.join(arc, rel).replace(os.sep, "/"))
            try:
                size += os.path.getsize(full)
            except OSError:
                pass
            n += 1
    return n, size


def _count_photos(root: str) -> int:
    n = 0
    if not root or not os.path.isdir(root):
        return 0
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        n += sum(1 for f in files if os.path.splitext(f)[1].lower() in PHOTO_EXT)
    return n


def _lab_records(conn, lab_id: str) -> dict:
    """实验记录：实验本身 + 三步标定状态（原样给，不做删减）。"""
    lab = conn.execute("SELECT * FROM lab WHERE id=?", (lab_id,)).fetchone()
    stages = [dict(r) for r in conn.execute(
        "SELECT * FROM calib_stage WHERE lab_id=? ORDER BY stage", (lab_id,))]
    return {"实验": lab_row(lab) if lab else None, "标定步骤": stages}


def _readme(group: dict, lab: dict, n_l: int, n_r: int) -> str:
    cols = group.get("board_cols") or 0
    rows = group.get("board_rows") or 0
    sq = group.get("square_mm") or 0
    if cols and rows and sq:
        board = "棋盘格内角点 %d 列 × %d 行，方格边长 %s mm（内角点 = 格数减一）" % (cols, rows, sq)
    else:
        board = "这一组没记棋盘格规格（建组时还没要求填）—— 标定程序没有它算不出毫米尺度"
    lines = [
        "这一份包：照片 + 实验数据",
        "=" * 40,
        "",
        "实验名称：%s" % ((lab or {}).get("name") or "未命名"),
        "照片会话：%s" % (group.get("session") or ""),
        "导出时间：%s" % now(),
        "",
        "棋盘格规格：%s" % board,
        "照片张数：左 %d 张、右 %d 张" % (n_l, n_r),
        "",
        "包内文件",
        "-" * 40,
        "照片\\左、照片\\右  ……原始照片（原样拷贝，没有压缩、没有改名）",
        "拍摄记录.json        ……这一组的规格、张数与原始文件夹路径",
        "实验记录.json        ……实验本身 + 三步标定（获取相机 / 单目标定 / 双目标定）的状态",
        "采集台数据\\         ……采集台按会话名另存的目录（有才收）",
        "",
        "怎么用",
        "-" * 40,
        "按《使用说明》第三节「把成果发给同学：发 exe + 发 zip」里的那一小节做 ——",
        "这份包只是数据，不重复抄一遍操作步骤（抄两份一定会有一份变旧）。",
        "照片本身用任何看图软件都能打开；不改文件名就能和上面的记录对上。",
        "",
    ]
    return "\r\n".join(lines)


def _zip_groups(groups: list, conn, top_dir: str = "", extra_root: dict = None) -> bytes:
    """打包一组或多组。top_dir 为空时，每组自己就是最外层目录。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if extra_root:
            # 顶层再放一份实验记录：解压后只看根目录就知道这是哪条实验
            for name, obj in extra_root.items():
                z.writestr(os.path.join(top_dir, name),
                           json.dumps(obj, ensure_ascii=False, indent=2))
        for g in groups:
            sess = (g.get("session") or g.get("id") or "session")
            base = os.path.join(top_dir, sess) if top_dir else sess
            lab = (g.get("实验") or {})
            n_l = _count_photos(g.get("dir_l") or "")
            n_r = _count_photos(g.get("dir_r") or "")
            z.writestr(os.path.join(base, "说明.txt"), _readme(g, lab, n_l, n_r))
            z.writestr(os.path.join(base, "拍摄记录.json"),
                       json.dumps({k: v for k, v in g.items() if k != "实验"},
                                  ensure_ascii=False, indent=2))
            z.writestr(os.path.join(base, "实验记录.json"),
                       json.dumps({"实验": g.get("实验"), "标定步骤": g.get("标定步骤")},
                                  ensure_ascii=False, indent=2))
            _add_tree(z, g.get("dir_l") or "", os.path.join(base, "照片", "左"))
            _add_tree(z, g.get("dir_r") or "", os.path.join(base, "照片", "右"))
            # 采集台有时按会话名另存一个同名目录（不带 _L/_R 后缀），有就一起收进去
            parent = os.path.dirname(g.get("dir_l") or "")
            plain = os.path.join(parent, sess) if parent else ""
            if plain and os.path.isdir(plain):
                _add_tree(z, plain, os.path.join(base, "采集台数据"))
    return buf.getvalue()


def _group_rows(conn, where: str, args: tuple) -> list:
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM lab_capture WHERE %s ORDER BY created_at" % where, args)]
    out = []
    for r in rows:
        rec = _lab_records(conn, r.get("lab_id") or "")
        r["实验"] = rec["实验"]
        r["标定步骤"] = rec["标定步骤"]
        out.append(r)
    return out


def api_capture_export(cid: str):
    """一组的 zip：照片 + 这一组的拍摄记录 + 实验记录。"""
    from fastapi.responses import Response
    conn = db.connect()
    row = conn.execute("SELECT * FROM lab_capture WHERE id=?", (cid,)).fetchone()
    if not row:
        raise _err(404, "这一组照片不存在", "刷新页面后重试；如果刚删过，它已经不在库里了")
    groups = _group_rows(conn, "id=?", (cid,))
    sess = groups[0].get("session") or "session"
    data = _zip_groups(groups, conn, "", extra_root=None)
    return Response(content=data, media_type="application/zip",
                    headers={"Content-Disposition":
                             'attachment; filename="dic-photos-%s.zip"' % sess})


def api_lab_captures_export(lid: str):
    """一个实验的全部照片：每组一个子目录，另附一份实验记录。"""
    from fastapi.responses import Response
    conn = db.connect()
    lab = conn.execute("SELECT * FROM lab WHERE id=?", (lid,)).fetchone()
    if not lab:
        raise _err(404, "实验不存在", "它可能已被删除；刷新页面后重试")
    groups = _group_rows(conn, "lab_id=?", (lid,))
    if not groups:
        raise _err(404, "这条实验还没有照片", "先在实验页的「数据」页新建一组空文件夹并拍照，再回来导出")
    # 包内目录名用中文，但 **HTTP 头的文件名只能是 ASCII** ——
    # 中文塞进 Content-Disposition 会让这条 200 自己变成 500（已踩过一次）。
    top = "DIC-照片-" + (lid or "lab")
    data = _zip_groups(groups, conn, top,
                       extra_root={"实验记录.json": _lab_records(conn, lid)})
    return Response(content=data, media_type="application/zip",
                    headers={"Content-Disposition":
                             'attachment; filename="dic-photos-%s.zip"' % (lid or "lab")})


def register(app) -> None:
    """把本模块的接口挂到 app 上 —— server.py 里只调用一次。"""
    app.get("/api/labs/captures/{cid}/export")(api_capture_export)
    app.get("/api/labs/{lid}/captures/export")(api_lab_captures_export)
