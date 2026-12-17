# -*- coding: utf-8 -*-
"""会话级「理论轨迹」plan.json：平板追踪板 5 位置闭环的名义位移。

文件放在会话目录（与 session.json 同级），例：
  {"schema":"dic-traj-plan/1","kind":"tablet-track-loop","cols":7,"rows":4,"square_mm":18.0,
   "positions_px":[243,436,628,821,1013],"positions_mm":[0,14.296296,...],
   "sequence":[0,1,2,3,4,3,2,1,0],"closed_loop":true}
sequence[i] 是第 i 帧的屏幕位置号（0 起）；同位置差 = 名义步距。theory 只描述「两帧之间平移多少毫米」，
不依赖相机坐标系，所以每个角点的理论值都等于 |positions_mm[seq[i]] − positions_mm[seq[i-1]]|。

没有 plan.json 的会话（合成测试/普通采集）不受影响：接口里不出现 plan 字段，页面只画实测不画理论。
"""
from __future__ import annotations

import json
from pathlib import Path

PLAN_NAME = "plan.json"
SCHEMA = "dic-traj-plan/1"


def _num_list(v, n=None):
    if not isinstance(v, (list, tuple)):
        return None
    try:
        a = [float(x) for x in v]
    except (TypeError, ValueError):
        return None
    if n is not None and len(a) != n:
        return None
    if any(x != x or x in (float("inf"), float("-inf")) for x in a):
        return None
    return a


def read_plan(session_dir):
    """返回 (plan, error)。没有 plan.json → (None, None)；有但读不出来/格式不对 → (None, 中文原因)。"""
    p = Path(session_dir) / PLAN_NAME
    if not p.is_file():
        return None, None
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        return None, "plan.json 读不出来：%s" % e
    if not isinstance(j, dict):
        return None, "plan.json 不是 JSON 对象"
    seq = j.get("sequence")
    if not isinstance(seq, list) or not seq:
        return None, "plan.json 缺 sequence（逐帧位置号）"
    try:
        seq = [int(x) for x in seq]
    except (TypeError, ValueError):
        return None, "plan.json 的 sequence 不是整数数组"
    px = _num_list(j.get("positions_px"))
    mm = _num_list(j.get("positions_mm"))
    npos = max(seq) + 1 if seq else 0
    if not mm and px:
        sq_mm = float(j.get("square_mm") or 0)
        sq_px = float(j.get("square_px") or 0)
        if not (sq_mm > 0 and sq_px > 0):
            return None, "plan.json 只有 positions_px，缺 square_mm / square_px 算不出毫米"
        mm = [(x - px[0]) * sq_mm / sq_px for x in px]
    if not mm or len(mm) < npos or min(seq) < 0:
        return None, "plan.json 的 positions_mm 与 sequence 对不上（位置号超出范围）"
    plan = {
        "schema": str(j.get("schema") or ""),
        "kind": str(j.get("kind") or "custom"),
        "source": str(j.get("source") or ""),
        "cols": j.get("cols"), "rows": j.get("rows"),
        "square_mm": float(j["square_mm"]) if j.get("square_mm") not in (None, "") else None,
        "positions_px": px, "positions_mm": [round(x, 6) for x in mm],
        "sequence": seq, "closed_loop": bool(j.get("closed_loop")),
        "note": str(j.get("note") or ""),
    }
    if plan["square_mm"] is None:
        plan["square_mm"] = float(j.get("square_mm") or 0) or None
    return plan, None


def _mismatch(plan, cols, rows, square_mm, n_frames=None):
    """plan 与本次追踪的参数是否对得上；对得上返回 None，否则返回中文原因。"""
    if plan.get("cols") not in (None, "") and int(plan["cols"]) != int(cols):
        return "plan.json 的列数 %s 与本次追踪 %s 不一致" % (plan["cols"], cols)
    if plan.get("rows") not in (None, "") and int(plan["rows"]) != int(rows):
        return "plan.json 的行数 %s 与本次追踪 %s 不一致" % (plan["rows"], rows)
    if plan.get("square_mm") and abs(float(plan["square_mm"]) - float(square_mm)) > 1e-6:
        return "plan.json 的方格 %s mm 与本次追踪 %s mm 不一致" % (plan["square_mm"], square_mm)
    if n_frames is not None and len(plan.get("sequence") or []) != int(n_frames):
        return "plan.json 的 sequence 有 %d 帧，本次会话有 %d 帧" % (
            len(plan.get("sequence") or []), n_frames)
    return None


def for_options(session_dir):
    """给 /api/traj/options 用：没有 plan 返回 None；有则给摘要（不含长 note）。"""
    plan, err = read_plan(session_dir)
    if err:
        return {"available": False, "error": err}
    if plan is None:
        return None
    out = dict(plan)
    out["available"] = True
    out["n_frames"] = len(plan["sequence"])
    return out


def attach(res, session_dir):
    """把已校验的 plan 挂到 /api/traj/run 的结果上。失败给 available=False + 原因，不拖垮追踪。"""
    plan, err = read_plan(session_dir)
    if err:
        res["plan"] = {"available": False, "error": err}
        return
    if plan is None:
        return
    why = _mismatch(plan, res.get("cols"), res.get("rows"), res.get("square_mm"), res.get("n_frames"))
    if why:
        res["plan"] = {"available": False, "error": why}
        return
    out = dict(plan)
    out["available"] = True
    res["plan"] = out
