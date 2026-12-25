# -*- coding: utf-8 -*-
"""实验五 · 真值与照片的固定配对（把 Excel 真值按会话列 + 现存照片的先后顺序钉到每一张照片上）。

存盘位置：<可写数据目录>/data/bridge_truth_binding.json（paths.DATA，打包成 exe 后跟着 exe 走）。
结构：{ok, source, generated_at, note, blocks:[{label, cols, rows, square_mm, sessions:{会话名: {
        count_ok, n_pairs, n_values, missing_numbers, pairs, values, phases, seq, types,
        bindings:[{no(1 基), pair, phase, type, seq, dial}]}}}]}

· 页面打开时 GET /api/bridge/truth_binding 读它，选到某个会话就按 bindings 自动把表读数/阶段/标靶规格填好；
· 导入一份新 Excel 后 POST /api/bridge/truth_binding 用同一套规则重建并覆盖它（真值 ↔ 照片从此固定）；
· 照片编号跳号（删过重复照片）不影响：pairs 取该会话现存照片的真实文件名，按先后顺序一一对应。
命令行重建：.venv/Scripts/python.exe scripts/bind_bridge_truth.py"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import paths

FILENAME = "bridge_truth_binding.json"
MAX_BINDINGS_PER_SESSION = 80      # 一次会话最多绑多少级（防止异常表）


def binding_path():
    return Path(paths.DATA) / FILENAME


def _pairs_by_session():
    """runs 目录里每次会话现存的成对照片名（与 /api/bridge/sessions 同一把尺子：cli.build_pairs）。"""
    import bridge_core as bc
    tc, _ts = bc._modules()
    cli = tc._cli()
    root = bc.runs_root()
    out = {}
    if not root.is_dir():
        return out
    for d in sorted(root.iterdir(), key=lambda p: p.name):
        ld, rd = d / "raw" / "left", d / "raw" / "right"
        if not (ld.is_dir() and rd.is_dir()):
            continue
        try:
            pairs, _mode = cli.build_pairs(cli.list_images(str(ld)), cli.list_images(str(rd)), [])
        except Exception:
            pairs = []
        if pairs:
            out[d.name] = [str(k) for k, _l, _r in pairs]
    return out


def _pnum(pair):
    digits = "".join(ch for ch in str(pair) if ch.isdigit())
    try:
        return int(digits)
    except ValueError:
        return None


def _missing_numbers(pairs):
    nums = [x for x in (_pnum(p) for p in pairs) if x is not None]
    if not nums:
        return []
    have = set(nums)
    return [k for k in range(min(nums), max(nums) + 1) if k not in have]


def build_binding(blocks, source_name=""):
    """blocks = bridge_truth.parse_truth_xlsx 的 blocks；按现存照片先后顺序把每条读数钉到具体 pair 上。"""
    pairs_by = _pairs_by_session()
    out_blocks = []
    for b in blocks or []:
        if not isinstance(b, dict):
            continue
        sessions = {}
        for sid, col in (b.get("sessions") or {}).items():
            col = col if isinstance(col, dict) else {}
            pairs = list(pairs_by.get(str(sid), []))
            vals = [float(v) for v in (col.get("values") or [])][:MAX_BINDINGS_PER_SESSION]
            phases = [str(x) for x in (col.get("phases") or [])]
            types = [str(x) for x in (col.get("types") or [])]
            seq = [int(x) for x in (col.get("seq") or [])]
            n = min(len(pairs), len(vals))
            binds = []
            for i in range(n):
                binds.append({"no": i + 1, "pair": pairs[i],
                              "phase": phases[i] if i < len(phases) else "load",
                              "type": types[i] if i < len(types) else "",
                              "seq": seq[i] if i < len(seq) else None,
                              "dial": vals[i]})
            sessions[str(sid)] = {"count_ok": bool(pairs) and len(pairs) == len(vals),
                                   "n_pairs": len(pairs), "n_values": len(vals),
                                   "missing_numbers": _missing_numbers(pairs),
                                   "pairs": pairs, "values": vals, "phases": phases,
                                   "seq": seq, "types": types, "bindings": binds}
        out_blocks.append({"label": str(b.get("label") or ""), "cols": int(b.get("cols") or 0),
                           "rows": int(b.get("rows") or 0), "square_mm": float(b.get("square_mm") or 0),
                           "sessions": sessions})
    return {"ok": True, "source": str(source_name or ""),
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "note": "按 Excel 会话列 + 现存照片的先后顺序固定配对；照片编号跳号不影响",
            "blocks": out_blocks}


def save_binding(binding):
    if not isinstance(binding, dict) or not isinstance(binding.get("blocks"), list):
        raise ValueError("固定配对的内容格式不对（缺 blocks）")
    p = binding_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(binding, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(str(tmp), str(p))
    return binding


def load_binding():
    p = binding_path()
    if not p.is_file():
        return {"ok": True, "source": "", "generated_at": "", "note": "", "blocks": []}
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError("固定配对文件读不出来：%s" % exc)
    if not isinstance(j, dict) or not isinstance(j.get("blocks"), list):
        raise ValueError("固定配对文件格式不对")
    j["ok"] = True
    return j


def find_binding(binding, session_id):
    """在配对表里找某次会话：返回 {block, entry} 或 None。"""
    for b in (binding or {}).get("blocks") or []:
        ent = (b.get("sessions") or {}).get(str(session_id))
        if ent:
            return {"block": b, "entry": ent}
    return None