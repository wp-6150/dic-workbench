# -*- coding: utf-8 -*-
"""轨迹追踪页的 Flask 接口（Blueprint 名 traj_api）。

页面 GET /trajectory、/trajectory-plot.js、/trajectory-steps.js；接口见各路由。
/api/traj/run 的结果附带 plan（会话 plan.json 理论轨迹）与 board_pose（逐帧板面姿态，traj_board）。
原图走 GET /api/process/image；会话路径都走 process_api._session_dir（只允许 DATA_ROOT 直接子目录）。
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
import session_purpose            # noqa: E402  会话用途标注（标定/轨迹/挠度）
import traj_core                  # noqa: E402
import traj_stereo                # noqa: E402  双目立体轨迹（左右一对 → 三维坐标）
import traj_truth                 # noqa: E402  已知真值对照（truth.json）
import traj_board                 # noqa: E402  板面姿态与夹角
import traj_cache                 # noqa: E402  上次结果缓存（再进页面不用重算）
import traj_plan                  # noqa: E402  会话级理论轨迹 plan.json
import pair_capture_v8 as cap_core  # noqa: E402  同步差判废线以采集程序的 Profile 为唯一出处
from rt_paths import CALIB_DIR    # noqa: E402

bp = Blueprint("traj_api", __name__)
BOARD_DIR = (CALIB_DIR / "board" / "tracking").resolve()
PRINT_DIR = (CALIB_DIR / "board" / "print").resolve()
PAGE = (HERE / "traj_page.html").resolve()
PAGE_CSS = (HERE / "traj_page.css").resolve()
PAGE_JS = (HERE / "traj_page.js").resolve()
PAGE_PLOT = (HERE / "traj_plot.js").resolve()
PAGE_STEPS = (HERE / "traj_steps.js").resolve()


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


@bp.get("/trajectory-plot.js")
def traj_plot_js():
    if not PAGE_PLOT.is_file():
        return Response("", mimetype="application/javascript")
    return Response(PAGE_PLOT.read_text(encoding="utf-8"), mimetype="application/javascript; charset=utf-8")


@bp.get("/trajectory-steps.js")
def traj_steps_js():
    if not PAGE_STEPS.is_file():
        return Response("", mimetype="application/javascript")
    return Response(PAGE_STEPS.read_text(encoding="utf-8"), mimetype="application/javascript; charset=utf-8")


def _calib_origin(cal):
    """这份标定结果的「左右内参从哪来、外参配对从哪来」。只认 quality.intrinsics_from：
    剔除/重算结果的内参是在那次重算里重新估的（不是单目会话那套），不能照 source 的 left/right_session 标。"""
    q = cal.get("quality") if isinstance(cal, dict) else None
    src = cal.get("source") if isinstance(cal, dict) else None
    intr = q.get("intrinsics_from") if isinstance(q, dict) else None
    if not (isinstance(intr, dict) and intr.get("L") and intr.get("R")):
        intr = None
    pairs = (q.get("pairs_from") if isinstance(q, dict) else None)
    if not pairs and isinstance(src, dict) and src.get("session"):
        pairs = Path(str(src.get("session"))).name
    return {"intrinsics_from": intr, "pairs_from": pairs or None}


def _stereo_row(cal, sid, kind, name):
    """一份标定结果的双目候选行（内参+外参必须同源）；不是完整双目或读不出返回 None。"""
    try:
        geo = traj_stereo.stereo_from_calib(cal)
    except ValueError:
        return None
    org = _calib_origin(cal)
    return {"id": sid, "kind": kind, "name": name,
            "baseline_mm": geo["baseline_mm"], "rms_px": geo["stereo_rms_px"],
            "rel_rotation_deg": geo["rel_rotation_deg"],
            "image_size": cal.get("image_size"),
            "board": cal.get("board") if isinstance(cal.get("board"), dict) else None,
            "fx_L": geo["L"]["fx"], "fx_R": geo["R"]["fx"],
            "intrinsics_from": org["intrinsics_from"], "pairs_from": org["pairs_from"],
            "created_at": cal.get("created_at")}


@bp.get("/api/traj/calibrations")
def api_calibrations():
    """可以借用的标定来源：数据目录下已标定的会话（各侧 fx / RMS）。真值验证会话的虚拟标定不算。
    另给 stereo 列表：可用的「左右内参 + 双目外参」完整标定记录（会话自带 stereo + 产物/双目-* 合成结果）。"""
    root = Path(pa.DATA_ROOT)
    out, stereos = [], []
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
            if not isinstance(cal, dict):
                continue
            row = {"name": d.name, "board": cal.get("board"), "image_size": cal.get("image_size")}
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
            sr = _stereo_row(cal, "session:" + d.name, "session", d.name)
            if sr:
                stereos.append(sr)
    proot = Path(pa.OUT_BASE)
    if proot.is_dir():
        for d in sorted(proot.iterdir(), key=lambda p: p.name, reverse=True):
            if not d.is_dir() or "双目" not in d.name:
                continue
            cp = d / "calibration.json"
            if not cp.is_file():
                continue
            try:
                cal = json.loads(cp.read_text(encoding="utf-8"))
            except Exception:
                continue
            sr = _stereo_row(cal, "product:" + d.name, "product", d.name)
            if sr:
                stereos.append(sr)
    return jsonify({"ok": True, "calibrations": out, "stereo": stereos})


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
        item = {"name": card["name"],
                    "name_display": card.get("name_display") or card["name"],
                    "left": card["left"], "right": card["right"],
                    "mode": card.get("mode") or card.get("shot_mode"),
                    "calibrated": card["calibrated"],
                    "board": card.get("board"), "board_source": card.get("board_source"),
                    "truth": bool(tr),
                    "truth_summary": ({"direction_cn": tr.get("direction_cn"),
                                     "states": tr.get("states"), "step_px": tr.get("step_px"),
                                     "step_mm": tr.get("step_mm")} if tr else None)}
        out.append(session_purpose.annotate(item))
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
    # 默认棋盘格参数以最近一次标定用的那组为准（那是照片里实际那块板）；没有标定才退到采集时手填的
    board = _board_of(cal.get("board"), "标定结果") if cal is not None else None
    if board is None:
        board = _board_of(sj.get("board"), "session.json")
    board_session = _board_of(sj.get("board"), "session.json")
    sides = []
    for s in traj_core.SIDES:
        sides.append({"side": s,
                      "label": traj_core.SIDE_LABEL[s],
                      "count": pa._count_images(d, traj_core.SIDE_DIR[s]),
                      "calibrated_side": bool(calib.get(s))})
    tr = traj_truth.load_truth(d)
    return jsonify({"ok": True, "session": d.name, "sides": sides, "calib": calib, "board": board,
                    "board_session": board_session, "image_size": calib.get("image_size"),
                    "plan": traj_plan.for_options(d),
                    "truth": traj_truth.truth_summary(tr) if tr else None})


def _resolve_stereo_calib(sid, d):
    """按 id 取一份「内参+外参同源」的完整双目标定。留空/own = 本会话；session:<会话名>；product:<产物目录名>。"""
    sid = (sid or "").strip()
    if not sid or sid == "own":
        return traj_core.load_calib(d), {"source_id": "own", "kind": "session", "name": d.name}
    if sid.startswith("session:"):
        name = sid[len("session:"):]
        dcal = pa._session_dir(name)
        return traj_core.load_calib(dcal), {"source_id": sid, "kind": "session", "name": dcal.name}
    if sid.startswith("product:"):
        nm = sid[len("product:"):]
        if not nm or nm != Path(nm).name or ".." in nm or "/" in nm or "\\" in nm:
            raise ValueError("双目标定来源不合法：%s" % sid)
        root = Path(pa.OUT_BASE).resolve()
        p = (root / nm / "calibration.json").resolve()
        if p.parent.parent != root or not p.is_file():
            raise ValueError("找不到这个双目结果：%s（产物目录里没有它的 calibration.json）" % nm)
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            raise ValueError("双目结果文件读不出来（%s）：%s" % (nm, e))
        if not isinstance(j, dict):
            raise ValueError("双目结果文件格式不对（%s 不是 JSON 对象）" % nm)
        return j, {"source_id": sid, "kind": "product", "name": nm}
    raise ValueError("双目标定来源不认识：%s（应形如 session:<会话名> 或 product:<产物目录名>）" % sid)


@bp.post("/api/traj/run")
def api_run():
    """单目（side=L/R，可选 calib_session 借内参）或双目（mode=stereo，stereo_id 指定内参+外参同源的标定）。
    返回轨迹数据；双目多 center_mm/center_disp_mm 等整板中心字段与每对立体重投影 RMS。"""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _err("请求内容不是 JSON 对象，需要 {session, mode, cols, rows, square_mm, ...}")
    mode = str(body.get("mode") or "").strip().lower()
    if mode in ("双目", "立体", "both"):
        mode = "stereo"
    if mode in ("单目", "single"):
        mode = "mono"
    if mode not in ("stereo", "mono"):
        if mode:
            return _err("追踪方式只能是 stereo（双目）或 mono（单目），收到：%r" % body.get("mode"))
        mode = "stereo" if (body.get("side") in (None, "") and body.get("stereo_id")) else "mono"
    need = ["session", "cols", "rows", "square_mm"] + (["side"] if mode == "mono" else [])
    missing = [k for k in need if body.get(k) in (None, "")]
    if missing:
        return _err("缺少参数：%s" % "、".join(missing))
    try:
        d = pa._session_dir(body.get("session", ""))
    except ValueError as e:
        return _err(str(e))
    hit = traj_cache.hit(d, body)          # 参数与会话没变：直接回上次落盘的结果，不再等一遍
    if hit is not None:
        return jsonify(hit)
    if mode == "stereo":
        try:
            cal, meta = _resolve_stereo_calib(body.get("stereo_id"), d)
            res = traj_stereo.run_stereo_tracking(d, body.get("cols"), body.get("rows"), body.get("square_mm"),
                                                  calib=cal, max_frames=body.get("max_frames"), over=body)
        except ValueError as e:
            return _err(str(e))
        except Exception as e:
            return _err("双目追踪过程中出错：%s: %s" % (type(e).__name__, e), 500)
        org = _calib_origin(cal)
        res["calib"].update({"source_id": meta["source_id"], "source_kind": meta["kind"],
                             "source_name": meta["name"], "borrowed": meta["name"] != d.name,
                             "intrinsics_from": org["intrinsics_from"], "pairs_from": org["pairs_from"]})
    else:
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
        except Exception as e:                      # 真正的意外：别让页面只看到 Flask 的 500 页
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
    traj_plan.attach(res, d)
    traj_board.attach(res)
    res["sync_budget_ms"] = float(cap_core.PROFILE.sync_budget_ms)
    traj_cache.remember(d, body, res)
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
