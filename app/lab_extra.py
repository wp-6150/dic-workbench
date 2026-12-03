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

import paths as _paths

# 兼容搬运：这些名字住在 lab_files.py，老的 import 之后照旧可用。
from lab_files import (  # noqa: F401 对外名字必须留在本模块
    ALLOW_EXT, DATA, FILE_ROOT, MAX_BYTES, PHOTO_EXT, ROOT, UPLOADS, _board_spec,
    _capture_root, _count_photos, _err, _need_lab, _now, _side_dir, _write_board,
)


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
            # 张数每次现数（不写死）：递归数到 raw\left / raw\right 这一层
            d["shots_l"] = _count_photos(d.get("dir_l") or "", "L")
            d["shots_r"] = _count_photos(d.get("dir_r") or "", "R")
            out.append(d)
        return out

    @app.post("/api/labs/{lid}/captures")
    def api_capture_new(lid: str, payload: Optional[dict] = None):
        conn = db.connect()
        _need_lab(conn, lid)
        board = _board_spec(payload)          # 缺一格就在这里被拦住，一个文件夹都不建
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
                "INSERT INTO lab_capture(id,lab_id,session,dir_l,dir_r,note,"
                "board_cols,board_rows,square_mm,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (cid, lid, session, dir_l, dir_r, note,
                 board["board_cols"], board["board_rows"], board["square_mm"], _now()))
        # 规格同时落一份到两个文件夹里：采集台与标定程序读 board.json，不必回查数据库
        _write_board([dir_l, dir_r], board["board_cols"], board["board_rows"],
                     board["square_mm"], lid, session)
        return {"ok": True, "id": cid, "session": session, "dir_l": dir_l, "dir_r": dir_r,
                "board_cols": board["board_cols"], "board_rows": board["board_rows"],
                "square_mm": board["square_mm"]}

    @app.delete("/api/labs/captures/{cid}")
    def api_capture_delete(cid: str):
        """删掉一组照片的**记录**。磁盘上的文件夹与照片一张不动（用户可能还要用）。"""
        with db.tx() as c:
            row = c.execute("SELECT * FROM lab_capture WHERE id=?", (cid,)).fetchone()
            if not row:
                raise _err(404, "这一组照片不存在", "刷新页面后重试")
            c.execute("DELETE FROM lab_capture WHERE id=?", (cid,))
        return {"ok": True, "id": cid, "kept": [row["dir_l"], row["dir_r"]]}

    @app.post("/api/labs/captures/{cid}/open")
    def api_capture_open(cid: str, side: str = "L"):
        """在资源管理器里打开这一组的左（side=L）或右（side=R）相机文件夹。"""
        conn = db.connect()
        row = conn.execute("SELECT * FROM lab_capture WHERE id=?", (cid,)).fetchone()
        if not row:
            raise _err(404, "这组照片不存在", "刷新页面后重试")
        want = (row["dir_r"] or "") if str(side).upper() == "R" else (row["dir_l"] or "")
        d = want if os.path.isdir(want) else row["dir_l"] if os.path.isdir(row["dir_l"]) else row["dir_r"]
        if not d or not os.path.isdir(d):
            raise _err(404, "文件夹不在了", "可能被你自己挪走或删了：%s" % d)
        # 2026-12-01：原来只用 os.startfile，服务端在别的桌面会话/被拦截时会静默不弹窗，
        # 页面上照样显示"已打开"。改成显式拉起 explorer.exe，再退回 startfile；
        # 两条都不行就把原因返回给页面，不再假装成功。
        err = ""
        try:
            import subprocess
            subprocess.Popen(["explorer", os.path.normpath(d)])
        except Exception as e1:
            err = "explorer 启动失败：%s" % e1
            try:
                os.startfile(d)  # noqa: S606
                err = ""
            except Exception as e2:
                err = "%s；startfile 也失败：%s" % (err, e2)
        if err:
            raise _err(500, "打不开资源管理器", "%s。路径：%s" % (err, d))
        return {"ok": True, "opened": d}


    # ---------------- 三段式标定：获取相机 → 单目标定 → 双目标定 ----------------
    # 用户决策 11：三段各一个接口，页面按向导走，每步记一次结果。
    # 顺序是硬的：没确认相机不能做单目标定，两台没都单目标定完不能做双目标定。
    STAGES = ("cameras", "mono", "stereo")

    def _stage_state(conn, lid):
        rows = conn.execute("SELECT stage, side, payload FROM calib_stage WHERE lab_id=?",
                            (lid,)).fetchall()
        done = {"cameras": False, "mono_L": False, "mono_R": False, "stereo": False}
        for r in rows:
            if r["stage"] == "cameras":
                done["cameras"] = True
            elif r["stage"] == "mono":
                done["mono_" + (r["side"] or "L")] = True
            elif r["stage"] == "stereo":
                done["stereo"] = True
        return done

    def _upsert(conn, lid, stage, side, payload):
        rows = conn.execute(
            "SELECT id FROM calib_stage WHERE lab_id=? AND stage=? AND side=?",
            (lid, stage, side)).fetchone()
        if rows:
            conn.execute("UPDATE calib_stage SET payload=?, updated_at=? WHERE id=?",
                         (json.dumps(payload, ensure_ascii=False), _now(), rows["id"]))
        else:
            conn.execute(
                "INSERT INTO calib_stage(id,lab_id,stage,side,payload,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?)",
                ("cs-" + uuid.uuid4().hex[:10], lid, stage, side,
                 json.dumps(payload, ensure_ascii=False), _now(), _now()))

    @app.get("/api/calib/{lid}")
    def api_calib_state(lid: str):
        conn = db.connect()
        _need_lab(conn, lid)
        rows = conn.execute(
            "SELECT stage, side, payload, updated_at FROM calib_stage WHERE lab_id=? "
            "ORDER BY created_at", (lid,)).fetchall()
        return {"done": _stage_state(conn, lid),
                "items": [{"stage": r["stage"], "side": r["side"],
                           "payload": json.loads(r["payload"] or "{}"),
                           "updated_at": r["updated_at"]} for r in rows]}

    @app.post("/api/calib/{lid}/cameras")
    def api_calib_cameras(lid: str, payload: Optional[dict] = None):
        conn = db.connect()
        _need_lab(conn, lid)
        cams = (payload or {}).get("cameras") or []
        if not isinstance(cams, list) or len(cams) < 2:
            raise _err(400, "至少要有两台相机", "左右各一台才谈得上双目标定；只有一台请用单目标定")
        with db.tx() as c:
            _upsert(c, lid, "cameras", "", {"cameras": cams})
        return {"ok": True, "stage": "cameras", "count": len(cams)}

    @app.post("/api/calib/{lid}/mono")
    def api_calib_mono(lid: str, payload: Optional[dict] = None):
        conn = db.connect()
        _need_lab(conn, lid)
        side = ((payload or {}).get("side") or "").upper()
        if side not in ("L", "R"):
            raise _err(400, "要说明是哪一台相机", "side 只能填 L 或 R")
        if not _stage_state(conn, lid)["cameras"]:
            raise _err(409, "先做第 1 段：获取相机",
                       "顺序是硬的 —— 没确认哪两台相机，后面标出来的内参不知道该绑谁")
        body = {k: (payload or {}).get(k) for k in ("fx", "fy", "cx", "cy", "dist", "rms", "images", "note")}
        with db.tx() as c:
            _upsert(c, lid, "mono", side, body)
        return {"ok": True, "stage": "mono", "side": side}

    @app.post("/api/calib/{lid}/stereo")
    def api_calib_stereo(lid: str, payload: Optional[dict] = None):
        conn = db.connect()
        _need_lab(conn, lid)
        st = _stage_state(conn, lid)
        if not st["cameras"]:
            raise _err(409, "先做第 1 段：获取相机",
                       "清掉「获取相机」以后，单目和双目都失去依据了 —— 先确认哪两台相机再往下做")
        if not (st["mono_L"] and st["mono_R"]):
            raise _err(409, "两台相机还没各做完单目标定",
                       "双目标定解的是两台相机之间的 R、t，它假设各自内参已经准了；先把 L、R 都标完")
        body = {k: (payload or {}).get(k) for k in ("R", "t", "baseline_mm", "rms", "images", "note")}
        with db.tx() as c:
            _upsert(c, lid, "stereo", "", body)
        return {"ok": True, "stage": "stereo"}

    # 撤销一段：DELETE /api/calib/<lid>/stage/<stage>（mono 要 side=L/R）。
    # 只删被点的那一段，不连带清别的段 —— 清掉 cameras 之后 mono/stereo 的记录仍在，
    # 页面把它们显示成黄色「已失效」（参数被改过），要不要重做由人决定。
    @app.delete("/api/calib/{lid}/stage/{stage}")
    def api_calib_clear(lid: str, stage: str, side: str = ""):
        conn = db.connect()
        _need_lab(conn, lid)
        st = (stage or "").strip().lower()
        if st not in STAGES:
            raise _err(404, "没这一段标定",
                       "只有 cameras / mono / stereo 三段 —— 页面上「清除本步」按钮会自己带上")
        sd = ""
        if st == "mono":
            sd = (side or "L").strip().upper()
            if sd not in ("L", "R"):
                raise _err(400, "要说明清左相机还是右相机", "side 只能是 L 或 R")
        with db.tx() as c:
            c.execute("DELETE FROM calib_stage WHERE lab_id=? AND stage=? AND side=?",
                      (lid, st, sd))
        return {"ok": True, "stage": st, "side": sd,
                "done": _stage_state(db.connect(), lid)}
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
