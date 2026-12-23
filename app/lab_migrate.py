# -*- coding: utf-8 -*-
"""启动期兼容迁移：旧的三实验库升到四实验（角点识别 → 单目 → 双目 → 轨迹）。

只在 app_meta 没有 labs_order_v44、且库里正好是旧的三条默认实验时动手；已经迁移过就跳过。
角点实验的定义优先从只读种子 data/labs.json 读取，避免在代码里再抄一份。
"""
from __future__ import annotations

import json
import os

import db
import paths
from common import DATA, now

FLAG = "labs_order_v44"
CUSTOM_DIR = os.path.join(paths.APP_ROOT, "数据", "实验内容")


def _corner_lab() -> dict:
    for base in (paths.SEED_DATA, DATA):
        path = os.path.join(base, "labs.json")
        try:
            with open(path, encoding="utf-8") as f:
                payload = json.load(f)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue
        for item in (payload.get("labs") if isinstance(payload, dict) else []) or []:
            if isinstance(item, dict) and "角点识别" in (item.get("name") or ""):
                return item
    # 种子缺失时的最小兜底（只在新包种子里才有角点实验时才会走到这里）
    return {
        "name": "实验一：角点识别", "part": "A",
        "goal": "用一组棋盘格照片检出内角点（亚像素），得到每张照片的检出情况与角点像素坐标。",
        "method": "经典 findChessboardCorners + cornerSubPix 亚像素；识别失败时回退 SB 检测器；输出每张的检出状态、角点像素坐标与检出率。",
        "steps": [], "tags": ["lab1", "角点识别"], "status": "planned", "owner": "",
        "origin": "self",
    }


def _move_custom() -> list:
    """用户改过的报告文件跟着实验编号顺延；目标已存在时保留目标、不覆盖。"""
    moved = []
    if not os.path.isdir(CUSTOM_DIR):
        return moved
    for suffix in ("-report.html", "-summary.html"):
        for src_n, dst_n in (("lab3", "lab4"), ("lab2", "lab3"), ("lab1", "lab2")):
            src = os.path.join(CUSTOM_DIR, src_n + suffix)
            dst = os.path.join(CUSTOM_DIR, dst_n + suffix)
            if os.path.isfile(src) and not os.path.exists(dst):
                try:
                    os.replace(src, dst)
                    moved.append("%s -> %s" % (os.path.basename(src), os.path.basename(dst)))
                except OSError:
                    pass
    return moved


