# -*- coding: utf-8 -*-
"""轨迹追踪页的 Flask 接口（Blueprint 名 traj_api）。

页面：GET /trajectory（?session=<会话名> 预选会话）。
接口：
  GET  /api/traj/sessions                 会话列表（DATA_RUNS 的直接子目录）
  GET  /api/traj/options?session=<名>      该会话两侧张数、标定内参、棋盘格默认值
  POST /api/traj/run                      {session, side, cols, rows, square_mm} → 轨迹数据
  GET  /api/traj/boards                   追踪用棋盘格清单（标定/board/tracking/*.json）
  GET  /api/traj/board-image?name=<文件>    棋盘格 PNG
原图走既有的 GET /api/process/image?session=<名>&file=raw/<left|right>/<文件名>（不重复造路由）。
所有会话路径都走 process_api._session_dir 的既有校验（只允许 DATA_ROOT 的直接子目录）。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import quote

from flask import Blueprint, Response, jsonify, request, send_file

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import process_api as pa          # noqa: E402  会话校验 / 卡片 / 原图路由都复用既有实现
import traj_core                  # noqa: E402
import traj_truth                 # noqa: E402  已知真值对照（truth.json）
from rt_paths import CALIB_DIR    # noqa: E402

bp = Blueprint("traj_api", __name__)
BOARD_DIR = (CALIB_DIR / "board" / "tracking").resolve()
PRINT_DIR = (CALIB_DIR / "board" / "print").resolve()
PAGE = (HERE / "traj_page.html").resolve()
PAGE_CSS = (HERE / "traj_page.css").resolve()
PAGE_JS = (HERE / "traj_page.js").resolve()


def _err(msg, code=400):
    return jsonify({"ok": False, "error": msg}), code


@bp.get("/trajectory")
def traj_page():
    if not PAGE.is_file():
        return Response("<h1>追踪页文件缺失：traj_page.html</h1>", mimetype="text/html; charset=utf-8"), 500
    return Response(PAGE.read_text(encoding="utf-8"), mimetype="text/html; charset=utf-8")


@bp.get("/trajectory.css")
def traj_css():
    if not PAGE_CSS.is_file():
        return Response("", mimetype="text/css")
    return Response(PAGE_CSS.read_text(encoding="utf-8"), mimetype="text/css; charset=utf-8")


@bp.get("/trajectory.js")
def traj_js():
    if not PAGE_JS.is_file():
        return Response("", mimetype="application/javascript")
    return Response(PAGE_JS.read_text(encoding="utf-8"), mimetype="application/javascript; charset=utf-8")


@bp.get("/api/traj/calibrations")
def api_calibrations():
    """可以借用的标定来源：数据目录下已标定的会话（各侧 fx / RMS）。真值验证会话的虚拟标定不算。"""
    root = Path(pa.DATA_ROOT)
    out = []
    if root.is_dir():
        for d in sorted(root.iterdir(), key=lambda p: p.name, reverse=True):
            if not (d.is_dir() and (d / "raw").is_dir()):
                continue
            sj, _e = pa._load_json(d / "session.json")
            if isinstance(sj, dict) and sj.get("truth_motion"):
                continue
            cp = d / "calib" / "calibration.json"
            if not cp.is_file():
                continue
            try:
                cal = json.loads(cp.read_text(encoding="utf-8"))
            except Exception:
                continue
            row = {"name": d.name, "board": (cal.get("board") if isinstance(cal, dict) else None),
                   "image_size": (cal.get("image_size") if isinstance(cal, dict) else None)}
            any_side = False
            for s in traj_core.SIDES:
                try:
                    m = traj_core.side_intrinsics(cal, s)
                    row[s] = {"fx": m["fx"], "fy": m["fy"], "cx": m["cx"], "cy": m["cy"], "rms_px": m["rms_px"]}
                    any_side = True
                except ValueError:
                    row[s] = None
            if any_side:
                out.append(row)
    return jsonify({"ok": True, "calibrations": out})


@bp.get("/api/traj/sessions")
def api_sessions():
    root = Path(pa.DATA_ROOT)
    if not root.is_dir():
        return jsonify({"ok": False, "error": "数据目录不存在：%s" % root, "sessions": []})
    out = []
    for d in sorted(root.iterdir(), key=lambda p: p.name, reverse=True):
        if not (d.is_dir() and (d / "raw").is_dir()):
            continue
        card = pa._session_card(d)
        tr = traj_truth.load_truth(d)
        out.append({"name": card["name"],
                    "name_display": card.get("name_display") or card["name"],
                    "left": card["left"], "right": card["right"],
                    "mode": card.get("mode") or card.get("shot_mode"),
                    "calibrated": card["calibrated"],
                    "board": card.get("board"), "board_source": card.get("board_source"),
                    "truth": bool(tr),
                    "truth_summary": ({"direction_cn": tr.get("direction_cn"),
                                     "states": tr.get("states"), "step_px": tr.get("step_px"),
                                     "step_mm": tr.get("step_mm")} if tr else None)})
    return jsonify({"ok": True, "sessions": out})


def _board_of(b, source):
    """把 board 字段规整成 {cols,rows,square_mm,source}；不全或读不出就返回 None。"""
    if not isinstance(b, dict):
        return None
    try:
        cols = int(round(float(b["cols"])))
        rows = int(round(float(b["rows"])))
        sq = float(b["square_mm"])
    except (KeyError, TypeError, ValueError):
        return None
    if cols < 2 or rows < 2 or not (sq > 0):
        return None
    return {"cols": cols, "rows": rows, "square_mm": sq, "source": source,
            "squares": [cols + 1, rows + 1]}


@bp.get("/api/traj/options")
def api_options():
    try:
        d = pa._session_dir(request.args.get("session", ""))
    except ValueError as e:
        return _err(str(e))
    cal = None
    calib = {"available": False, "error": None, "L": None, "R": None, "image_size": None}
    cp = d / "calib" / "calibration.json"
    if cp.is_file():
        try:
            cal = json.loads(cp.read_text(encoding="utf-8"))
            if not isinstance(cal, dict):
                raise ValueError("不是 JSON 对象")
            calib["available"] = True
            calib["image_size"] = cal.get("image_size")
            for s in traj_core.SIDES:
                try:
                    calib[s] = traj_core.side_intrinsics(cal, s)
                except ValueError:
                    calib[s] = None
        except Exception as e:
            cal = None
            calib["error"] = "标定结果文件读不出来：%s" % e
    else:
        calib["error"] = "这个会话还没标定过"
    sj = {}
    try:
        sj = json.loads((d / "session.json").read_text(encoding="utf-8"))
        if not isinstance(sj, dict):
            sj = {}
    except Exception:
        sj = {}
    board = _board_of(sj.get("board"), "session.json")
    if board is None and cal is not None:
        board = _board_of(cal.get("board"), "标定结果")
    sides = []
    for s in traj_core.SIDES:
        sides.append({"side": s,
                      "label": traj_core.SIDE_LABEL[s],
                      "count": pa._count_images(d, traj_core.SIDE_DIR[s]),
                      "calibrated_side": bool(calib.get(s))})
    tr = traj_truth.load_truth(d)
    return jsonify({"ok": True, "session": d.name, "sides": sides, "calib": calib, "board": board,
                    "truth": traj_truth.truth_summary(tr) if tr else None})


@bp.post("/api/traj/run")
def api_run():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _err("请求内容不是 JSON 对象，需要 {session, side, cols, rows, square_mm}")
    missing = [k for k in ("session", "side", "cols", "rows", "square_mm") if body.get(k) in (None, "")]
    if missing:
        return _err("缺少参数：%s" % "、".join(missing))
    try:
        d = pa._session_dir(body.get("session", ""))
    except ValueError as e:
        return _err(str(e))
    calib_session = (body.get("calib_session") or "").strip()
    cal = None
    if calib_session:
        try:
            dcal = pa._session_dir(calib_session)
            cal = traj_core.load_calib(dcal)
        except ValueError as e:
            return _err("标定来源用不了：%s" % e)
    try:
        res = traj_core.run_tracking(d, body.get("side"), body.get("cols"), body.get("rows"),
                                     body.get("square_mm"), calib=cal, max_frames=body.get("max_frames"),
                                     calib_from_other=bool(calib_session and calib_session != d.name))
    except ValueError as e:
        return _err(str(e))
    except Exception as e:                          # 真正的意外：别让页面只看到 Flask 的 500 页
        return _err("追踪过程中出错：%s: %s" % (type(e).__name__, e), 500)
    if isinstance(res.get("calib"), dict):
        res["calib"]["source_session"] = calib_session or d.name
        res["calib"]["borrowed"] = bool(calib_session and calib_session != d.name)
    tr = traj_truth.load_truth(d)
    if tr:
        try:
            res["truth"] = traj_truth.compare(res, tr)
        except Exception as e:
            res["truth"] = {"available": False, "error": "真值对照算不出来：%s: %s" % (type(e).__name__, e)}
    return jsonify(res)


@bp.get("/api/traj/boards")
def api_boards():
    out = []
    if BOARD_DIR.is_dir():
        for jp in sorted(BOARD_DIR.glob("*.json"), key=lambda p: p.name):
            try:
                j = json.loads(jp.read_text(encoding="utf-8"))
                if not isinstance(j, dict):
                    continue
                png = str(j.get("png") or (jp.stem + ".png"))
                if Path(png).name != png or not png.lower().endswith(".png"):
                    png = jp.stem + ".png"
                if not (BOARD_DIR / png).is_file():
                    continue
                out.append({"name": jp.stem, "cols": j.get("cols"), "rows": j.get("rows"),
                            "square_mm": j.get("square_mm"), "square_px": j.get("square_px"),
                            "squares": j.get("squares"), "screen_px": j.get("screen_px"),
                            "mm_per_px": j.get("mm_per_px"), "png": png,
                            "png_url": "/api/traj/board-image?name=" + quote(png),
                            "note": j.get("note"), "kind": "tracking"})
            except Exception:
                continue                              # 坏 JSON 不能把整张清单拖垮
    if PRINT_DIR.is_dir():
        for jp in sorted(PRINT_DIR.glob("*.json"), key=lambda p: p.name):
            try:
                j = json.loads(jp.read_text(encoding="utf-8"))
                if not isinstance(j, dict) or j.get("schema") != "dic-print-board/1":
                    continue
                pdf = str(j.get("pdf") or (jp.stem + ".pdf"))
                png = str(j.get("png_preview") or (jp.stem + ".png"))
                if Path(pdf).name != pdf or Path(png).name != png:
                    continue
                if not (PRINT_DIR / pdf).is_file():
                    continue
                out.append({"kind": "print", "name": jp.stem, "cols": j.get("cols"),
                            "rows": j.get("rows"), "square_mm": j.get("square_mm"),
                            "paper": j.get("paper"), "squares": j.get("squares"),
                            "pdf": pdf, "pdf_url": "/api/traj/board-file?name=" + quote(pdf),
                            "png_url": ("/api/traj/board-file?name=" + quote(png)) if (PRINT_DIR / png).is_file() else None,
                            "note": j.get("tracking_hint") or j.get("note")})
            except Exception:
                continue
    return jsonify({"ok": True, "boards": out})


@bp.get("/api/traj/board-image")
def api_board_image():
    name = (request.args.get("name") or "").strip()
    if not name or name != Path(name).name or ".." in name or "/" in name or "\\" in name \
            or not name.lower().endswith(".png"):
        return _err("棋盘格文件名不合法（只接受 标定/board/tracking/ 下的 .png 文件名）")
    p = (BOARD_DIR / name).resolve()
    if p.parent != BOARD_DIR or not p.is_file():
        return _err("找不到这张棋盘格：%s" % name, 404)
    return send_file(str(p), mimetype="image/png")


@bp.get("/api/traj/board-file")
def api_board_file():
    """可打印棋盘格的 PDF / 预览 PNG（只接受 标定/board/print/ 下的纯文件名）。"""
    name = (request.args.get("name") or "").strip()
    low = name.lower()
    if not name or name != Path(name).name or ".." in name or "/" in name or "\\" in name \
            or not (low.endswith(".pdf") or low.endswith(".png")):
        return _err("棋盘格文件名不合法（只接受 .pdf / .png 的纯文件名）")
    p = (PRINT_DIR / name).resolve()
    if p.parent != PRINT_DIR or not p.is_file():
        return _err("找不到这个可打印棋盘格：%s" % name, 404)
    return send_file(str(p), mimetype="application/pdf" if low.endswith(".pdf") else "image/png")
