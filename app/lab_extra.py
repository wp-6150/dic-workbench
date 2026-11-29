# -*- coding: utf-8 -*-
"""实验的「能改」这一层：归档删除、拍摄文件夹、方案上传（2026-11-29）。

为什么单独一个文件而不是继续写在 server.py 里：
  server.py 已经 93 KB，再往里加会让「一个文件看完全部接口」这件事失效；
  这里只做实验相关的四件事，注册函数由 server.py 调一次。

四条规则（来自 docs/decisions-ux-editing.md）：
  · 删除＝归档：lab 表打 deleted_at，页面能恢复；数据库不做真删。
  · 拍照＝手动：这里只按「日期_时分_L / _R」建两个空文件夹并把路径记下来，
    不启动任何连拍程序，张数由扫描目录实时得到。
  · 方案＝≤50 MB 的常见文档：存 uploads/lab-files/<lab>/，原文件名记在库里。
  · 全部接口都在本机，不发任何外部请求。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import datetime
from typing import Optional

from fastapi import HTTPException, UploadFile, File
from fastapi.responses import FileResponse

import db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
UPLOADS = os.path.join(ROOT, "uploads")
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
    """照片根目录：沿用 data/capture.json 里已经配好的 out，没配就落到 uploads/runs。"""
    p = os.path.join(DATA, "capture.json")
    try:
        with open(p, encoding="utf-8") as f:
            out = (json.load(f) or {}).get("out") or ""
    except Exception:
        out = ""
    return out or os.path.join(UPLOADS, "runs")


def _count_photos(d: str) -> int:
    if not d or not os.path.isdir(d):
        return 0
    n = 0
    for name in os.listdir(d):
        if os.path.splitext(name)[1].lower() in PHOTO_EXT:
            n += 1
    return n


def _need_lab(conn, lid: str):
    row = conn.execute("SELECT * FROM lab WHERE id=? AND deleted_at IS NULL", (lid,)).fetchone()
    if not row:
        raise _err(404, "实验不存在或已归档", "刷新页面后重试；已归档的实验先恢复再操作")
    return row


def install(app) -> None:
    # ---------------- 归档删除 / 恢复 ----------------
    @app.get("/api/labs/deleted")
    def api_labs_deleted():
        conn = db.connect()
        rows = conn.execute(
            "SELECT id,name,part,tags,deleted_at FROM lab WHERE deleted_at IS NOT NULL "
            "ORDER BY deleted_at DESC").fetchall()
        return [dict(r) for r in rows]

    @app.post("/api/labs/{lid}/restore")
    def api_lab_restore(lid: str):
        with db.tx() as conn:
            row = conn.execute("SELECT 1 FROM lab WHERE id=?", (lid,)).fetchone()
            if not row:
                raise _err(404, "实验不存在", "它从来没建过，或者被彻底删掉了")
            conn.execute("UPDATE lab SET deleted_at=NULL, updated_at=? WHERE id=?", (_now(), lid))
        return {"ok": True, "id": lid}

    # ---------------- 拍摄：建空的 L/R 文件夹 ----------------
    @app.get("/api/labs/{lid}/captures")
    def api_captures(lid: str):
        conn = db.connect()
        _need_lab(conn, lid)
        rows = conn.execute(
            "SELECT * FROM lab_capture WHERE lab_id=? ORDER BY created_at DESC", (lid,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["shots_l"] = _count_photos(d.get("dir_l") or "")
            d["shots_r"] = _count_photos(d.get("dir_r") or "")
            out.append(d)
        return out

    @app.post("/api/labs/{lid}/captures")
    def api_capture_new(lid: str, payload: Optional[dict] = None):
        conn = db.connect()
        _need_lab(conn, lid)
        root = _capture_root()
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        session = stamp
        k = 2
        # 同一分钟连点两次也不会覆盖前一组
        while os.path.isdir(os.path.join(root, session + "_L")) or \
                os.path.isdir(os.path.join(root, session + "_R")):
            session = "%s_%d" % (stamp, k)
            k += 1
        dir_l = os.path.join(root, session + "_L")
        dir_r = os.path.join(root, session + "_R")
        try:
            os.makedirs(dir_l, exist_ok=True)
            os.makedirs(dir_r, exist_ok=True)
        except OSError as e:
            raise _err(500, "照片文件夹建不出来", "根目录 %s 不可写：%s" % (root, e))
        cid = "cap-" + uuid.uuid4().hex[:10]
        note = ((payload or {}).get("note") or "").strip()
        with db.tx() as c:
            c.execute(
                "INSERT INTO lab_capture(id,lab_id,session,dir_l,dir_r,note,created_at) "
                "VALUES(?,?,?,?,?,?,?)", (cid, lid, session, dir_l, dir_r, note, _now()))
        return {"ok": True, "id": cid, "session": session, "dir_l": dir_l, "dir_r": dir_r}

    @app.post("/api/labs/captures/{cid}/open")
    def api_capture_open(cid: str):
        """在资源管理器里打开这一组的左相机文件夹（用户自己把照片放进去）。"""
        conn = db.connect()
        row = conn.execute("SELECT * FROM lab_capture WHERE id=?", (cid,)).fetchone()
        if not row:
            raise _err(404, "这组照片不存在", "刷新页面后重试")
        d = row["dir_l"] if os.path.isdir(row["dir_l"]) else row["dir_r"]
        if not d or not os.path.isdir(d):
            raise _err(404, "文件夹不在了", "可能被你自己挪走或删了：%s" % d)
        try:
            os.startfile(d)  # noqa: S606 —— 本机工具，故意打开资源管理器
        except Exception as e:
            raise _err(500, "打不开资源管理器", str(e))
        return {"ok": True, "opened": d}

    # ---------------- 方案上传 ----------------
    @app.get("/api/labs/{lid}/files")
    def api_lab_files(lid: str):
        conn = db.connect()
        _need_lab(conn, lid)
        rows = conn.execute(
            "SELECT id,name,ext,bytes,sha256,created_at FROM lab_file WHERE lab_id=? "
            "ORDER BY created_at DESC", (lid,)).fetchall()
        return [dict(r) for r in rows]

    @app.post("/api/labs/{lid}/files")
    async def api_lab_file_upload(lid: str, file: UploadFile = File(...)):
        conn = db.connect()
        _need_lab(conn, lid)
        name = os.path.basename(file.filename or "未命名")
        ext = os.path.splitext(name)[1].lower()
        if ext not in ALLOW_EXT:
            raise _err(400, "这种格式不收",
                       "只收 PDF / Word / Excel / PPT / 图片 / Markdown / txt；视频和大图集请走照片文件夹")
        dest_dir = os.path.join(FILE_ROOT, lid)
        os.makedirs(dest_dir, exist_ok=True)
        fid = "f-" + uuid.uuid4().hex[:10]
        dest = os.path.join(dest_dir, fid + ext)
        h = hashlib.sha256()
        size = 0
        with open(dest, "wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    out.close()
                    os.remove(dest)
                    raise _err(413, "文件超过 50 MB", "大文件请放到照片文件夹里，用共享目录拷")
                h.update(chunk)
                out.write(chunk)
        with db.tx() as c:
            c.execute(
                "INSERT INTO lab_file(id,lab_id,name,ext,bytes,sha256,path,created_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (fid, lid, name, ext, size, h.hexdigest(), dest, _now()))
        return {"ok": True, "id": fid, "name": name, "bytes": size}

    @app.get("/api/lab-files/{fid}/download")
    def api_lab_file_download(fid: str):
        conn = db.connect()
        row = conn.execute("SELECT * FROM lab_file WHERE id=?", (fid,)).fetchone()
        if not row or not os.path.isfile(row["path"]):
            raise _err(404, "文件不在了", "磁盘上找不到它，可能被手动删了")
        return FileResponse(row["path"], filename=row["name"],
                            media_type="application/octet-stream")

    @app.delete("/api/lab-files/{fid}")
    def api_lab_file_delete(fid: str):
        with db.tx() as conn:
            row = conn.execute("SELECT * FROM lab_file WHERE id=?", (fid,)).fetchone()
            if not row:
                raise _err(404, "文件记录不存在", "刷新页面后重试")
            try:
                if os.path.isfile(row["path"]):
                    os.remove(row["path"])
            except OSError:
                pass
            conn.execute("DELETE FROM lab_file WHERE id=?", (fid,))
        return {"ok": True}
