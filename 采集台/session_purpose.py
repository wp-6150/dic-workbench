# -*- coding: utf-8 -*-
"""采集会话的用途判定（标定 / 轨迹追踪 / 挠度测定）—— 界面按用途标注会话名的唯一出处。

只读、不改磁盘上的任何会话目录或绑定文件；名字带用途前缀只是显示（卡片、下拉框），
接口的 key（目录名）原样保留，固定配对、标定来源、产物引用都不会被改名打断。

判定依据（按优先级，先命中先得）：
  1. 挠度测定：data/bridge_truth_binding.json 的 blocks[].sessions 里有这个会话
  2. 轨迹追踪：data/traj_gauge_binding.json 的 sessions 里有它，或会话目录下有 truth.json / plan.json
  3. 标定   ：标定绑定引用的来源会话（calib_session / left_session / right_session / pair_session）
             或已标定（calib/calibration.json 存在）
  4. 未标注 ：其余
"""
from __future__ import annotations

import json
from pathlib import Path

import rt_paths

KEYS = ("bridge", "traj", "calib", "other")
LABELS = {"bridge": "挠度测定", "traj": "轨迹追踪", "calib": "标定", "other": "未标注"}
_ORDER = {k: i for i, k in enumerate(KEYS)}

_cache = {"stamp": None, "map": {}}


def _data_file(name):
    return Path(rt_paths.APP_ROOT) / "data" / name


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _index():
    """扫两份绑定文件，得到 {会话名: 用途 key}；文件没改就复用上次结果。"""
    files = [_data_file("bridge_truth_binding.json"), _data_file("traj_gauge_binding.json")]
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

    _cache["stamp"] = stamp
    _cache["map"] = found
    return found


def purpose_of(session, root=None):
    """单个会话的用途 key（bridge / traj / calib / other）。"""
    name = str(session or "")
    hit = _index().get(name)
    if hit:
        return hit
    d = Path(root) if root is not None else Path(rt_paths.DATA_RUNS)
    d = d / name
    if (d / "truth.json").is_file() or (d / "plan.json").is_file():
        return "traj"
    if (d / "calib" / "calibration.json").is_file():
        return "calib"
    return "other"


def annotate(card, root=None):
    """给会话卡片/条目补上 purpose、purpose_label，并让 name_display 以「[用途]」打头。

    条目用 name（采集台）或 id（实验五）指代会话都认；原名另存在 base_name 里备查。
    """
    if not isinstance(card, dict):
        return card
    name = str(card.get("name") or card.get("id") or "")
    key = purpose_of(name, root=root)
    card["purpose"] = key
    card["purpose_label"] = LABELS[key]
    base = str(card.get("name_display") or name)
    card["base_name"] = base
    prefix = "【%s】" % LABELS[key]
    card["name_display"] = base if base.startswith(prefix) else prefix + base
    return card


def sort_key(card):
    """列表排序用：本页关心的用途靠前（调用方给出顺序），同用途按原名从新到旧。"""
    return _ORDER.get((card or {}).get("purpose"), len(KEYS))