def ensure_four_labs() -> bool:
    if not os.path.isfile(db.DB_PATH):
        return False
    with db.tx() as conn:
        done = conn.execute("SELECT 1 FROM app_meta WHERE key=?", (FLAG,)).fetchone()
        if done:
            return False
        rows = [dict(r) for r in conn.execute("SELECT * FROM lab WHERE deleted_at IS NULL")]
        if any("角点识别" in (r.get("name") or "") for r in rows):
            conn.execute("INSERT INTO app_meta(key,value) VALUES(?,?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (FLAG, "already"))
            return False

        def by_name(name):
            return next((r for r in rows if (r.get("name") or "").strip() == name), None)

        mono = by_name("实验一：单目标定")
        stereo = by_name("实验二：双目标定")
        track = by_name("实验三：轨迹追踪")
        if not (mono and stereo and track):
            conn.execute("INSERT INTO app_meta(key,value) VALUES(?,?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (FLAG, "skip"))
            return False
        stamp = now()
        seqs = [int(r["seq"] or 0) for r in conn.execute("SELECT seq FROM lab")]
        have_ids = {r["id"] for r in conn.execute("SELECT id FROM lab")}
        n_new = max(seqs + [0]) + 1
        while ("lab-%04d" % n_new) in have_ids:
            n_new += 1
        new_id = "lab-%04d" % n_new
        conn.execute("UPDATE lab SET seq=?, name=?, tags=?, updated_at=? WHERE id=?",
                     (4, "实验四：轨迹追踪", json.dumps(["lab4", "轨迹追踪"], ensure_ascii=False), stamp, track["id"]))
        conn.execute("UPDATE lab SET seq=?, name=?, tags=?, updated_at=? WHERE id=?",
                     (3, "实验三：双目标定", json.dumps(["lab3", "双目标定"], ensure_ascii=False), stamp, stereo["id"]))
        conn.execute("UPDATE lab SET seq=?, name=?, tags=?, updated_at=? WHERE id=?",
                     (2, "实验二：单目标定", json.dumps(["lab2", "单目标定"], ensure_ascii=False), stamp, mono["id"]))
        corner = _corner_lab()
        conn.execute(
            "INSERT INTO lab(id,seq,part,name,goal,method,steps,data,results,status,owner,tags,"
            "origin,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (new_id, 1, corner.get("part") or "A", "实验一：角点识别", corner.get("goal") or "",
             corner.get("method") or "", json.dumps(corner.get("steps") or [], ensure_ascii=False),
             "[]", "[]", "planned", "", json.dumps(["lab1", "角点识别"], ensure_ascii=False),
             "self", stamp, stamp))
        conn.execute("INSERT INTO app_meta(key,value) VALUES(?,?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (FLAG, "migrated"))
    _move_custom()
    return True


FLAG5 = "labs_order_v45"


def _lab5_seed() -> dict:
    for base in (paths.SEED_DATA, DATA):
        path = os.path.join(base, "labs.json")
        try:
            with open(path, encoding="utf-8") as f:
                payload = json.load(f)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue
        for item in (payload.get("labs") if isinstance(payload, dict) else []) or []:
            if isinstance(item, dict) and "lab5" in (item.get("tags") or []):
                return item
    return {"name": "实验五：挠度对比", "part": "A",
            "goal": "用双目标定把跨中 3 mm 棋盘格的角点位移换算成毫米，取角点位移均值当挠度，与百分表读数比较。",
            "method": "双目三角化 → 每级各角点相对空载级的竖向位移取平均 → 与表读数逐级求差。",
            "steps": [], "tags": ["lab5", "挠度对比"], "status": "planned", "owner": "", "origin": "self"}


def ensure_five_labs() -> bool:
    """旧的四实验库补一条「实验五：挠度对比」；全新库已由 data/labs.json 一次灌齐。"""
    if not os.path.isfile(db.DB_PATH):
        return False
    with db.tx() as conn:
        done = conn.execute("SELECT 1 FROM app_meta WHERE key=?", (FLAG5,)).fetchone()
        if done:
            return False
        rows = [dict(r) for r in conn.execute("SELECT * FROM lab WHERE deleted_at IS NULL")]
        if any("lab5" in (r.get("tags") or "") for r in rows):
            conn.execute("INSERT INTO app_meta(key,value) VALUES(?,?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (FLAG5, "already"))
            return False
        if not any("lab4" in (r.get("tags") or "") or "轨迹追踪" in (r.get("name") or "") for r in rows):
            conn.execute("INSERT INTO app_meta(key,value) VALUES(?,?) "
                         "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (FLAG5, "skip"))
            return False
        seed = _lab5_seed()
        stamp = now()
        seqs = [int(r["seq"] or 0) for r in conn.execute("SELECT seq FROM lab")]
        have_ids = {r["id"] for r in conn.execute("SELECT id FROM lab")}
        n_new = max(seqs + [0]) + 1
        while ("lab-%04d" % n_new) in have_ids:
            n_new += 1
        conn.execute(
            "INSERT INTO lab(id,seq,part,name,goal,method,steps,data,results,status,owner,tags,"
            "origin,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("lab-%04d" % n_new, n_new, seed.get("part") or "A", seed.get("name") or "实验五：挠度对比",
             seed.get("goal") or "", seed.get("method") or "",
             json.dumps(seed.get("steps") or [], ensure_ascii=False), "[]", "[]", "planned", "",
             json.dumps(["lab5", "挠度对比"], ensure_ascii=False), "self", stamp, stamp))
        conn.execute("INSERT INTO app_meta(key,value) VALUES(?,?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (FLAG5, "migrated"))
    return True
