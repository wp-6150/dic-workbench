# -*- coding: utf-8 -*-
"""API · 资料库：按 A/B/C 三个人的分工浏览、建文件夹、上传、下载、删除。

根目录默认 APP_ROOT/资料库，可在「同步位置」里指到 OneDrive 等同步盘（settings_store）。
一级子目录 = 分类（A-… / B-… / C-…）；分类内部是任意多层普通文件夹。
接口只接受根目录以内的相对路径（防穿越）。
"""
from __future__ import annotations

import errno
import os
import time
from urllib.parse import quote

from fastapi import Body, File, Form, UploadFile
from fastapi.responses import FileResponse, JSONResponse

import settings_store

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
PDF_EXT = {".pdf"}
MAX_DEPTH = 12        # 分类下最多扫 12 层
MAX_DIRS = 800        # 每次最多回报 800 个文件夹
MAX_ITEMS = 3000      # 每次最多回报 3000 个文件
_BAD_CHARS = set('<>:"|?*')


def root() -> str:
    return settings_store.library_root()


def _segment_ok(p: str) -> bool:
    """单段名字是否可用于 Windows 文件/文件夹：非空、非隐藏、无非法字符、末尾不是点或空格。"""
    if not p or p in (".", "..") or p.startswith("."):
        return False
    if any(ch in _BAD_CHARS or ord(ch) < 32 for ch in p):
        return False
    if p != p.rstrip(" ."):
        return False
    return True


def _safe_rel(rel):
    """规范成 posix 相对路径；空串返回 ''；不合法（.. / 隐藏段 / Windows 非法字符）返回 None。"""
    norm = str(rel or "").replace("\\", "/").strip().strip("/")
    if not norm:
        return ""
    parts = [p for p in norm.split("/") if p not in ("", ".")]
    if not parts or not all(_segment_ok(p) for p in parts):
        return None
    return "/".join(parts)


def _resolve(rel: str):
    """把相对路径解析到根目录内；路径穿越或不合法返回 None。"""
    base = os.path.realpath(root())
    norm = _safe_rel(rel)
    if norm is None:
        return None
    full = os.path.realpath(os.path.join(base, norm)) if norm else base
    if not (full == base or full.startswith(base + os.sep)):
        return None
    return full


def _item(full: str, category: str = ""):
    base = os.path.abspath(root())
    rel = os.path.relpath(full, base).replace(os.sep, "/")
    parts = rel.split("/")
    st = os.stat(full)
    ext = os.path.splitext(full)[1].lower()
    return {
        "name": os.path.basename(full),
        "rel": rel,
        "category": category or parts[0],
        "dir": "/".join(parts[1:-1]) if len(parts) > 2 else "",
        "size": st.st_size,
        "mtime": st.st_mtime,
        "date": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
        "ext": ext,
        "kind": "pdf" if ext in PDF_EXT else ("image" if ext in IMAGE_EXT else "file"),
        "url": "/api/library/file?path=" + quote(rel),
    }


def _scan():
    base = os.path.abspath(root())
    cats, total = [], 0
    if not os.path.isdir(base):
        return {"ok": True, "root": base, "categories": [], "total": 0}
    for entry in sorted(os.scandir(base), key=lambda e: e.name):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        items, dirs = [], []
        for here, dnames, files in os.walk(entry.path):
            rel_here = os.path.relpath(here, base).replace(os.sep, "/")
            depth = rel_here.count("/")
            dnames[:] = sorted(d for d in dnames if not d.startswith(".") and depth < MAX_DEPTH)
            if len(dirs) < MAX_DIRS:
                dirs.append(rel_here)
            if len(items) >= MAX_ITEMS:
                break
            for fn in sorted(files):
                if fn.startswith("."):
                    continue
                if len(items) >= MAX_ITEMS:
                    break
                try:
                    items.append(_item(os.path.join(here, fn), entry.name))
                except OSError:
                    continue
        cats.append({"name": entry.name, "count": len(items), "dirs": dirs, "items": items})
        total += len(items)
    return {"ok": True, "root": base, "categories": cats, "total": total}


def api_library():
    return JSONResponse(_scan())


def api_library_file(path: str, inline: int = 0):
    full = _resolve(path)
    if not full or not os.path.isfile(full):
        return JSONResponse({"ok": False, "error": "文件不存在或路径不合法"}, status_code=400)
    ext = os.path.splitext(full)[1].lower()
    media = "application/pdf" if ext in PDF_EXT else (
        "image/" + ext.lstrip(".") if ext in IMAGE_EXT else "application/octet-stream")
    try:
        return FileResponse(full, filename=os.path.basename(full), media_type=media,
                            content_disposition_type="inline" if inline else "attachment")
    except TypeError:
        return FileResponse(full, filename=os.path.basename(full), media_type=media)


