# -*- coding: utf-8 -*-
"""四个双目会话按时间顺序分配给其他双目采集会话；拍照页开始会话时可以单独指定内参/外参来源。

静态分配表在 data/stereo_assignments.json；会话级覆盖写在 <会话>/session.json 的 calib_choice：
{"left_intr": "20261216Tzuo", "right_intr": "20261216Tyou", "extr_from": "20261224T1710shuang" 或 ""}
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _path():
    env = os.environ.get("DIC_DATA_ROOT")
    if env:
        p = Path(env) / "stereo_assignments.json"
        if p.is_file():
            return p
    return ROOT / "data" / "stereo_assignments.json"


def _runs_root():
    env = os.environ.get("DIC_RUNS_ROOT")
    return Path(env) if env else ROOT / "数据" / "runs"


def load():
    try:
        j = json.loads(_path().read_text(encoding="utf-8"))
        return j if isinstance(j, dict) else {}
    except Exception:
        return {}


def choice_for(session_id):
    p = _runs_root() / str(session_id or "").strip() / "session.json"
    try:
        sj = json.loads(p.read_text(encoding="utf-8"))
        c = sj.get("calib_choice")
        if isinstance(c, dict):
            return {"left_intr": str(c.get("left_intr") or ""), "right_intr": str(c.get("right_intr") or ""),
                    "extr_from": str(c.get("extr_from") or "")}
    except Exception:
        pass
    return {}


def choices_all():
    out = {}
    root = _runs_root()
    if root.is_dir():
        for d in root.iterdir():
            if d.is_dir():
                c = choice_for(d.name)
                if c:
                    out[d.name] = c
    return out


def assigned_for(session_id):
    c = choice_for(session_id)
    if c.get("extr_from"):
        return c["extr_from"]
    m = load().get("assignments") or {}
    return str(m.get(str(session_id or "").strip()) or "")


def effective_assignments():
    base = dict(load().get("assignments") or {})
    for sid, c in choices_all().items():
        if c.get("extr_from"):
            base[sid] = c["extr_from"]
    return base


def source_info(name):
    """某场双目会话的标定摘要（基线/转角/左右内参来源）；没有标定文件返回 None。"""
    nm = str(name or "").strip()
    if not nm:
        return None
    try:
        cal = json.loads((_runs_root() / nm / "calib" / "calibration.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    st = cal.get("stereo") if isinstance(cal.get("stereo"), dict) else {}
    q = cal.get("quality") if isinstance(cal.get("quality"), dict) else {}
    intr = q.get("intrinsics_from") if isinstance(q.get("intrinsics_from"), dict) else {}
    return {"name": nm, "baseline_mm": st.get("baseline_mm"), "rel_rotation_deg": st.get("rel_rotation_deg"),
            "rms_px": st.get("rms_px"), "intr_l": str(intr.get("L") or ""), "intr_r": str(intr.get("R") or "")}


def session_card(session_id):
    ch = choice_for(session_id)
    asg = assigned_for(session_id)
    info = source_info(asg) if asg else None
    return {"calib_choice": ch or None, "stereo_assigned": asg, "stereo_source_info": info,
            "effective_intr_l": str(ch.get("left_intr") or (info or {}).get("intr_l") or ""),
            "effective_intr_r": str(ch.get("right_intr") or (info or {}).get("intr_r") or "")}
