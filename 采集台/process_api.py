# -*- coding: utf-8 -*-
"""数据处理页（挂在采集台同一个 Flask 应用上，端口不变）。

为什么单独一个文件：采集页那边一行都不用动，出问题把注册的两行删掉就回到原样。

它只做四件事：
  1. 列出 数据目录 下的所有采集会话（有几张、标定过没有）
  2. 把某次标定的结果（含每张照片的姿态、误差、88 个角点）交给页面
  3. 按需把某张原图吐给页面（角点叠加由页面自己画，不生成新文件）
  4. 页面点「开始标定」时，调用同目录的标定程序并把日志回传

所有路径都限制在会话目录里，不接受 .. 之类的越界。
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import cv2                      # 重算里的 cv2.stereoCalibrate 靠它；以前漏了这一行，双目分支必抛 NameError
import numpy as np
from flask import Blueprint, Response, jsonify, request, send_file

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rt_paths import DATA_RUNS, CALIB_DIR, PRODUCTS  # noqa: E402  （打包后指向 exe 旁边，不指向临时目录）
import session_purpose as _purpose  # noqa: E402  会话用途（标定/轨迹追踪/挠度测定）标注的唯一出处
import stereo_assign                # noqa: E402  四个双目会话按时间分配 / 拍照时选的内外参来源

# 数据目录：与采集页启动日志里打印的那个一致
DATA_ROOT = DATA_RUNS.resolve()
CALIB_CLI = (CALIB_DIR / "calib_cli.py").resolve()
PY = sys.executable

bp = Blueprint("process_api", __name__)


def _session_dir(name: str) -> Path:
    """只允许访问 DATA_ROOT 下的直接子目录。"""
    name = (name or "").strip()
    if not name or "/" in name or "\\" in name or ".." in name:
        raise ValueError("会话名不合法")
    d = (DATA_ROOT / name).resolve()
    if d.parent != DATA_ROOT or not d.is_dir():
        raise ValueError("会话不存在：%s" % name)
    return d


def _count_images(d: Path, side: str) -> int:
    folder = d / "raw" / side
    if not folder.is_dir():
        return 0
    return len([f for f in os.listdir(folder) if f.lower().endswith((".png", ".jpg", ".jpeg"))])


# ------------------------------------------------- 档位（A / B / C / X）
# 阈值与判档口径只有 标定/grade.py 一个出处（契约：value<=0.10 A / <=0.35 B / <=0.50 C / 否则 X）。
# 这里只把那个模块加载进来用，不重抄一遍阈值——否则改一处、漏一处，页面和落盘就会说两套话。
_GRADE_MOD = None
_GRADE_LEVELS = ("A", "B", "C", "X")


def _grade_module():
    """把 标定/grade.py 当模块加载进来（只加载一次）；文件缺失返回 None，不能让卡片整页挂掉。"""
    global _GRADE_MOD
    if _GRADE_MOD is not None:
        return _GRADE_MOD
    p = (CALIB_DIR / "grade.py").resolve()
    if not p.is_file():
        return None
    spec = importlib.util.spec_from_file_location("grade_embedded", str(p))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["grade_embedded"] = mod
    spec.loader.exec_module(mod)
    _GRADE_MOD = mod
    return mod


def _grade_of(cal: dict):
    """calibration.json 的内容 -> 卡片上的 grade {level,metric,value}；判不出来是 None。

    落盘的 grade 优先（新结果文件都带它）；老结果文件没落过，就用同一套口径现算一遍，
    这样「还没重新标定的会话」也能显示档位，而不是一片空白。
    """
    if not isinstance(cal, dict):
        return None
    g = cal.get("grade")
    if isinstance(g, dict):
        lv = str(g.get("level") or "").upper()
        if lv in _GRADE_LEVELS:
            v = g.get("value")
            return {"level": lv, "metric": g.get("metric"),
                    "value": float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None}
    mod = _grade_module()
    if mod is None:
        return None
    try:
        g = mod.grade_for_payload(cal)
    except Exception:
        return None
    if not g:
        return None
    return {"level": g["level"], "metric": g["metric"], "value": g["value"]}


def _entries_of(grade) -> dict:
    """X 档挡住后续入口：导出成品 / 重建（拿已有结果出东西）/ 轨迹估计。

    重新标定与重算**永远开着** —— 那是把 X 救回来的唯一一条路，挡住它等于把会话锁死。
    grade 判不出来（None）时不算 X，入口照开；页面按这四个位禁用按钮，接口这边如实发。
    """
    ok = not (isinstance(grade, dict) and str(grade.get("level") or "").upper() == "X")
    return {"export": ok, "rebuild": ok, "trajectory": ok}


def _gate_of(grade):
    """X 档的放行闸：只给页面弹窗用的字段，后端不设开关、也不写死拒绝。

    requires_ack=true 的意思是「需要用户明确确认后才放行导出/重建/轨迹」；
    entries 仍是"能不能直接放行"的现有语义（X 档 false），两者分工不同：
    entries 说不可直接放行，gate 说"确认后仍可放行"以及为什么拦。
    """
    if not (isinstance(grade, dict) and str(grade.get("level") or "").upper() == "X"):
        return None
    value, metric = grade.get("value"), grade.get("metric")
    numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
    mod = _grade_module()                       # 阈值仍只有 grade.py 一个出处
    limit = ((getattr(mod, "THRESHOLDS", None) or {}).get("C") if mod else None)
    if numeric:
        what = "重投影 RMS %.3f px（%s）" % (value, metric or "口径不明")
        if isinstance(limit, (int, float)):
            what += "超过 C 档上限 %.2f px" % limit
    else:
        what = "重投影误差没读出来（%s）" % (metric or "口径不明")
    return {"level": "X", "value": value if numeric else None, "metric": metric,
            "requires_ack": True,
            "hint": what + "：这个标定结果不能直接用，确认要带着这个误差继续导出/重建/轨迹吗？"}


def _display_name(d: Path, sj: dict) -> str:
    """卡片显示名：session.json 的 session_name.current 优先，没记过就用目录名。

    改名端点会把两者写一致；真出现不一致（目录被人在外面改了名），接口的 key 仍是目录名
    （card["name"]），显示名只影响文案，不影响任何一次调用。
    """
    sn = sj.get("session_name") if isinstance(sj, dict) else None
    cur = str((sn or {}).get("current") or "").strip() if isinstance(sn, dict) else ""
    return cur or d.name


def _load_json(p: Path):
    """读一个 json 文件。不存在返回 (None, None)，读坏了返回 (None, 错误说明)——改名时宁可不动手。"""
    if not p.is_file():
        return None, None
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        return None, "%s 读不出来（%s）" % (p.name, e)
    if not isinstance(j, dict):
        return None, "%s 不是个对象" % p.name
    return j, None


def _write_json(p: Path, obj: dict) -> None:
    """先写 .tmp 再替换：半截文件比没有文件更糟。"""
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def _ts_of(text) -> tuple:
    """从目录名（或 session.json 的 created_at）里取出 (年月日, 时分)。

    只认数字：20261209T163518_R0L2 / 2026-12-09T16:35:18 / 20261209-1635-11x8-8mm-C
    三种写法都能落到 20261209 + 1635。取不到返回 (None, None)。
    """
    digits = re.sub(r"\D", "", str(text or ""))
    m = re.match(r"(20\d{2})(\d{2})(\d{2})(\d{2})(\d{2})", digits)
    if not m:
        return None, None
    y, mo, dy, hh, mi = m.groups()
    return "%s%s%s" % (y, mo, dy), "%s%s" % (hh, mi)


def _grade_rename_blocker(d: Path, sj: dict, cal: dict):
    """算新目录名（契约：年月日-时间-板列x行-边长mm-档位，例 20261209-1635-11x8-8mm-C）。

    返回 (新名, 错误说明)。没有 grade 或板参数不全就不改名——宁可报一句人话，也不猜一个名字出来。
    """
    grade = _grade_of(cal)
    if not grade:
        return None, "这个会话还没有档位（grade），先标定一次再来改名"
    date, hhmm = _ts_of(d.name)
    if not date:
        date, hhmm = _ts_of((sj or {}).get("created_at"))
    if not date:
        return None, "目录名与 session.json 里都读不出日期/时分，改不了名"
    board = (cal or {}).get("board")
    if not isinstance(board, dict):
        board = {}
    if not board.get("cols") or not board.get("rows") or board.get("square_mm") in (None, ""):
        board = (sj or {}).get("board") if isinstance((sj or {}).get("board"), dict) else {}
    try:
        cols = int(round(float(board["cols"])))
        rows = int(round(float(board["rows"])))
        square = int(round(float(board["square_mm"])))
    except (KeyError, TypeError, ValueError):
        return None, "读不出棋盘格参数（board.cols / rows / square_mm），改不了名"
    return "%s-%s-%dx%d-%dmm-%s" % (date, hhmm, cols, rows, square, grade["level"]), None


def _swap_session_name(value: str, old: str, to: str) -> str:
    """把 calibration.json 的 source.session 改成新名。

    那个字段平时存的是**全路径**（calib_cli 收到什么写什么），所以只换最后一段；
    认不出来（存的就是个名字、或者根本对不上）就整个换成新名，反正它得指向改名后的会话。
    """
    v = str(value or "").strip()
    n = len(old)
    if n and len(v) > n and v[-n:].lower() == old.lower() and v[-n - 1] in "\\/":
        return v[: -n] + to
    return to


def _session_card(d: Path) -> dict:
    cal = d / "calib" / "calibration.json"
    # 拍照页手填的棋盘格参数记在 session.json 里（board 字段）。没标定过也要能读出来，
    # 否则处理页的列/行/边长三个框只能等标定完才填得上。
    sj: dict = {}
    try:
        sj = json.loads((d / "session.json").read_text(encoding="utf-8"))
    except Exception:
        sj = {}                                  # 没有或坏了就当没记，不能拖垮整页
    card = {
        "name": d.name,
        "left": _count_images(d, "left"),
        "right": _count_images(d, "right"),
        "calibrated": cal.is_file(),
        "calibrated_at": None,
        "mode": None,
        "shot_mode": (sj.get("capture") or {}).get("shot_mode"),
        "board": None,
        "board_source": None,          # "session.json" / "标定结果" / None —— 阶段条要说清参数是哪来的
        "rms": None,
        "grade": None,                 # {"level","metric","value"}；没标定或判不出来是 null
        "name_display": _display_name(d, sj),   # 卡片上给人看的名字（目录名长了不好读）
        "entries": _entries_of(None),  # 后续入口（导出/重建/轨迹）开不开；X 档关
        "gate": None,                  # X 档给页面弹窗用：requires_ack=true = 确认后仍可放行
    }
    if cal.is_file():
        try:
            j = json.load(open(cal, encoding="utf-8"))
            card["calibrated_at"] = j.get("created_at")
            card["mode"] = (j.get("source") or {}).get("side_mode")
            card["board"] = j.get("board")
            if j.get("board"):
                card["board_source"] = "标定结果"
            card["rms"] = {s: (m or {}).get("rms_px") for s, m in (j.get("mono") or {}).items()}
            st = j.get("stereo") or {}
            card["baseline_mm"] = st.get("baseline_mm")
            card["stereo_rms"] = st.get("rms_px")
            card["grade"] = _grade_of(j)
        except Exception as e:                       # 坏文件不能把整页拖垮
            card["error"] = "结果文件读不出来：%s" % e
    if sj.get("board"):                          # 拍照页手填的那组最权威（标定就是照它算的）
        card["board"] = sj["board"]
        card["board_source"] = "session.json"
    card.update(stereo_assign.session_card(d.name))   # 分配到的双目会话 / 内外参来源（拍照时选的优先）
    card["entries"] = _entries_of(card["grade"])  # 档位定下来之后才谈得上挡不挡入口
    card["gate"] = _gate_of(card["grade"])        # 挡归挡，页面确认一次仍然能放行
    return card



# ------------------------------------------------- 每张照片"误差为什么高"
# 指标定义照抄 out\迭代27-相机标定页重构\分析\reproj_diag.py 的 stats_of()：
#   lap      整图 Laplacian 方差（清晰度）
#   cov_avg / covmin  角点 5×5 邻域梯度幅值 / 全图 99.5 分位（局部对比度）
#   area_frac 角点 bbox 面积 / 画幅
#   border_px 角点到画面四边的最小距离
#   tilt_deg  板面法向量与光轴夹角（Rodrigues 解出，来自结果文件里的 rvec）
# 阈值依据：240 张真实照片（7 个会话，中位 0.596 px、最大 2.881 px）实测，
# 误差最大的 10% 与误差小的那半相比 —— 倾角 28.9° vs 12.9°（×2.23）、
# covmin 0.321 vs 0.503（×0.64）、整板对比度 0.52 vs 0.64、贴边 217 px vs 240 px、
# 面积 0.086 vs 0.072（大误差反而更大 → "板子太小"不是主因，只当兜底）。
# 在 42 张 >1 px 的图上复核：倾角≥35° 命中 12 张、covmin<0.30 命中 13 张、
# 贴边<150px 命中 8 张，三者合计覆盖 26/42（62%），误差最大 10% 那批覆盖 67%。
#: 「误差过高」的判定线（px）。页面的图例与禁用逻辑都跟着这个字段走，改这里等于改全站口径。
#: 0.5 px 是按用户要求收紧后的线；它同时决定 diagnose_frames 只给哪几张算指标（每张要读 5MP 原图）。
DIAG_OVER_PX = 0.5
#: 逐张细算的上限：只给误差最大的前这么多张读 5MP 原图算指标（每张约 0.38 s，12 张 ≈ 4.5 s）。
#: 阈值收紧到 0.5 px 后，最坏一批的超标照片从 14 张涨到 39 张；不设上限要干等 15 s。
#: 接口把这个数原样发出去（detail_limit），页面和测试都从返回值取，别再抄一份。
DIAG_DETAIL_LIMIT = 12
DIAG_TILT_DEG = 35.0
DIAG_COVMIN = 0.30
DIAG_BORDER_PX = 150.0
DIAG_AREA = 0.02
PAGE_API = 2           # 处理页接口版本（2026-12 重排：新增 diagnostics / stereo-from-mono）
MAX_STEREO_RMS = 3.0    # 合成双目时，RMS 超过这个就认为配对前提不成立（实测：真配对 0.82 px，配错 155 px）
_DIAG_CACHE: dict = {}    # (原图绝对路径, mtime_ns, frame_key) → (indicators, reason)：同一页来回点不重算


def _tilt_deg(pose) -> float | None:
    """板面与光轴的夹角。没有姿态（旧结果文件）就给 None，不瞎补 0。"""
    try:
        rv = np.array((pose or {}).get("rvec"), float).reshape(3, 1)
    except (TypeError, ValueError):
        return None
    if rv.shape != (3, 1) or not np.all(np.isfinite(rv)):
        return None
    R, _ = cv2.Rodrigues(rv)
    n = R @ np.array([[0.0], [0.0], [1.0]])
    return float(np.degrees(np.arccos(min(1.0, abs(float(n[2, 0]))))))


def frame_indicators(gray, corners, size, pose) -> dict:
    """一张图的指标。gray 是灰度原图，corners 是结果文件里存的角点。"""
    W, H = int(size[0]), int(size[1])
    pts = np.asarray(corners, np.float32).reshape(-1, 2)
    mag = cv2.magnitude(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3),
                        cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
    # 每 4 个像素取一个算分位数：实测 274.3 vs 269.5（差 2%），单张省 50 ms
    edge = float(np.percentile(mag[::4, ::4], 99.5)) or 1.0
    cov = []
    for x, y in pts:
        xi, yi = int(round(float(x))), int(round(float(y)))
        cov.append(float(mag[max(0, yi - 2):yi + 3, max(0, xi - 2):xi + 3].mean()) / edge)
    xs, ys = pts[:, 0], pts[:, 1]
    return {
        "lap": float(cv2.Laplacian(gray, cv2.CV_32F).var()),
        "cov_avg": float(np.mean(cov)),
        "covmin": float(np.min(cov)),
        "area_frac": float((xs.max() - xs.min()) * (ys.max() - ys.min()) / float(W * H)),
        "border_px": float(min(xs.min(), ys.min(), W - 1 - xs.max(), H - 1 - ys.max())),
        "tilt_deg": _tilt_deg(pose),
    }


def why_high_error(ind: dict) -> str:
    """把指标翻成一句人话。**每条都带实测数字**，指标变了话就跟着变。"""
    hits = []
    t = ind.get("tilt_deg")
    if t is not None and t >= DIAG_TILT_DEG:
        hits.append("板子太斜（%.0f°），格子被压扁，角点定不准" % t)
    cm = ind.get("covmin")
    if cm is not None and cm < DIAG_COVMIN:
        hits.append("最弱的角点局部对比度只有 %.2f（低于 %.2f），发虚或反光" % (cm, DIAG_COVMIN))
    b = ind.get("border_px")
    if b is not None and b < DIAG_BORDER_PX:
        hits.append("板子离画面边只剩 %.0f 像素（低于 %.0f），那里畸变最重" % (b, DIAG_BORDER_PX))
    a = ind.get("area_frac")
    if a is not None and a < DIAG_AREA:
        hits.append("板子只占画面 %.1f%%，太小" % (a * 100.0))
    if hits:
        return "；".join(hits)
    return "各项指标都不越界，误差来自整批拟合（同批其它照片把解拉偏了），剔掉重算再看"


def _err_stats(frames) -> dict:
    """重投影误差的统计量：阶段条与图表都吃这一份，口径只有一处。"""
    def blk(vals):
        if not vals:
            return None
        a = np.asarray(vals, float)
        return {"n": int(a.size), "mean": float(a.mean()), "median": float(np.median(a)),
                "max": float(a.max()), "p90": float(np.percentile(a, 90)),
                "std": float(a.std(ddof=1)) if a.size > 1 else 0.0}

    def errs(side=None):
        return [float(f["reproj_err_px"]) for f in (frames or [])
                if isinstance(f.get("reproj_err_px"), (int, float))
                and (side is None or f.get("side") == side)]

    allv = errs()
    out = blk(allv) or {"n": 0}
    out["over_px"] = DIAG_OVER_PX
    out["over_count"] = sum(1 for v in allv if v > DIAG_OVER_PX)
    out["per_side"] = {s: blk(errs(s)) for s in sorted({f.get("side") for f in (frames or []) if f.get("side")})}
    return out


def _K_of(m: dict) -> np.ndarray:
    """结果文件里的 fx/fy/cx/cy → 3×3 内参矩阵。"""
    return np.array([[float(m["fx"]), 0.0, float(m["cx"])],
                     [0.0, float(m["fy"]), float(m["cy"])],
                     [0.0, 0.0, 1.0]], float)


def _pair_view(payload) -> dict:
    """把逐张重投影误差合成「一对一根柱」的综合误差 + 综合统计量（口径唯一出处）。

    综合误差 = 同一对左右两侧误差的均方根（只有一侧就用这一侧）。
    每对误差取 frames[].reproj_err_px（单目标定的逐张重投影误差，左右各一），
    只有某侧缺这个数时才退到 stereo.per_pair_err_px 里的同侧误差。
    返回 {"pairs": [{pair_key, sides, frame_keys, err_L, err_R, err}], "stats": {...}}。
    """
    payload = payload or {}
    frames = [f for f in (payload.get("frames") or []) if isinstance(f, dict)]
    st = payload.get("stereo") or {}
    per_err = {}
    for it in (st.get("per_pair_err_px") or []):
        if isinstance(it, dict) and it.get("pair"):
            per_err[str(it["pair"])] = it
    groups, order = {}, []
    for f in frames:
        k = str(f.get("pair_key") or f.get("frame_key") or "")
        if not k:
            continue
        if k not in groups:
            groups[k] = {}
            order.append(k)
        groups[k][f.get("side") or "?"] = f

    def _order(k):
        f0 = next(iter(groups[k].values()))
        seq = f0.get("pair_seq")
        return (0, seq, k) if isinstance(seq, (int, float)) else (1, 0, k)

    pairs = []
    for k in sorted(order, key=_order):
        sides = groups[k]
        e = {"L": None, "R": None}
        pe = per_err.get(k) or {}
        for s in ("L", "R"):
            if s in sides and isinstance(sides[s].get("reproj_err_px"), (int, float)):
                e[s] = float(sides[s]["reproj_err_px"])
            if e[s] is None:
                v = pe.get("err_%s_px" % s)
                if isinstance(v, (int, float)):
                    e[s] = float(v)
        vals = [v for v in e.values() if v is not None]
        if not vals:
            continue
        comb = math.sqrt(sum(v * v for v in vals) / len(vals))
        pairs.append({"pair_key": k,
                      "sides": [s for s in ("L", "R") if s in sides],
                      "frame_keys": {s: sides[s].get("frame_key") for s in ("L", "R") if s in sides},
                      "err_L": e["L"], "err_R": e["R"], "err": comb})
    vals = [p["err"] for p in pairs]
    if vals:
        arr = np.asarray(vals, float)
        ps = {"n": int(arr.size), "mean": float(arr.mean()), "median": float(np.median(arr)),
              "max": float(arr.max()), "p90": float(np.percentile(arr, 90)),
              "std": float(arr.std(ddof=1)) if arr.size > 1 else 0.0,
              "over_px": DIAG_OVER_PX, "over_count": int((arr > DIAG_OVER_PX).sum())}
    else:
        ps = {"n": 0, "over_px": DIAG_OVER_PX, "over_count": 0}
    return {"pairs": pairs, "stats": ps}


def _excluded_pair_keys(cal: dict) -> list:
    """从结果里收集人工剔除的 pair_key（兼容老结果的 source.excluded）—— 重跑标定时继续剔掉。"""
    cal = cal or {}
    pool = list(cal.get("frames") or []) + list(cal.get("excluded_frames") or [])
    k2p = {f.get("frame_key"): f.get("pair_key") for f in pool if isinstance(f, dict)}
    out = set()
    for f in (cal.get("excluded_frames") or []):
        if isinstance(f, dict) and f.get("pair_key"):
            out.add(str(f["pair_key"]))
    for k in ((cal.get("quality") or {}).get("excluded") or []):
        p = k2p.get(k) or re.sub(r"_[LR]$", "", str(k), flags=re.I)
        if p:
            out.add(str(p))
    for x in ((cal.get("source") or {}).get("excluded") or []):
        p = k2p.get(x) or re.sub(r"_(L|R)$", "", str(x).strip(), flags=re.I)
        if p:
            out.add(str(p))
    return sorted(out)


def _pair_errors(keys, objs, imgL, imgR, KL, DL, KR, DR, R, T) -> list:
    """逐对双目误差：解左位姿 → 用 R、T 推右位姿 → 两边各投影回原图（与 calib_cli 同一套算法）。"""
    out = []
    Rm_ = np.asarray(R, float)
    T3 = np.asarray(T, float).reshape(3)
    for k, o, il, ir in zip(keys, objs, imgL, imgR):
        try:
            _, rvL, tvL = cv2.solvePnP(o, il, KL, DL, flags=cv2.SOLVEPNP_ITERATIVE)
            Rl, _ = cv2.Rodrigues(rvL)
            rvR, _ = cv2.Rodrigues(Rm_ @ Rl)
            tvR = Rm_ @ tvL + T3.reshape(3, 1)
            pL, _ = cv2.projectPoints(o, rvL, tvL, KL, DL)
            pR, _ = cv2.projectPoints(o, rvR, tvR, KR, DR)
            out.append({"pair": k,
                        "err_L_px": float(np.linalg.norm(pL.reshape(-1, 2) - il.reshape(-1, 2), axis=1).mean()),
                        "err_R_px": float(np.linalg.norm(pR.reshape(-1, 2) - ir.reshape(-1, 2), axis=1).mean())})
        except cv2.error:
            continue
    return out


def _raw_dir(session_dir: Path, side: str) -> Path | None:
    """会话里某一侧的图片目录（采集台写 raw\left / raw\right）。"""
    names = ("raw/left", "left") if side == "L" else ("raw/right", "right")
    for n in names:
        p = session_dir / n
        if p.is_dir():
            return p
    return None


_DET_CACHE: dict = {}


def _detect_on(folder: Path | None, pattern, limit: int):
    """在某个目录里检角点（limit <= 0 = 全部照片；否则最多 limit 张，按序号均匀挑）。

    返回 ({pair_key: (corners, 会话内相对路径)}, 该目录总张数, 实际试了几张)。
    结果缓存按 (路径, mtime)：同一页反复点同一侧不用再等一分钟。
    """
    if folder is None:
        return {}, 0, 0
    mod = _cli_module()
    files = mod.list_images(str(folder))
    if not files:
        return {}, 0, 0
    n = len(files)
    if limit <= 0 or n <= limit:
        picked = files
    else:
        step = (n - 1) / float(max(1, limit - 1))
        picked = [files[int(round(i * step))] for i in range(limit)]
    out = {}
    for p in picked:
        try:
            key = (str(p), os.stat(p).st_mtime_ns, int(pattern[0]), int(pattern[1]))
        except OSError:
            continue
        hit = _DET_CACHE.get(key)
        if hit is None:
            gray = mod.imread_gray(p)
            hit = (None, None) if gray is None else mod.detect_corners(gray, pattern)
            if len(_DET_CACHE) > 400:
                _DET_CACHE.clear()
            _DET_CACHE[key] = hit
        corners, _how = hit
        if corners is None:
            continue
        rel = Path(p).relative_to(folder.parent.parent).as_posix()   # raw\left\P1_L.png → raw/left/P1_L.png
        out[mod.pair_key(p, "L")] = (np.asarray(corners, np.float32).reshape(-1, 2), rel)
    return out, n, len(picked)


def _resolve_source(sess: str, result_path: str):
    """session 或 result_path 二选一 → (结果文件, 会话目录 or None)。"""
    if sess:
        p = _session_dir(sess) / "calib" / "calibration.json"
        return p, p.parent.parent
    if not result_path:
        raise ValueError("缺少 session 或 result_path")
    src = Path(os.path.abspath(result_path))
    if not any(str(src).startswith(r + os.sep) for r in (str(DATA_ROOT), str(OUT_BASE))):
        raise ValueError("结果文件不在 数据/ 或 产物/ 下，不处理")
    if not src.is_file():
        raise ValueError("结果文件不存在：%s" % src)
    return src, None


def _frame_image_path(f: dict, session_dir, cal: dict) -> Path | None:
    """结果文件里的相对路径 → 磁盘上的原图。

    结果里记的是**当时的绝对路径**，项目搬过家就全失效（实测本机 05_标定程序 → DIC课设工作台），
    所以按优先级挨个试：会话目录 → 结果里记的会话名（到当前 数据\runs 下找）→ 结果里记的左右目录。
    """
    fp = (f.get("file") or "").replace("\\", "/")
    if session_dir is not None:
        return (session_dir / fp).resolve()
    src = cal.get("source") or {}
    cands = []
    if f.get("session"):
        cands.append(DATA_ROOT / f["session"] / fp)
    sname = os.path.basename(str(src.get("session") or src.get("left_session") or "").rstrip("\\/"))
    if sname:
        cands.append(DATA_ROOT / sname / fp)
    base = str(src.get("right_dir" if f.get("side") == "R" else "left_dir") or "")
    if base:
        cands.append(Path(base) / os.path.basename(fp))
    for c in cands:
        try:
            if c.is_file():
                return c.resolve()
        except OSError:
            continue
    return cands[0].resolve() if cands else None


def diagnose_frames(frames, session_dir, cal, only_over=True, detail_limit=None) -> list:
    """给"误差过高"的每张算指标 + 中文原因。

    only_over=True 时只算超阈值的（省读图时间）；detail_limit 再把范围收到**误差最大的前 N 张**——
    每张要读 5MP 原图算角点局部对比度（实测 ~0.38 s），阈值收到 0.5 px 后最坏一批超标照片从
    14 张涨到 39 张，不封顶就是 15 s 的干等。超限的那些**不许凭空消失**：照样进 items（带文件名与
    误差），只是没有指标与原因，并用 omitted=True 标出来，页面据此提示"另有 X 张未细算"。
    """
    size = cal.get("image_size") or [0, 0]
    frames = list(frames or [])
    cand = [i for i, f in enumerate(frames)
            if isinstance(f.get("reproj_err_px"), (int, float))
            and not (only_over and float(f["reproj_err_px"]) <= DIAG_OVER_PX)]
    detail = set(cand)
    if detail_limit is not None and len(cand) > detail_limit:
        detail = set(sorted(cand, key=lambda i: -float(frames[i]["reproj_err_px"]))[:detail_limit])
    items = []
    for i, f in enumerate(frames):
        err = f.get("reproj_err_px")
        if not isinstance(err, (int, float)):
            continue
        if only_over and float(err) <= DIAG_OVER_PX:
            continue
        if i not in detail:                      # 超标但排在细算上限之外：只标不细算
            items.append({"frame_key": f.get("frame_key"), "side": f.get("side"),
                          "file": f.get("file"), "err_px": float(err),
                          "indicators": None, "reason": None, "omitted": True})
            continue
        p = _frame_image_path(f, session_dir, cal)
        ind, reason = None, None
        if p is None or not p.is_file():
            reason = "原图找不到了（%s），算不了指标" % (f.get("file") or "?")
        else:
            key = (str(p), p.stat().st_mtime_ns, f.get("frame_key"))
            hit = _DIAG_CACHE.get(key)
            if hit is None:
                gray = _cli_module().imread_gray(str(p))       # 中文路径必须走 imdecode
                if gray is None:
                    hit = (None, "原图读不出来：%s" % p.name)
                else:
                    ind = frame_indicators(gray, f.get("corners") or [], size, f.get("pose"))
                    hit = (ind, why_high_error(ind))
                if len(_DIAG_CACHE) > 4000:                    # 别让缓存无限长
                    _DIAG_CACHE.clear()
                _DIAG_CACHE[key] = hit
            ind, reason = hit
        items.append({"frame_key": f.get("frame_key"), "side": f.get("side"),
                      "file": f.get("file"), "err_px": float(err),
                      "indicators": ind, "reason": reason, "omitted": False})
    items.sort(key=lambda x: -x["err_px"])
    return items


# ---------------------------------------------------------------- 导入任意文件夹
# 为什么要有这段：老师/同学给的照片往往是一个平铺目录（手机拍的、没有 raw\left），
# 不能强迫人家按采集台的结构摆。所以给一个"选文件夹 → 认板 → 直接标定"的入口。
OUT_BASE = PRODUCTS.resolve()      # 项目根/产物（打包后 = exe 旁边/产物）
IMPORT_ROOTS: set = set()          # 允许出图的目录（导入过的），防止变成任意文件读取
IMG_EXT = (".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff")


def _count_imgs_in(d: Path) -> int:
    """数一个目录里直接放着的图片（导入文件夹时用）。
    注意：不要叫 _count_images —— 上面已经有一个"按左右侧数 raw/left"的同名函数，
    重名会把那个覆盖掉，/api/process/sessions 会直接 500（实测踩过）。"""
    try:
        return sum(1 for f in os.listdir(d) if f.lower().endswith(IMG_EXT))
    except OSError:
        return 0


@bp.get("/api/process/browse")
def api_browse():
    """列目录：给"导入文件夹"用的简易浏览器。path 为空时列盘符。"""
    raw = (request.args.get("path") or "").strip()
    if not raw:
        import string
        drives = [{"name": d + ":" + os.sep, "path": d + ":" + os.sep, "images": 0}
                  for d in string.ascii_uppercase if os.path.isdir(d + ":" + os.sep)]
        return jsonify({"ok": True, "path": "", "parent": None, "dirs": drives,
                        "image_count": 0, "sample": []})
    p = Path(os.path.abspath(raw))
    if not p.is_dir():
        return jsonify({"ok": False, "error": "不是文件夹：%s" % raw})
    dirs = []
    try:
        for name in sorted(os.listdir(p), key=lambda s: s.lower()):
            sub = p / name
            if sub.is_dir() and not name.startswith("."):
                dirs.append({"name": name, "path": str(sub), "images": _count_imgs_in(sub)})
            if len(dirs) >= 300:          # 大目录别拖垮页面
                break
    except OSError as e:
        return jsonify({"ok": False, "error": "读不了这个文件夹：%s" % e})
    sample = []
    try:
        sample = [f for f in sorted(os.listdir(p)) if f.lower().endswith(IMG_EXT)][:6]
    except OSError:
        pass
    parent = str(p.parent) if p.parent != p else ""
    return jsonify({"ok": True, "path": str(p), "parent": parent, "dirs": dirs,
                    "image_count": _count_imgs_in(p), "sample": sample})


@bp.post("/api/process/import")
def api_import():
    """把任意文件夹里的照片当成"一台相机的单目数据"直接标定。"""
    from datetime import datetime
    body = request.get_json(silent=True) or {}
    raw = (body.get("dir") or "").strip()
    if not raw:
        return jsonify({"ok": False, "error": "先选一个文件夹"})
    d = Path(os.path.abspath(raw))
    if not d.is_dir():
        return jsonify({"ok": False, "error": "不是文件夹：%s" % raw})
    n = _count_imgs_in(d)
    if n < 3:
        return jsonify({"ok": False, "error": "这个文件夹里只有 %d 张图片，至少要 3 张（实用上 15 张以上）" % n})
    try:
        cols = int(body.get("cols")); rows = int(body.get("rows")); square = float(body.get("square"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "棋盘格参数要填三个数：列、行、边长(mm)"})

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = OUT_BASE / ("导入-%s-%s" % (d.name, stamp))
    argv = ["--single", str(d), "--cols", str(cols), "--rows", str(rows),
            "--square", str(square), "--out", str(out),
            "--board-note", body.get("note") or ("界面导入文件夹：%s" % d)]
    ok, log = run_calibration(argv)
    IMPORT_ROOTS.add(str(d))
    result = None
    if ok:
        try:
            result = json.loads((out / "calibration.json").read_text(encoding="utf-8"))
        except Exception as e:
            log += "\n[警告] 结果文件读不出来：%s" % e
    return jsonify({"ok": ok, "error": None if ok else "标定没通过（看下面的日志）",
                    "log": log, "out": str(out), "dir": str(d),
                    "result_path": str(out / "calibration.json"),
                    "image_count": n, "result": result,
                    "stats": _err_stats((result or {}).get("frames") or []),
                    "pairs": _pair_view(result or {})["pairs"],
                    "pair_stats": _pair_view(result or {})["stats"]})


def _expand_excluded_to_pairs(frames, excl):
    """把「点掉的某一张」扩成「整个瞬间的两张」（剔除单位是一对，理由见 process_page.html 同段注释）。"""

    want = {str(x) for x in (excl or [])}
    key2pair = {f.get("frame_key"): f.get("pair_key") for f in frames}
    pairs = {key2pair.get(k) for k in want if key2pair.get(k)}
    if not pairs:
        return want, set()
    out = {f.get("frame_key") for f in frames if f.get("pair_key") in pairs}
    return out, pairs


@bp.post("/api/process/recalibrate")
def api_recalibrate():
    """剔除（或恢复）若干张后重新标定，并给出"前后对照"。

    为什么不重新检测角点：结果文件里已经存着每一张的角点，剔图重算＝用同一批角点去掉几张再解，
    数学上完全等价，但**从两分钟变一秒**。被剔的照片会写进 excluded_frames（连名字带角点），
    重新打开页面时仍以「已删除」置底显示；点了恢复的才需要现检出它的角点。
    结果除了在 产物/剔除-* 留一份历史，还会写回会话自己的 calib/calibration.json ——
    重新打开会话看到的就是这次重算后的状态，不用再把剔除/重算做一遍。
    """
    from datetime import datetime
    body = request.get_json(silent=True) or {}
    want = {str(x) for x in (body.get("excluded") or [])}

    sess = (body.get("session") or "").strip()
    rp = (body.get("result_path") or "").strip()
    try:
        src, _sdir = _resolve_source(sess, rp)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)})
    if not src.is_file():
        return jsonify({"ok": False, "error": "这个会话还没有标定结果，先点「开始标定」"})

    cal = json.loads(src.read_text(encoding="utf-8"))
    cols = int(body.get("cols") or cal["board"]["cols"])
    rows = int(body.get("rows") or cal["board"]["rows"])
    square = float(body.get("square") or cal["board"]["square_mm"])
    size = tuple(cal["image_size"])
    frames = cal.get("frames") or []
    old_ex = [f for f in (cal.get("excluded_frames") or []) if isinstance(f, dict)]

    # 全量池 = 现在参与标定的 + 之前剔除的（后者恢复时要用它存着的角点，没有就现检）
    pool, seen = [], set()
    for f in list(frames) + old_ex:
        fk = f.get("frame_key")
        if not fk or fk in seen:
            continue
        pool.append(dict(f))
        seen.add(fk)
    key2pair = {f.get("frame_key"): f.get("pair_key") for f in pool}
    # 剔除的单位是「一对」：点掉左图，右图跟着走（双目）；单目里每对只有一张，等于原样
    want_pairs = {key2pair.get(k) for k in want if key2pair.get(k)}
    excl = {f.get("frame_key") for f in pool if f.get("pair_key") in want_pairs}

    # 之前已删、这次不在 excluded 里的 → 视为恢复；缺角点的从原图现检一次
    mod = _cli_module()
    restore = [f for f in pool if f.get("frame_key") not in excl and not f.get("corners")]
    for f in restore:
        sdir = _sdir
        if sdir is None:
            cand = (cal.get("source") or {}).get("session") or ""
            sdir = Path(cand) if cand and Path(cand).is_dir() else None
        p = (sdir / f.get("file")) if (sdir and f.get("file")) else None
        corners = None
        if p is not None and p.is_file():
            gray = mod.imread_gray(str(p))
            if gray is not None:
                corners, _how = mod.detect_corners(gray, (cols, rows))
        if corners is None:
            return jsonify({"ok": False, "error":
                            "恢复 %s 失败：这张照片检不出 %d×%d 内角点（或原图找不到）"
                            % (f.get("frame_key"), cols, rows)})
        f["corners"] = [[float(x), float(y)] for x, y in np.asarray(corners).reshape(-1, 2)]

    keep = [f for f in pool if f.get("frame_key") not in excl]
    if len(keep) < 4:
        return jsonify({"ok": False, "error": "剔除后只剩 %d 张，至少留 4 张（实用上 12 张以上）" % len(keep)})

    objp = mod.board_object_points(cols, rows, square)
    new_frames, new_mono, poses = [], {}, {}
    for side in sorted({f["side"] for f in keep}):
        fs = [f for f in keep if f["side"] == side]
        objs = [objp for _ in fs]
        imgs = [np.array(f["corners"], np.float32) for f in fs]
        rms, K, D, rvecs, tvecs = mod.calibrate_mono(objs, imgs, size)
        errs = mod.reproj_errors(objs, imgs, rvecs, tvecs, K, D)
        cv = mod.fx_crossval(objs, imgs, size)
        new_mono[side] = {
            "camera_index": (cal["mono"].get(side) or {}).get("camera_index"),
            "fx": float(K[0, 0]), "fy": float(K[1, 1]), "cx": float(K[0, 2]), "cy": float(K[1, 2]),
            "dist": [float(x) for x in D[:5]], "rms_px": float(rms),
            "used_files": [f.get("pair_key") for f in fs],
            "per_image_err_px": [float(e) for e in errs],
            "fx_crossval": cv,
        }
        poses[side] = (rvecs, tvecs)
        for f, rv, tv, e in zip(fs, rvecs, tvecs, errs):
            g = dict(f)
            g["pose"] = {"rvec": [float(x) for x in np.asarray(rv).reshape(-1)],
                         "tvec": [float(x) for x in np.asarray(tv).reshape(-1)]}
            g["reproj_err_px"] = float(e)
            new_frames.append(g)

    # 双目这一段以前用了 cv2 却没 import，异常被 except 无声吞掉 → 用户看到"重算成功"却丢了基线。
    # 现在：失败必须把原因带回去（stereo_error），成功必须带每对误差。
    stereo, stereo_error = None, None
    if len(new_mono) == 2:
        by_side = {}
        for fr in new_frames:
            by_side.setdefault(fr["side"], {})[fr.get("pair_key")] = fr
        keys = [k for k in by_side.get("L", {}) if k in by_side.get("R", {})]
        if len(keys) < 3:
            stereo_error = "左右两边都还有照片的只剩 %d 对，双目至少要 3 对（实用上 15 对）" % len(keys)
        else:
            try:
                objs = [objp for _ in keys]
                imgL = [np.array(by_side["L"][k]["corners"], np.float32) for k in keys]
                imgR = [np.array(by_side["R"][k]["corners"], np.float32) for k in keys]
                KL = _K_of(new_mono["L"])
                KR = _K_of(new_mono["R"])
                DL = np.array(new_mono["L"]["dist"], float).reshape(1, -1)
                DR = np.array(new_mono["R"]["dist"], float).reshape(1, -1)
                s_rms, _, _, _, _, R, T, _, _ = cv2.stereoCalibrate(
                    objs, imgL, imgR, KL, DL, KR, DR, size,
                    flags=cv2.CALIB_FIX_INTRINSIC,
                    criteria=(cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 200, 1e-9))
                T = T.reshape(3)
                stereo = {"R": np.asarray(R).tolist(), "T_mm": T.tolist(),
                          "baseline_mm": float(np.linalg.norm(T)), "rms_px": float(s_rms),
                          "rel_rotation_deg": float(np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1)))),
                          "used_pairs": keys,
                          "per_pair_err_px": _pair_errors(keys, objs, imgL, imgR, KL, DL, KR, DR, R, T)}
            except Exception as e:
                stereo, stereo_error = None, "双目重算失败：%s: %s" % (type(e).__name__, e)

    # 被剔除的照片：连同名字/配对/角点留在结果里（重新打开时置底显示「已删除」，恢复时不必重拍）
    excluded_records = []
    for f in pool:
        if f.get("frame_key") in excl:
            g = dict(f)
            g["reason"] = "excluded"
            excluded_records.append(g)
    excluded_records.sort(key=lambda f: (str(f.get("side") or ""), f.get("pair_seq") or 0))

    payload = dict(cal)
    payload.update({
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "board": {"cols": cols, "rows": rows, "square_mm": square,
                  "outer_mm": [round((cols + 1) * square, 3), round((rows + 1) * square, 3)],
                  "source": "recalibrated",
                  "given": {"cols": cols, "rows": rows, "square_mm": square,
                            "how": "剔除重算（沿用原结果里的角点）",
                            "note": "剔除 %d 对（%d 张）：%s" % (
                                len(want_pairs), len(excl),
                                "、".join(sorted(str(x) for x in want_pairs)) or "无")}},
        "mono": new_mono,
        "stereo": stereo,
        "frames": new_frames,
        "excluded_frames": excluded_records,
        "quality": {"side_mode": ("stereo" if len(new_mono) == 2 else "mono-" + list(new_mono)[0]),
                    "used_frames": len(new_frames),
                    "excluded": sorted(excl),
                    "excluded_pairs": sorted(str(x) for x in want_pairs),
                    "used_pairs": len((stereo or {}).get("used_pairs") or [])},
    })
    gm = _grade_module()
    try:
        payload["grade"] = gm.grade_for_payload(payload) if gm is not None else None
    except Exception:
        payload["grade"] = None

    # 产物里留一份历史；会话自己的结果才是「重新打开看到的那份」
    label = src.parent.name if src.parent.name != "calib" else src.parent.parent.name
    out = OUT_BASE / ("剔除-%s-%s" % (label, datetime.now().strftime("%Y%m%d-%H%M%S")))
    out.mkdir(parents=True, exist_ok=True)
    archive_cal = out / "calibration.json"
    archive_cal.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    import csv as _csv
    with open(out / "per_image.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = _csv.DictWriter(fh, fieldnames=["side", "file", "err_px"])
        w.writeheader()
        for f in sorted(new_frames, key=lambda x: -x["reproj_err_px"]):
            w.writerow({"side": f["side"], "file": f.get("pair_key"), "err_px": round(f["reproj_err_px"], 4)})

    canonical, persisted = archive_cal, False
    if sess or src.parent.name == "calib":
        sdir = _sdir or src.parent.parent
        session_cal = sdir / "calib" / "calibration.json"
        session_cal.parent.mkdir(parents=True, exist_ok=True)
        _write_json(session_cal, payload)
        canonical, persisted = session_cal, True

    def stat(cal_obj, frames_obj):
        mm = cal_obj.get("mono") or {}
        # 合成双目/老结果的帧可能没有逐张误差（None）——max 会把 None 混进去直接 500。
        errs = [float(f["reproj_err_px"]) for f in frames_obj
                if isinstance(f.get("reproj_err_px"), (int, float))]
        return {"frames": len(frames_obj),
                "rms": {s: mm[s]["rms_px"] for s in mm},
                "fx": {s: mm[s]["fx"] for s in mm},
                "jitter": {s: (mm[s].get("fx_crossval") or {}).get("fx_rel_std_pct") for s in mm},
                "max_err": max(errs, default=0)}

    view = _pair_view(payload)
    return jsonify({"ok": True, "out": str(out), "result": payload,
                    "result_path": str(canonical),
                    "archive_path": str(out),
                    "persisted": persisted,
                    "before": stat(cal, frames), "after": stat(payload, new_frames),
                    "stats": _err_stats(new_frames),
                    "pairs": view["pairs"], "pair_stats": view["stats"],
                    "stereo_error": stereo_error,
                    "excluded": sorted(excl), "excluded_count": len(excl),
                    "excluded_pairs": len(want_pairs)})

@bp.get("/api/process/raw")
def api_raw():
    """把导入目录里的原图发给页面（只允许导入过的那几个目录）。"""
    raw = (request.args.get("path") or "").strip()
    if not raw:
        return jsonify({"ok": False, "error": "缺 path"}), 400
    p = Path(os.path.abspath(raw))
    if p.suffix.lower() not in IMG_EXT or not p.is_file():
        return jsonify({"ok": False, "error": "不是图片：%s" % raw}), 400
    if not any(str(p).startswith(root + os.sep) for root in IMPORT_ROOTS):
        return jsonify({"ok": False, "error": "这个目录没有导入过，不给图"}), 403
    mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
    return send_file(str(p), mimetype=mime)


@bp.get("/favicon.ico")
def favicon():
    """浏览器一定会来要这个；不接就每次 404，控制台永远有一条红字。"""
    return Response(status=204)


@bp.get("/process")
def process_page():
    page = HERE / "process_page.html"
    if not page.is_file():
        return Response("<h1>处理页文件缺失：process_page.html</h1>", mimetype="text/html")
    return Response(page.read_text(encoding="utf-8"), mimetype="text/html")


def _static_file(name: str, mime: str) -> Response:
    """处理页拆出来的样式 / 脚本（与 /trajectory.css、/trajectory.js 同一套做法）。"""
    f = HERE / name
    if not f.is_file():
        return Response("", mimetype=mime)
    return Response(f.read_text(encoding="utf-8"), mimetype=mime + "; charset=utf-8")


@bp.get("/process.css")
def process_css():
    return _static_file("process_page.css", "text/css")


@bp.get("/process-import.js")
def process_import_js():
    return _static_file("process_import.js", "application/javascript")


@bp.get("/process-merge.js")
def process_merge_js():
    return _static_file("process_merge.js", "application/javascript")


@bp.get("/api/process/sessions")
def api_sessions():
    if not DATA_ROOT.is_dir():
        return jsonify({"ok": False, "error": "数据目录不存在：%s" % DATA_ROOT, "sessions": []})
    cards = []
    for d in sorted(DATA_ROOT.iterdir(), key=lambda p: p.name, reverse=True):
        if d.is_dir() and (d / "raw").is_dir():
            # 已知真值的直线移动验证会话只给「轨迹追踪」用，不在标定数据处理页列出来（免得误选去标定）
            sj, _e = _load_json(d / "session.json")
            if isinstance(sj, dict) and sj.get("truth_motion"):
                continue
            cards.append(_purpose.annotate(_session_card(d)))
    return jsonify({"ok": True, "root": str(DATA_ROOT), "sessions": cards})


@bp.post("/api/process/rename-session")
def api_rename_session():
    """把会话目录改成规范名：年月日-时间-板列x行-边长mm-档位（例 20261209-1635-11x8-8mm-C）。

    默认**只预览**：body {"session": "<旧名>", "apply": false} 只把新旧名算给你看，
    磁盘一个字节都不动（页面可以先弹一次确认再真改）。apply=true 才动手。

    真改的时候三处必须一起改，否则下一次会话就"半个人"了：
      · 目录本身（_session_dir 只认 DATA_ROOT 的直接子目录，所以改完名仍能被所有接口认出来）
      · session.json 的 session_name.current / previous（这张卡以后叫什么、以前叫什么）
      · calibration.json 的 source.session / renamed_from（结果文件也得说清新名字）
    目标名已经存在就报错，绝不覆盖别人的会话；没有档位就不改名（规范名里那一位填不出来）。
    """
    body = request.get_json(silent=True) or {}
    try:
        d = _session_dir(body.get("session", ""))
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)})
    old = d.name
    sj_path = d / "session.json"
    cal_path = d / "calib" / "calibration.json"
    sj, err = _load_json(sj_path)
    if err:
        return jsonify({"ok": False, "error": err + "，先别改名"})
    cal, err = _load_json(cal_path)
    if err:
        return jsonify({"ok": False, "error": err + "，先别改名"})
    sj = sj if sj is not None else {}
    cal = cal if cal is not None else {}
    new_name, err = _grade_rename_blocker(d, sj, cal)
    if err:
        return jsonify({"ok": False, "error": err})
    if new_name == old:                     # 已经叫这个名字了：预览和执行都不动手
        return jsonify({"ok": True, "from": old, "to": new_name,
                        "preview": not body.get("apply"), "unchanged": True})
    target = d.parent / new_name
    if target.exists():                     # 已经有同名会话：报错，不覆盖
        return jsonify({"ok": False, "from": old, "to": new_name,
                        "error": "目标目录已存在，不覆盖：%s" % new_name})
    if not body.get("apply"):
        return jsonify({"ok": True, "from": old, "to": new_name, "preview": True})

    # ---------------- 从这里开始真改 ----------------
    sn = sj.get("session_name") if isinstance(sj.get("session_name"), dict) else {}
    history = []
    for x in list(sn.get("previous") or []) + [sn.get("current"), old]:
        x = str(x or "").strip()
        if x and x != new_name and x not in history:   # 旧名按先后顺序留着，去掉新名与重复
            history.append(x)
    sj["session_name"] = {"current": new_name, "previous": history}
    src = cal.get("source")
    if isinstance(src, dict):
        src["session"] = _swap_session_name(src.get("session"), old, new_name)
    else:
        cal["source"] = {"session": new_name}
    cal["renamed_from"] = old               # 上一次的名字；完整历史在 session.json 的 previous 里
    # 原文留一份：目录挪不动的时候按原样写回去，免得留下"名字没变、内容变了一半"的会话
    sj_text = sj_path.read_text(encoding="utf-8") if sj_path.is_file() else None
    cal_text = cal_path.read_text(encoding="utf-8") if cal_path.is_file() else None
    try:
        _write_json(sj_path, sj)            # 导入来的会话可能没有 session.json，这一步会补一份最小记录
        if cal_text is not None:
            _write_json(cal_path, cal)
        d.rename(target)
    except OSError as e:
        for path, text in ((sj_path, sj_text), (cal_path, cal_text)):
            if text is not None:
                try:
                    path.write_text(text, encoding="utf-8")
                except OSError:
                    pass                        # 复原也失败就先把错误说清楚，别掩盖真正的原因
        return jsonify({"ok": False, "from": old, "to": new_name,
                        "error": "改名失败（有文件正被占用？）：%s" % e})
    return jsonify({"ok": True, "from": old, "to": new_name, "preview": False})


@bp.get("/api/process/result")
def api_result():
    try:
        d = _session_dir(request.args.get("session", ""))
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)})
    cal = d / "calib" / "calibration.json"
    if not cal.is_file():
        return jsonify({"ok": False, "error": "这个会话还没标定过"})
    try:
        payload = json.loads(cal.read_text(encoding="utf-8"))
    except Exception as e:
        return jsonify({"ok": False, "error": "结果文件坏了：%s" % e})
    return jsonify({"ok": True, "calibration": payload,
                    "result_path": str(cal),
                    "grade": _grade_of(payload),     # 与卡片同一套口径（老结果文件也现算）
                    "stats": _err_stats(payload.get("frames") or []),
                    "pairs": _pair_view(payload)["pairs"],
                    "pair_stats": _pair_view(payload)["stats"]})


@bp.get("/api/process/export-intrinsics")
def api_export_intrinsics():
    """导出内参（JSON）：fx/fy/cx/cy、畸变、双目 R/T/基线，外加档位。session 或 result_path 二选一。

    有的会话判 X 档也能导出（页面已确认放行），这里不拿档位挡路 —— 挡不挡是界面的事，
    文件本身是“这份标定算出来的参数”，导出来照样得写清 source 与 grade。
    """
    from datetime import datetime
    try:
        src, sdir = _resolve_source((request.args.get("session") or "").strip(),
                                    (request.args.get("result_path") or "").strip())
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    if not src.is_file():
        return jsonify({"ok": False, "error": "这个会话还没有标定结果，先标定再导出内参"}), 404
    try:
        cal = json.loads(src.read_text(encoding="utf-8"))
    except Exception as e:
        return jsonify({"ok": False, "error": "结果文件坏了：%s" % e}), 400
    mono = cal.get("mono") or {}
    if not mono:
        return jsonify({"ok": False, "error": "这份结果里没有内参，导不出来"}), 400

    def _cam(m):
        K = _K_of(m)
        return {"camera_index": m.get("camera_index"),
                "fx": float(m["fx"]), "fy": float(m["fy"]),
                "cx": float(m["cx"]), "cy": float(m["cy"]),
                "K": [[float(x) for x in row] for row in K],
                "dist": [float(x) for x in (m.get("dist") or [])],
                "rms_px": m.get("rms_px"),
                "used_files": m.get("used_files") or []}

    st = cal.get("stereo") or None
    stereo = None
    if isinstance(st, dict) and st.get("R") is not None:
        stereo = {"R": st.get("R"), "T_mm": st.get("T_mm"),
                  "baseline_mm": st.get("baseline_mm"), "rms_px": st.get("rms_px"),
                  "rel_rotation_deg": st.get("rel_rotation_deg"),
                  "used_pairs": st.get("used_pairs") or []}
    raw_sess = (cal.get("source") or {}).get("session") or (str(sdir) if sdir else None) or src.parent.name
    sess_name = os.path.basename(str(raw_sess).rstrip("\\/")) or src.parent.name
    data = {
        "schema": "dic-intrinsics/1",
        "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "session": str(sess_name),
        "calibrated_at": cal.get("created_at"),
        "image_size": cal.get("image_size"),
        "board": cal.get("board"),
        "cameras": {s: _cam(m) for s, m in sorted(mono.items())},
        "stereo": stereo,
        "grade": _grade_of(cal),
        "source_calibration": str(src),
    }
    raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    safe = re.sub(r"[^0-9A-Za-z._-]+", "_", str(sess_name)).strip("_") or "session"
    return send_file(io.BytesIO(raw), mimetype="application/json", as_attachment=True,
                     download_name="intrinsics_%s.json" % safe)

@bp.get("/api/process/image")
def api_image():
    try:
        d = _session_dir(request.args.get("session", ""))
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    rel = (request.args.get("file") or "").replace("\\", "/")
    if not rel or rel.startswith("/") or ".." in rel:
        return jsonify({"ok": False, "error": "文件路径不合法"}), 400
    p = (d / rel).resolve()
    try:
        p.relative_to(d)                       # 必须仍在会话目录内
    except ValueError:
        return jsonify({"ok": False, "error": "越界访问"}), 400
    if not p.is_file():
        return jsonify({"ok": False, "error": "照片不存在：%s" % rel}), 404
    return send_file(str(p), mimetype="image/png")


@bp.get("/api/process/diagnostics")
def api_diagnostics():
    """"这张为什么误差高"：超过 DIAG_OVER_PX（0.5 px）的都列出来，但只给误差最大的前
    DIAG_DETAIL_LIMIT 张读 5MP 原图算指标（每张 ~0.38 s）；其余只带文件名与误差，用 omitted 标出。"""
    try:
        src, sdir = _resolve_source((request.args.get("session") or "").strip(),
                                    (request.args.get("result_path") or "").strip())
        cal = json.loads(src.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        return jsonify({"ok": False, "error": str(e)})
    items = diagnose_frames(cal.get("frames") or [], sdir, cal, detail_limit=DIAG_DETAIL_LIMIT)
    omitted = sum(1 for it in items if it.get("omitted"))
    return jsonify({"ok": True, "items": items, "over_px": DIAG_OVER_PX,
                    # 超标总数没缩水；detail_limit 是"这次只细算了前几张"的上限，
                    # omitted_over 是"另有多少张只标了误差没细算"——页面照着提示，别自己再抄一份数。
                    "over_count": len(items), "detail_limit": DIAG_DETAIL_LIMIT,
                    "omitted_over": omitted,
                    "thresholds": {"tilt_deg": DIAG_TILT_DEG, "covmin": DIAG_COVMIN,
                                   "border_px": DIAG_BORDER_PX, "area_frac": DIAG_AREA}})


@bp.get("/api/process/pair_candidates")
def api_pair_candidates():
    """哪些会话能当"配对照片来源"：两侧都拍了，而且没标定的那一侧现检出角点的概率还说得过去。

    只做目录检查 + 每侧探 2 张（有缓存，重复点很快）；真正检测放到合成那一步。
    """
    out = []
    if not DATA_ROOT.is_dir():
        return jsonify({"ok": True, "sessions": []})
    for d in sorted(DATA_ROOT.iterdir(), key=lambda p: p.name, reverse=True):
        if not d.is_dir():
            continue
        has = {s: bool(_raw_dir(d, s)) for s in ("L", "R")}
        if not (has["L"] and has["R"]):
            continue
        cal = {}
        try:
            cal = json.loads((d / "calib" / "calibration.json").read_text(encoding="utf-8"))
        except Exception:
            cal = {}
        mono = cal.get("mono") or {}
        sides = [s for s in ("L", "R") if s in mono]
        out.append({"name": d.name, "has_L": has["L"], "has_R": has["R"],
                    "calibrated_sides": sides,
                    "missing_side": ("R" if sides == ["L"] else ("L" if sides == ["R"] else None))})
    return jsonify({"ok": True, "sessions": out})


@bp.post("/api/process/stereo-from-mono")
def api_stereo_from_mono():
    """借两次单目的内参，在"同一次快门拍了左右"的会话照片上解双目外参（CALIB_FIX_INTRINSIC）。

    ★ D42（2026-12-16）：只借内参 K、D；左右角点一律在配对会话现场重检，
      绝不搬别的会话存下的角点（别的照片/板姿态 → RMS 130 px）。板规格不一致直接报错。
    """
    from datetime import datetime
    body = request.get_json(silent=True) or {}
    try:
        dL = _session_dir((body.get("left_session") or "").strip())
        dR = _session_dir((body.get("right_session") or "").strip())
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)})
    if dL == dR:
        return jsonify({"ok": False, "error": "左右是同一个会话（%s），请选两个不同的会话" % dL.name})
    try:
        calL = json.loads((dL / "calib" / "calibration.json").read_text(encoding="utf-8"))
        calR = json.loads((dR / "calib" / "calibration.json").read_text(encoding="utf-8"))
    except Exception as e:
        return jsonify({"ok": False, "error": "有一边的结果文件读不出来（先各自标定过才有参数）：%s" % e})
    if "L" not in (calL.get("mono") or {}):
        return jsonify({"ok": False, "error": "左边这个会话（%s）的单目结果里没有左目 L，选错了？" % dL.name})
    if "R" not in (calR.get("mono") or {}):
        return jsonify({"ok": False, "error": "右边这个会话（%s）的单目结果里没有右目 R，选错了？" % dR.name})

    bL, bR = calL.get("board") or {}, calR.get("board") or {}
    specL = (bL.get("cols"), bL.get("rows"), round(float(bL.get("square_mm") or 0), 4))
    specR = (bR.get("cols"), bR.get("rows"), round(float(bR.get("square_mm") or 0), 4))
    if None in specL or None in specR or specL != specR:
        return jsonify({"ok": False, "error": "两边棋盘格规格不一样，不能直接算双目：左 %s×%s @ %s mm，右 %s×%s @ %s mm。"
                                             "必须是同一块板，请先确认参数。"
                                             % (specL[0], specL[1], specL[2], specR[0], specR[1], specR[2])})
    sizeL = tuple(calL.get("image_size") or (0, 0))
    sizeR = tuple(calR.get("image_size") or (0, 0))
    if sizeL != sizeR:
        return jsonify({"ok": False, "error": "两边照片尺寸不一样：左 %dx%d，右 %dx%d。双目要求同一画幅。"
                                             % (sizeL[0], sizeL[1], sizeR[0], sizeR[1])})

    # ---- 配对照片用哪个会话：两侧都有照片的才算 ----
    forced = (body.get("pair_session") or "").strip()
    cands, notes = [], []
    for d in ([_session_dir(forced)] if forced else [dR, dL]):
        if any(d == x for x in cands):
            continue
        if _raw_dir(d, "L") and _raw_dir(d, "R"):
            cands.append(d)
        else:
            notes.append("%s 只拍了一侧照片，配不了对" % d.name)
    if not cands:
        return jsonify({"ok": False, "error": "没有能配对的会话：双目需要「同一瞬间拍了左右两侧」的照片。"
                                            + ("；".join(notes) or "")
                                            + "。请在同一个会话里两侧都拍，或直接用「开始标定」选「两侧都标 + 双目」。"})

    pattern = (specL[0], specL[1])
    # 用户要求：配对会话两侧的照片全部参加（不传 max_detect 或传 0 = 全部；以前默认只抽 16 对）
    max_detect = int(body.get("max_detect") or 0)
    mod = _cli_module()
    objp = mod.board_object_points(specL[0], specL[1], specL[2])
    mL, mR = calL["mono"]["L"], calR["mono"]["R"]
    KL, KR = _K_of(mL), _K_of(mR)
    DL = np.array(mL["dist"], float).reshape(1, -1)
    DR = np.array(mR["dist"], float).reshape(1, -1)

    # 每个候选都真解一次，取 RMS 最小的那份。RMS 小 = "两侧同一瞬间拍的"这个前提站得住；
    # 配错的（照片不是同一次快门）会解出几十上百像素的 RMS，那时候宁可换候选或报错，也不给假基线。
    # D42：两侧角点一律从配对会话现场重检 —— 只借内参，不借角点。
    from side_map import swapped_for_calib
    best, notes2 = None, []
    for d in cands:
        det = {}
        sw = swapped_for_calib(d, mL.get("camera_index"))
        for side in ("L", "R"):
            folder = _raw_dir(d, ("R" if sw else "L") if side == "L" else ("L" if sw else "R"))
            # 先探 3 张：这一侧基本检不出角点就先跳过，别为它白等一分钟（结果进缓存，后面还会复用）
            probe, _, _ = _detect_on(folder, pattern, 3)
            if len(probe) < 2:
                notes2.append("%s：%s 侧探 3 张只检出 %d 张，这一侧多半虚焦/没对准，先跳过"
                              % (d.name, side, len(probe)))
                break
            got, total, used = _detect_on(folder, pattern, max_detect)
            det[side] = dict(got)
            if len(got) < 3:
                notes2.append("%s：%s 侧现场只检出 %d/%d 张，太少，先跳过" % (d.name, side, len(got), used))
                break
        if len(det) != 2:
            continue
        keys = sorted([k for k in det["L"] if k in det["R"]])
        if len(keys) < 3:
            notes2.append("%s：两侧现场检测后能配对 %d 对（太少）" % (d.name, len(keys)))
            continue
        objs = [objp for _ in keys]
        imgL = [det["L"][k][0] for k in keys]
        imgR = [det["R"][k][0] for k in keys]
        try:
            s_rms, _, _, _, _, R, T, _, _ = cv2.stereoCalibrate(
                objs, imgL, imgR, KL, DL, KR, DR, sizeL,
                flags=cv2.CALIB_FIX_INTRINSIC,
                criteria=(cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 200, 1e-9))
        except cv2.error as e:
            notes2.append("%s：双目求解失败（%s）" % (d.name, str(e).strip().splitlines()[-1]))
            continue
        T = np.asarray(T).reshape(3)
        R = np.asarray(R)
        rms = float(s_rms)
        cand = {"d": d, "keys": keys, "det": det, "R": R, "T": T, "rms": rms, "sw": sw,
                "baseline": float(np.linalg.norm(T)),
                "per_pair": _pair_errors(keys, objs, imgL, imgR, KL, DL, KR, DR, R, T),
                "note": "%s：左右两侧均现场重检角点，配对 %d 对，双目 RMS %.3f px"
                        % (d.name, len(keys), rms)}
        if best is None or rms < best["rms"]:
            best = cand
        if rms <= MAX_STEREO_RMS:
            break
    if best is None:
        return jsonify({"ok": False, "error": "没有能配上的照片：\n" + "\n".join(notes2 + notes)})
    if best["rms"] > MAX_STEREO_RMS:
        return jsonify({"ok": False, "error": "解不出合理的双目（最好一次 RMS %.2f px，正常应 ≤ %.1f px）："
                                             "角点已现场重检、只借内参；仍超阈值查配对同时性/板子相机是否动过/"
                                             "内参画幅镜头是否一致。\n%s"
                                             % (best["rms"], MAX_STEREO_RMS, "\n".join(notes2 + notes))})
    chosen, keys, det, sw = best["d"], best["keys"], best["det"], best["sw"]
    R, T, s_rms = best["R"], best["T"], best["rms"]
    baseline, per_pair, probe_note = best["baseline"], best["per_pair"], best["note"]

    # D42b：帧误差须与直接双目同口径 —— 逐图 solvePnP 误差（~0.1px），不是经 R,T 传递的 stereo 误差。
    info = {}
    for side, K, D in (("L", KL, DL), ("R", KR, DR)):
        for k in keys:
            pts = det[side][k][0]
            try:
                _, rv, tv = cv2.solvePnP(objp, pts, K, D, flags=cv2.SOLVEPNP_ITERATIVE)
                proj, _ = cv2.projectPoints(objp, rv, tv, K, D)
                info[(side, k)] = (float(np.linalg.norm(proj.reshape(-1, 2) - pts.reshape(-1, 2), axis=1).mean()),
                                   {"rvec": rv.reshape(-1).tolist(), "tvec": tv.reshape(-1).tolist()})
            except cv2.error:
                info[(side, k)] = (None, None)
    frames = []
    for side in ("L", "R"):
        for k in keys:
            corners, rel = det[side][k]
            err, pose = info[(side, k)]
            frames.append({"file": rel, "frame_key": os.path.splitext(os.path.basename(rel))[0],
                           "pair_key": k, "side": side,
                           "camera_index": (mL if side == "L" else mR).get("camera_index"),
                           "pair_seq": _cli_module().frame_seq(k), "used": True,
                           "detector": "现场检测", "pose": pose, "reproj_err_px": err,
                           "corners": corners.tolist(), "session": chosen.name})
    frames.sort(key=lambda fr: (fr["side"], fr.get("pair_seq") or 0))

    payload = {
        "schema": getattr(mod, "SCHEMA", "dic-calibration/2"),
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": {
            "session": str(chosen), "left_session": dL.name, "right_session": dR.name,
            "left_dir": str(_raw_dir(chosen, "R" if sw else "L") or ""), "right_dir": str(_raw_dir(chosen, "L" if sw else "R") or ""),
            "swapped_lr": bool(sw),
            "excluded": [], "pairing": "按 pair_key 配对（左右角点均在 %s 现场重检；只借两次单目内参）" % chosen.name,
            "side_mode": "stereo",
            "camera_index": {"L": mL.get("camera_index"), "R": mR.get("camera_index")},
        },
        "board": {"cols": specL[0], "rows": specL[1], "square_mm": float(specL[2]),
                  "outer_mm": [round((specL[0] + 1) * float(specL[2]), 3),
                               round((specL[1] + 1) * float(specL[2]), 3)],
                  "source": "from-mono",
                  "given": {"cols": specL[0], "rows": specL[1], "square_mm": float(specL[2]),
                            "how": "沿用左目会话 %s 的棋盘格参数（与右目 %s 一致）" % (dL.name, dR.name),
                            "note": body.get("note") or "界面：左右两次单目合成双目"}},
        "image_size": list(sizeL),
        "world_frame": {
            "board": "原点=第 1 个内角点（左上）；X 沿列方向（向右）、Y 沿行方向（向下）、Z 垂直板面向外；单位 mm",
            "camera": "双目坐标系以左相机光心为原点，X 向右、Y 向下、Z 指向景物（OpenCV 约定）；单位 mm",
            "stereo_extrinsics": "X_right = R @ X_left + T；基线 = ||T||",
        },
        "mono": {"L": mL, "R": mR},
        "stereo": {"R": R.tolist(), "T_mm": T.tolist(), "baseline_mm": baseline,
                   "rms_px": float(s_rms),
                   "rel_rotation_deg": float(np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1)))),
                   "used_pairs": keys, "per_pair_err_px": per_pair},
        "frames": frames,
        "quality": {"side_mode": "stereo", "used_frames": len(frames), "used_pairs": len(keys),
                    "intrinsics_from": {"L": dL.name, "R": dR.name}, "pairs_from": chosen.name,
                    "corners_from": chosen.name, "corners_reused": False, "swapped_lr": bool(sw)},
    }
    out = OUT_BASE / ("双目-%s-%s-%s" % (dL.name, dR.name, datetime.now().strftime("%Y%m%d-%H%M%S")))
    out.mkdir(parents=True, exist_ok=True)
    (out / "calibration.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return jsonify({"ok": True, "out": str(out), "result_path": str(out / "calibration.json"),
                    "result": payload, "pairs": len(keys),
                    "baseline_mm": baseline, "rms_px": float(s_rms),
                    "per_pair_err_px": per_pair, "pair_session": chosen.name,
                    "pair_view": _pair_view(payload),
                    "log": "左目内参 %s（%d 张）｜右目内参 %s（%d 张）\n%s\n配对 %d 对｜基线 %.3f mm｜双目 RMS %.4f px"
                           % (dL.name, len(calL.get("frames") or []), dR.name, len(calR.get("frames") or []),
                              probe_note, len(keys), baseline, float(s_rms))})


# ---- 标定：直接在同一个 Python 进程里跑（不再另起子进程）----
import contextlib
import importlib.util
import io
import threading

_RUN_LOCK = threading.Lock()          # 同一时刻只允许一个标定在跑
_CLI_MOD = None


def _cli_module():
    """把 标定/calib_cli.py 当模块加载进来（只加载一次）。"""
    global _CLI_MOD
    if _CLI_MOD is not None:
        return _CLI_MOD
    if not CALIB_CLI.is_file():
        raise FileNotFoundError("找不到标定程序：%s" % CALIB_CLI)
    spec = importlib.util.spec_from_file_location("calib_cli_embedded", str(CALIB_CLI))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["calib_cli_embedded"] = mod
    sys.path.insert(0, str(CALIB_CLI.parent))    # calib_cli 内部会 import 同目录的模块
    spec.loader.exec_module(mod)
    _CLI_MOD = mod
    return mod


def run_calibration(argv):
    """在进程内跑一次标定，返回 (是否成功, 日志文本)。

    注意：calib_cli.main() 失败时用 sys.exit("...") 抛 SystemExit，
    这里必须接住，否则 Flask 的请求线程会直接断掉。
    """
    with _RUN_LOCK:
        buf = io.StringIO()
        old_argv = sys.argv
        sys.argv = ["calib_cli"] + list(argv)
        ok = False
        try:
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                code = _cli_module().main()
            ok = (code == 0)
        except SystemExit as e:
            ok = (e.code == 0)
            if isinstance(e.code, str):
                buf.write("\n" + e.code)
        except Exception as e:                      # 任何异常都要变成页面上的一行字
            buf.write("\n[异常] %s: %s" % (type(e).__name__, e))
            ok = False
        finally:
            sys.argv = old_argv
        return ok, buf.getvalue()


@bp.get("/api/process/engine")
def api_engine():
    """前端用它显示"标定跑在哪个进程/哪个解释器"，确认是同一套 Python。"""
    try:
        mod = _cli_module()
        return jsonify({"ok": True, "inprocess": True, "schema": getattr(mod, "SCHEMA", None),
                        "page_api": PAGE_API,      # 处理页接口版本：老进程没有这个字段 → 前端提示"重启采集台"
                        "cli": str(CALIB_CLI), "python": sys.version.split()[0],
                        "executable": sys.executable})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


def _board_params(body):
    """从请求里取棋盘格三件套：返回 (列, 行, 边长, 错误)。

    缺一个、不是数、不是整数、小于等于 0 —— 一律给明确错误返回，**不拿默认值往下跑**：
    页面输入框沿用的 11/8/6 一旦被当成真参数，用户会得到一次"必然 0 内角点"的失败。
    """
    raw = [body.get("cols"), body.get("rows"), body.get("square")]
    if any(v is None or (isinstance(v, str) and not v.strip()) for v in raw):
        return None, None, None, "棋盘格参数没给全：列 / 行 / 边长(mm) 三个都得填"
    try:
        cf, rf, sq = float(raw[0]), float(raw[1]), float(raw[2])
    except (TypeError, ValueError):
        return None, None, None, "棋盘格参数不是数字：列 %r / 行 %r / 边长 %r" % tuple(raw)
    if cf != int(cf) or rf != int(rf):
        return None, None, None, "棋盘格列/行要整数（收到 %r × %r）" % (raw[0], raw[1])
    cols, rows = int(cf), int(rf)
    if cols < 2 or rows < 2:
        return None, None, None, "棋盘格列/行至少各 2 个内角点（收到 %d × %d）" % (cols, rows)
    if not (sq > 0) or sq != sq or sq == float("inf"):
        return None, None, None, "棋盘格边长要大于 0 mm（收到 %r）" % (raw[2],)
    return cols, rows, sq, None


def _board_hint(d: Path):
    """这个会话自己记着的板参数（口径与卡片同一处，别在这里再抄一遍谁优先）。

    记过返回 {"cols","rows","square_mm"}，没记过返回 None —— 用它把"该填什么"直接说给用户。
    """
    b = _session_card(d).get("board") or {}
    try:
        return {"cols": int(round(float(b["cols"]))), "rows": int(round(float(b["rows"]))),
                "square_mm": float(b["square_mm"])}
    except (KeyError, TypeError, ValueError):
        return None


def _board_mismatch(d: Path, cols: int, rows: int, square: float):
    """填的和会话记的不一致时，说清楚会怎么错（角点检不到 / 尺寸算错，是两种不同的错）。"""
    hint = _board_hint(d)
    if not hint:
        return None
    bad_cells = hint["cols"] != cols or hint["rows"] != rows
    bad_square = abs(hint["square_mm"] - square) >= 1e-6
    if not (bad_cells or bad_square):
        return None
    why = []
    if bad_cells:
        why.append("列/行对不上会直接检不到内角点")
    if bad_square:
        why.append("边长对不上，角点照样能检出，但标出来的尺寸会跟着错")
    return ("你填的 %d×%d @ %g mm 和这个会话记的 %d×%d @ %g mm 不一致（%s）"
            % (cols, rows, square, hint["cols"], hint["rows"], hint["square_mm"], "；".join(why)))


def _fail_conclusion(log):
    """从标定日志里揪出最后一条结论行（[失败] / [异常] 开头）；没有就返回 None。

    calib_cli 每次失败都会 sys.exit("[失败] …")，那句才是用户真正要看的；
    页面把日志折叠起来的时候，这句话必须直接出现在 error 里，否则只剩一句泛泛的"没通过"。
    """
    hit = None
    for raw in (log or "").splitlines():
        line = raw.strip()
        if line.startswith("[失败]") or line.startswith("[异常]"):
            hit = line
    if not hit:
        return None
    for tag in ("[失败]", "[异常]"):
        if hit.startswith(tag):
            hit = hit[len(tag):].strip()
    return hit or None


@bp.post("/api/process/calibrate")
def api_calibrate():
    body = request.get_json(silent=True) or {}
    try:
        d = _session_dir(body.get("session", ""))
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)})
    cols, rows, square, err = _board_params(body)
    if err:                                    # 缺参数就当场说清楚，绝不带着默认值往下跑
        hint = _board_hint(d)
        if hint:
            err += "；这个会话记的是 %d×%d @ %g mm，按它填" % (hint["cols"], hint["rows"], hint["square_mm"])
        else:
            err += "；这个会话没有记录棋盘格参数，只能手工填"
        return jsonify({"ok": False, "error": err, "reason": err,
                        "board": hint, "board_warning": None})
    side = body.get("side") or "auto"
    if not CALIB_CLI.is_file():
        return jsonify({"ok": False, "error": "找不到标定程序：%s" % CALIB_CLI})
    board_warning = _board_mismatch(d, cols, rows, square)
    # 之前人工剔除的照片要继续剔掉：界面「开始标定」不能把已经删掉的废片又放回来
    old_cal, _e = _load_json(d / "calib" / "calibration.json")
    keep_ex = _excluded_pair_keys(old_cal or {})
    argv = ["--session", str(d), "--cols", str(cols), "--rows", str(rows),
            "--square", str(square), "--side", side,
            "--board-note", body.get("note") or "界面手工输入"]
    if keep_ex:
        argv += ["--exclude", ",".join(keep_ex)]
    ok, log = run_calibration(argv)
    if ok:                                     # 成功路径的字段一个不少（ok/error/log），只往后加
        return jsonify({"ok": True, "error": None, "log": log,
                        "reason": None, "board_warning": board_warning})
    # 失败：把 calib_cli 那句真结论端上来，别让页面只剩一句"没通过"
    reason = _fail_conclusion(log) or "标定没通过（看下面的日志最后几行）"
    error = "标定没通过：%s" % reason
    if board_warning and reason != board_warning:
        error += "；另外：%s" % board_warning
    return jsonify({"ok": False, "error": error, "log": log,
                    "reason": reason, "board_warning": board_warning})
