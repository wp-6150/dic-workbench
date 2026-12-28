# -*- coding: utf-8 -*-
"""轨迹追踪页 · 删除一份已有的「双目标定（带基线的标定）」接口（Blueprint traj_calib_del）。

路由：
  GET  /api/traj/calib/delete/preview?id=<session:名|product:名>   先看看要删的是哪份、基线多少、正被谁用着
  POST /api/traj/calib/delete  {id}                                删除

口径：
  · id 与 /api/traj/calibrations 里 stereo 条目的 id 同形：session:<会话名> 或 product:<产物目录名>。
  · 只删「有双目基线」的标定（calibration.json 里有 stereo.baseline_mm）；只有单目内参的不归这个功能管。
  · 会话：删的是 数据/runs/<会话>/calib/calibration.json（照片一张不动）→ 这个会话回到「未标定」。
  · 产物：删的是 产物/双目-*/ 整个文件夹（一次合成双目的结果）。
  · 删除不是硬删：先挪进 数据/标定回收站/<时间>-<名>/，并写一份 删除记录.json（时间、原位置、基线/RMS、当时被谁引用）。
  · 同时清掉 数据/traj/_last/ 里 source_id 就是这份标定的上次结果缓存，免得页面再恢复出旧结果。
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

from flask import Blueprint, Response, jsonify, request

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import process_api as pa   # noqa: E402  DATA_ROOT / OUT_BASE / _session_dir
import traj_cache          # noqa: E402  CACHE_DIR（上次结果缓存）

bp = Blueprint("traj_calib_del", __name__)
DEL_JS = (HERE / "traj_calib_del.js").resolve()


@bp.get("/trajectory-calib-del.js")
def trajectory_calib_del_js():
    if not DEL_JS.is_file():
        return Response("", mimetype="application/javascript")
    return Response(DEL_JS.read_text(encoding="utf-8"), mimetype="application/javascript; charset=utf-8")


def _bad(msg, code=400):
    return jsonify({"ok": False, "error": msg}), code


def _gauge_binding_path():
    """千分表真值绑定文件：<项目根>/data/traj_gauge_binding.json（由 DATA_ROOT 反推，测试改临时根也跟得上）。"""
    return Path(pa.DATA_ROOT).parent.parent / "data" / "traj_gauge_binding.json"


def _recycle_root():
    return Path(pa.DATA_ROOT).parent / "标定回收站"


def _parse_id(sid):
    s = str(sid or "").strip()
    if ":" not in s:
        raise ValueError("标定来源 id 应形如 session:<会话名> 或 product:<产物目录名>，收到：%r" % s)
    kind, name = s.split(":", 1)
    if kind not in ("session", "product"):
        raise ValueError("不认识的标定来源：%s" % s)
    name = name.strip()
    if not name or name != Path(name).name or "/" in name or "\\" in name or ".." in name:
        raise ValueError("标定来源名字不合法：%s" % s)
    return kind, name


def _resolve(kind, name):
    """→ {id, kind, name, calib_file, target, dir}；找不到抛 LookupError。"""
    if kind == "product":
        root = Path(pa.OUT_BASE).resolve()
        d = (root / name).resolve()
        if d.parent != root or not d.is_dir():
            raise LookupError("产物里找不到这份合成双目结果：%s" % name)
        return {"id": "product:" + name, "kind": kind, "name": name,
                "calib_file": d / "calibration.json", "target": d, "dir": d}
    try:
        d = pa._session_dir(name)
    except ValueError as exc:
        raise LookupError(str(exc))
    cal = d / "calib" / "calibration.json"
    if not d.is_dir():
        raise LookupError("找不到这个会话：%s" % name)
    if not cal.is_file():
        raise LookupError("这个会话目前没有标定结果（calib/calibration.json 不在）：%s" % name)
    return {"id": "session:" + name, "kind": kind, "name": name,
            "calib_file": cal, "target": cal, "dir": d}


def _calib_of(hit):
    try:
        j = json.loads(Path(hit["calib_file"]).read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError("标定结果文件读不出来：%s" % exc)
    if not isinstance(j, dict):
        raise ValueError("标定结果文件格式不对（不是 JSON 对象）")
    st = j.get("stereo")
    base = (st or {}).get("baseline_mm") if isinstance(st, dict) else None
    if not base or float(base) <= 0:
        raise ValueError("这份标定里没有双目基线（只有单目内参），不属于「双目标定」，这里不删。")
    q = j.get("quality") or {}
    src = j.get("source") or {}
    return j, {
        "id": hit["id"], "kind": hit["kind"], "name": hit["name"],
        "baseline_mm": round(float(base), 4),
        "rms_px": (round(float(st["rms_px"]), 4) if st.get("rms_px") is not None else None),
        "created_at": j.get("created_at") or "",
        "intrinsics_from": q.get("intrinsics_from") or {},
        "pairs_from": q.get("pairs_from") or "",
        "left_session": src.get("left_session") or "",
        "right_session": src.get("right_session") or "",
        "where": hit["id"],
    }


def _refs(hit):
    """删除这份标定会牵连谁：千分表真值绑定 / 别的合成结果借它的内参 / 轨迹上次结果缓存。"""
    refs, caches, nm = [], [], hit["name"]
    gb = _gauge_binding_path()
    try:
        b = json.loads(gb.read_text(encoding="utf-8")) if gb.is_file() else None
    except Exception:
        b = None
    if isinstance(b, dict):
        if hit["kind"] == "product":
            hits = [k for k, v in (b.get("calib_bindings") or {}).items()
                    if isinstance(v, dict) and v.get("product") == nm]
            if (b.get("calib") or {}).get("product") == nm and not hits:
                hits = ["(calib)"]
            if hits:
                refs.append({"what": "千分表真值对照绑定",
                             "detail": "data/traj_gauge_binding.json 里有 %d 处指向这份产物（如 %s），删了那批会话的真值对照会跑不了" % (len(hits), hits[0])})
        else:
            roles = []
            for blk in [b.get("calib_recipe"), b.get("calib")] + list((b.get("calib_bindings") or {}).values()):
                if not isinstance(blk, dict):
                    continue
                for k in ("left_session", "right_session", "pair_session"):
                    if blk.get(k) == nm and k not in roles:
                        roles.append(k)
            if b.get("calib_session") == nm and "calib_session" not in roles:
                roles.append("calib_session")
            if roles:
                refs.append({"what": "千分表真值对照绑定",
                             "detail": "data/traj_gauge_binding.json 里把 %s 当作 %s 用，删了那批会话的真值对照会跑不了" % (nm, "、".join(roles))})
            users = []
            proot = Path(pa.OUT_BASE)
            if proot.is_dir():
                for d in sorted(proot.glob("双目-*")):
                    try:
                        j = json.loads((d / "calibration.json").read_text(encoding="utf-8"))
                    except Exception:
                        continue
                    intr = ((j.get("quality") or {}).get("intrinsics_from") or {})
                    if nm in (intr.get("L"), intr.get("R")):
                        users.append(d.name)
            if users:
                refs.append({"what": "其他合成双目结果的内参来源",
                             "detail": "%d 份合成结果借用了这次单目标定的内参（如 %s），它们下次三角化时就没有内参可用了" % (len(users), users[0])})
    cdir = Path(traj_cache.CACHE_DIR)
    if cdir.is_dir():
        for f in sorted(cdir.glob("*.json")):
            try:
                j = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            c = ((j.get("result") or {}).get("calib") or {})
            if c.get("source_id") == hit["id"]:
                caches.append(f.name)
    if caches:
        refs.append({"what": "轨迹上次结果缓存",
                     "detail": "有 %d 个会话上次追踪用的就是这份标定（%s）；删除时会把它们一并清掉，下次进页面重算" % (len(caches), "、".join(caches[:3]))})
    return refs, caches


def _preview(sid):
    kind, name = _parse_id(sid)
    hit = _resolve(kind, name)
    _j, info = _calib_of(hit)
    refs, caches = _refs(hit)
    return {"ok": True, "info": info, "refs": refs, "caches": caches,
            "recycle": str(_recycle_root().relative_to(Path(pa.DATA_ROOT).parent.parent)) if str(_recycle_root()).startswith(str(Path(pa.DATA_ROOT).parent.parent)) else str(_recycle_root())}


@bp.get("/api/traj/calib/delete/preview")
def api_delete_preview():
    try:
        return jsonify(_preview(request.args.get("id", "")))
    except LookupError as exc:
        return _bad(str(exc), 404)
    except ValueError as exc:
        return _bad(str(exc), 400)
    except Exception as exc:                   # noqa: BLE001  坏了给一句人话，不给 500 白页
        return _bad("查看要删除的标定时出错：%s" % exc, 500)


@bp.post("/api/traj/calib/delete")
def api_delete():
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return _bad("请求内容不是 JSON 对象，需要 {id}")
    try:
        kind, name = _parse_id(body.get("id"))
        hit = _resolve(kind, name)
        _j, info = _calib_of(hit)
        refs, caches = _refs(hit)
        target = Path(hit["target"])
        stamp = time.strftime("%Y%m%d-%H%M%S")
        dest = _recycle_root() / ("%s-%s" % (stamp, name))
        n = 1
        while dest.exists():
            n += 1
            dest = _recycle_root() / ("%s-%s-%d" % (stamp, name, n))
        dest.parent.mkdir(parents=True, exist_ok=True)
        if kind == "session":
            dest.mkdir(parents=True)                      # 会话：回收站里是一个文件夹，里面放 calibration.json + 删除记录.json
            shutil.move(str(target), str(dest / "calibration.json"))
            cdir = hit["dir"] / "calib"
            try:
                if cdir.is_dir() and not any(cdir.iterdir()):
                    cdir.rmdir()
            except OSError:
                pass
        else:
            shutil.move(str(target), str(dest))           # 产物：整个结果文件夹挪进来
        meta = {"deleted_at": time.strftime("%Y-%m-%d %H:%M:%S"), "id": hit["id"], "kind": kind,
                "name": name, "original_path": str(target), "info": info, "refs": refs,
                "caches_removed": caches}
        try:
            (dest / "删除记录.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
        removed = 0
        cdir = Path(traj_cache.CACHE_DIR)
        for nm in caches:
            try:
                (cdir / nm).unlink()
                removed += 1
            except OSError:
                pass
        return jsonify({"ok": True, "deleted": info, "recycled_to": str(dest),
                        "caches_removed": removed, "refs": refs})
    except LookupError as exc:
        return _bad(str(exc), 404)
    except ValueError as exc:
        return _bad(str(exc), 400)
    except Exception as exc:                   # noqa: BLE001
        return _bad("删除标定时出错：%s" % exc, 500)
