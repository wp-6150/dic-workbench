# -*- coding: utf-8 -*-
"""采集会话的用途（标定 / 轨迹追踪 / 挠度测定 / 其他）—— 界面按用途标注会话名的唯一出处。

用途从哪来（按优先级）：
  1. 拍照时在「这组照片用于什么实验？」对话框里选的 —— 写进会话自己的 session.json（purpose 字段）
  2. 没选过的老会话，按绑定文件 / 会话目录里的文件推断（只读，不改磁盘上的任何东西）

名字带【用途】前缀只是显示（卡片、下拉框），接口的 key（目录名）原样保留，
固定配对、标定来源、产物引用都不会被改名打断。
"""
from __future__ import annotations

import json
from pathlib import Path

import rt_paths

KEYS = ("bridge", "traj", "calib", "other")
LABELS = {"bridge": "挠度测定", "traj": "轨迹追踪", "calib": "标定", "other": "未标注"}
_ORDER = {k: i for i, k in enumerate(KEYS)}

#: 拍照页「这组照片用于什么实验？」的选项 —— 页面（/api/purpose_choices）与后端校验共用这一份。
#: (key, 标签, 一句大白话说明)
CHOICES = (
    ("calib", "双目标定", "求两台相机的基线（轨迹追踪、挠度对比都要用）"),
    ("calib", "单目标定", "求一台相机的内参（焦距、畸变）"),
    ("traj", "轨迹追踪", "测某个点的运动轨迹或位移"),
    ("bridge", "挠度测定", "实验五：把相机算出的挠度跟百分表读数对比"),
    ("other", "其他", "试拍、练习，或还没想好"),
)
_RULES = {lab: key for key, lab, _d in CHOICES}


def normalize(purpose):
    """把前端/接口传来的用途规整成 {key, label, note}；不合法返回 None（老会话没有这项）。"""
    if not isinstance(purpose, dict):
        return None
    key = str(purpose.get("key") or "").strip()
    lab = str(purpose.get("label") or "").strip()
    if key not in KEYS:
        return None
    if _RULES.get(lab) != key:
        lab = "其他" if key == "other" else LABELS[key]
    note = str(purpose.get("note") or "").strip()[:120]
    return {"key": key, "label": lab, "note": note}


def _data_file(name):
    return Path(rt_paths.APP_ROOT) / "data" / name


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


_cache = {"stamp": None, "map": {}}


def _index():
    """扫绑定文件，得到 {会话名: 用途 key}；文件没改就复用上次结果。"""
    files = [_data_file("bridge_truth_binding.json"), _data_file("traj_gauge_binding.json"),
             _data_file("traj_gauge_manual.json")]
    stamp = []
    for p in files:
        try:
            stamp.append((str(p), p.stat().st_mtime_ns))
        except OSError:
            stamp.append((str(p), 0))
    stamp = tuple(stamp)
    if _cache["stamp"] == stamp:
        return _cache["map"]
    found = {}

    def put(name, key):
        name = str(name or "").strip()
        if not name:
            return
        if key == "calib" and found.get(name) in ("bridge", "traj"):
            return                                  # 已定为试验用途的，不再降成标定
        if name not in found or _ORDER[key] < _ORDER[found[name]]:
            found[name] = key

    br = _read(files[0]) or {}
    for blk in (br.get("blocks") if isinstance(br, dict) else None) or []:
        for sid in ((blk or {}).get("sessions") or {}):
            put(sid, "bridge")

    tg = _read(files[1]) or {}
    if isinstance(tg, dict):
        for sid in tg.get("sessions") or {}:
            put(sid, "traj")
        put(tg.get("calib_session"), "calib")
        for ent in (tg.get("sessions") or {}).values():
            cal = (ent or {}).get("calib") if isinstance(ent, dict) else None
            if isinstance(cal, dict):
                for k in ("left_session", "right_session", "pair_session"):
                    put(cal.get(k), "calib")

    tm = _read(files[2]) or {}
    if isinstance(tm, dict):
        for sid in tm.get("sessions") or {}:
            put(sid, "traj")

    _cache["stamp"] = stamp
    _cache["map"] = found
    return found


def _session_dir(name, root=None):
    base = Path(root) if root is not None else Path(rt_paths.DATA_RUNS)
    return base / str(name or "")


def explicit(d):
    """会话自己 session.json 里记下的用途（拍照时选的）；没有/不合法返回 None。"""
    sj = _read(Path(d) / "session.json")
    if not isinstance(sj, dict):
        return None
    return normalize(sj.get("purpose"))


def _inferred(name, d):
    hit = _index().get(name)
    if hit:
        return hit
    if (d / "truth.json").is_file() or (d / "plan.json").is_file():
        return "traj"
    if (d / "calib" / "calibration.json").is_file():
        return "calib"
    return "other"


def detail(session, root=None):
    """→ (用途 key, 给人看的标签)。拍照时选的优先；老会话按绑定/文件推断。"""
    name = str(session or "")
    d = _session_dir(name, root)
    p = explicit(d)
    if p:
        return p["key"], p["label"]
    key = _inferred(name, d)
    return key, LABELS[key]


def purpose_of(session, root=None):
    """单个会话的用途 key（bridge / traj / calib / other）。"""
    return detail(session, root)[0]


def annotate(card, root=None):
    """给会话卡片/条目补上 purpose、purpose_label，并让 name_display 以「【用途】」打头。

    条目用 name（采集台）或 id（实验五）指代会话都认；原名另存在 base_name 里备查。
    """
    if not isinstance(card, dict):
        return card
    name = str(card.get("name") or card.get("id") or "")
    key, label = detail(name, root=root)
    card["purpose"] = key
    card["purpose_label"] = label
    base = str(card.get("name_display") or name)
    card["base_name"] = base
    prefix = "【%s】" % label
    card["name_display"] = base if base.startswith(prefix) else prefix + base
    return card


def sort_key(card):
    """列表排序用：本页关心的用途靠前（调用方给出顺序），同用途按原名从新到旧。"""
    return _ORDER.get((card or {}).get("purpose"), len(KEYS))