async def api_library_upload(file: UploadFile = File(...), category: str = Form(""),
                             dir: str = Form("")):
    cat = _safe_rel(category)
    if not cat or "/" in cat:
        return JSONResponse({"ok": False, "error": "分类不合法"}, status_code=400)
    cat_dir = _resolve(cat)
    if cat_dir is None or not os.path.isdir(cat_dir):
        return JSONResponse({"ok": False, "error": "分类不存在：%s" % cat}, status_code=400)
    target = cat
    if dir:
        sub = _safe_rel(dir)
        if sub is None:
            return JSONResponse({"ok": False, "error": "文件夹路径不合法"}, status_code=400)
        target = cat + ("/" + sub if sub else "")
    dest_dir = _resolve(target)
    if dest_dir is None:
        return JSONResponse({"ok": False, "error": "文件夹路径不合法"}, status_code=400)
    name = os.path.basename((file.filename or "").replace("\\", "/"))
    if not _segment_ok(name):
        return JSONResponse({"ok": False, "error": "文件名不合法（含非法字符或以点/空格结尾）"}, status_code=400)
    try:
        os.makedirs(dest_dir, exist_ok=True)
    except OSError as e:
        return JSONResponse({"ok": False, "error": "建不了文件夹：%s" % e}, status_code=500)
    dest = os.path.join(dest_dir, name)
    stem, ext = os.path.splitext(name)
    i = 1
    while os.path.exists(dest):
        dest = os.path.join(dest_dir, "%s-%d%s" % (stem, i, ext))
        i += 1
    try:
        with open(dest, "wb") as f:
            while True:
                chunk = file.file.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
    except Exception as e:
        try:
            if os.path.exists(dest):
                os.remove(dest)
        except OSError:
            pass
        return JSONResponse({"ok": False, "error": "保存失败：%s" % e}, status_code=500)
    finally:
        try:
            file.file.close()
        except Exception:
            pass
    return JSONResponse({"ok": True, "item": _item(dest, cat)})


def api_library_mkdir(payload: dict = Body(...)):
    rel = _safe_rel((payload or {}).get("path") if isinstance(payload, dict) else "")
    if not rel:
        return JSONResponse({"ok": False, "error": "文件夹路径不合法"}, status_code=400)
    full = _resolve(rel)
    if full is None:
        return JSONResponse({"ok": False, "error": "文件夹路径不合法"}, status_code=400)
    if os.path.exists(full):
        return JSONResponse({"ok": False, "error": "同名文件夹已存在"}, status_code=400)
    try:
        os.makedirs(full, exist_ok=False)
    except Exception as e:
        return JSONResponse({"ok": False, "error": "新建文件夹失败：%s" % e}, status_code=500)
    return JSONResponse({"ok": True, "path": rel})


def api_library_delete(path: str):
    full = _resolve(path)
    if not full or not os.path.isfile(full):
        return JSONResponse({"ok": False, "error": "文件不存在或路径不合法"}, status_code=400)
    try:
        os.remove(full)
    except Exception as e:
        return JSONResponse({"ok": False, "error": "删除失败：%s" % e}, status_code=500)
    return JSONResponse({"ok": True})


def api_library_rmdir(path: str):
    rel = _safe_rel(path)
    if not rel or "/" not in rel:
        return JSONResponse({"ok": False, "error": "只能删除分类内的文件夹"}, status_code=400)
    full = _resolve(rel)
    if not full or not os.path.isdir(full):
        return JSONResponse({"ok": False, "error": "文件夹不存在"}, status_code=400)
    try:
        os.rmdir(full)
    except OSError as e:
        if e.errno in (errno.ENOTEMPTY, errno.EEXIST):
            return JSONResponse({"ok": False, "error": "只能删除空文件夹（里面还有文件）"}, status_code=400)
        return JSONResponse({"ok": False, "error": "删除失败：%s" % e}, status_code=500)
    return JSONResponse({"ok": True})


def register(app) -> None:
    app.get("/api/library")(api_library)
    app.get("/api/library/file")(api_library_file)
    app.post("/api/library/upload")(api_library_upload)
    app.post("/api/library/mkdir")(api_library_mkdir)
    app.delete("/api/library/file")(api_library_delete)
    app.delete("/api/library/dir")(api_library_rmdir)
