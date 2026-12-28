# -*- coding: utf-8 -*-
"""四个双目会话校准 + 按时间顺序分配给其他双目采集会话。

四个双目会话（双目标定场）：20261216T1130shuang、20261224T1710shuang、20261226T1528shuang、20261226T1649shuang。
- 左右内参固定 20261216Tzuo（L）/ 20261216Tyou（R），外参按本场照片用物理左右照片重解；
- 其他双目会话（在最早一个双目会话之后的）按创建时间分给「不晚于它的最近一个」双目会话，写进 data/stereo_assignments.json；
- 非双目会话自己名下的 calib/calibration.json（20261223 三场）备份后移走，避免它们被当成标定来源。
用法： .venv/Scripts/python.exe scripts/assign_stereo_sessions.py [--apply]
"""
from __future__ import annotations
import copy, json, os, shutil, sys
from datetime import datetime
from pathlib import Path
import numpy as np
import cv2

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "数据" / "runs"; PRODUCTS = ROOT / "产物"; CAP = ROOT / "采集台"
for p in (str(CAP), str(ROOT / "scripts")):
    if p not in sys.path: sys.path.insert(0, p)
import process_api as pa
import side_map

TZUO, TYOU = "20261216Tzuo", "20261216Tyou"
SOURCES = ["20261216T1130shuang", "20261224T1710shuang", "20261226T1528shuang", "20261226T1649shuang"]
APPLY = "--apply" in sys.argv
BK = ROOT / "out" / "迭代64-四个双目会话按时间分配" / "backup"

def jload(p): return json.loads(Path(p).read_text(encoding="utf-8"))
def jwrite(p, j):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(j, ensure_ascii=False, indent=2), encoding="utf-8"); os.replace(str(tmp), str(p))
def backup(path, label):
    path = Path(path)
    if APPLY and path.is_file():
        dst = BK / (label + "__" + path.name); dst.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(path, dst)

def session_time(sid):
    try:
        sj = jload(RUNS / sid / "session.json")
        return str(sj.get("created_at") or "")
    except Exception:
        return ""

def build_payload(session, cols=11, rows=8, sq=10.0):
    mod = pa._cli_module(); d = RUNS / session
    tL = jload(RUNS / TZUO / "calib" / "calibration.json")["mono"]["L"]
    tR = jload(RUNS / TYOU / "calib" / "calibration.json")["mono"]["R"]
    KL, DL = pa._K_of(tL), np.array(tL["dist"], float).reshape(1, -1)
    KR, DR = pa._K_of(tR), np.array(tR["dist"], float).reshape(1, -1)
    sw = side_map.swapped_for_calib(d, tL.get("camera_index"))
    fL = d / "raw" / ("right" if sw else "left"); fR = d / "raw" / ("left" if sw else "right")
    detL, nL, _ = pa._detect_on(fL, (cols, rows), 0); detR, nR, _ = pa._detect_on(fR, (cols, rows), 0)
    keys = sorted(set(detL) & set(detR))
    if len(keys) < 3: raise SystemExit("%s: 只检出 %d 对" % (session, len(keys)))
    obj = mod.board_object_points(cols, rows, sq)
    imgL = [detL[k][0] for k in keys]; imgR = [detR[k][0] for k in keys]
    size = (int(jload(RUNS / TZUO / "calib" / "calibration.json")["image_size"][0]), 1944)
    rms, _, _, _, _, R, T, _, _ = cv2.stereoCalibrate([obj] * len(keys), imgL, imgR, KL.copy(), DL, KR.copy(), DR, size,
        flags=cv2.CALIB_FIX_INTRINSIC, criteria=(cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 200, 1e-9))
    R = np.asarray(R, float); T = np.asarray(T, float).reshape(3)
    rel = float(np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1)))); baseline = float(np.linalg.norm(T))
    per_pair = pa._pair_errors(keys, [obj] * len(keys), imgL, imgR, KL, DL, KR, DR, R, T)
    frames = []
    for side, det, folder in (("L", detL, fL), ("R", detR, fR)):
        K, D = (KL, DL) if side == "L" else (KR, DR)
        for k in keys:
            corners, relpath = det[k]
            _okp, rv, tv = cv2.solvePnP(obj, corners, K, D, flags=cv2.SOLVEPNP_ITERATIVE)
            proj, _ = cv2.projectPoints(obj, rv, tv, K, D)
            err = float(np.linalg.norm(proj.reshape(-1, 2) - corners.reshape(-1, 2), axis=1).mean())
            frames.append({"file": relpath, "frame_key": os.path.splitext(os.path.basename(relpath))[0], "pair_key": k, "side": side,
                "camera_index": (tL if side == "L" else tR).get("camera_index"), "pair_seq": mod.frame_seq(k), "used": True,
                "detector": "现场检测", "pose": {"rvec": rv.reshape(-1).tolist(), "tvec": tv.reshape(-1).tolist()},
                "reproj_err_px": err, "corners": np.asarray(corners).tolist(), "session": session})
    frames.sort(key=lambda fr: (fr["side"], fr.get("pair_seq") or 0))
    tmpl = jload(PRODUCTS / "双目-20261216Tzuo-20261216Tyou-20261224-223121" / "calibration.json")
    payload = {
        "schema": tmpl.get("schema", "dic-calibration/2"), "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": {"session": str(d.resolve()), "left_session": TZUO, "right_session": TYOU,
            "left_dir": str(fL), "right_dir": str(fR), "excluded": [], "swapped_lr": bool(sw),
            "pairing": "固定左内参 %s / 右内参 %s；左右角点均在 %s 现场重检，按物理左右相机配对" % (TZUO, TYOU, session),
            "side_mode": "stereo", "camera_index": {"L": tL.get("camera_index"), "R": tR.get("camera_index")}},
        "board": {"cols": cols, "rows": rows, "square_mm": float(sq),
            "outer_mm": [round((cols + 1) * float(sq), 3), round((rows + 1) * float(sq), 3)], "source": "from-mono",
            "given": {"cols": cols, "rows": rows, "square_mm": float(sq),
                "how": "沿用左目会话 %s / 右目会话 %s 的棋盘格参数" % (TZUO, TYOU), "note": "双目会话校准"}},
        "image_size": [size[0], size[1]], "world_frame": tmpl.get("world_frame"),
        "mono": {"L": copy.deepcopy(tL), "R": copy.deepcopy(tR)},
        "stereo": {"R": R.tolist(), "T_mm": T.tolist(), "baseline_mm": baseline, "rms_px": float(rms),
            "rel_rotation_deg": rel, "used_pairs": keys, "per_pair_err_px": per_pair},
        "frames": frames,
        "quality": {"side_mode": "stereo", "used_frames": len(frames), "used_pairs": len(keys),
            "intrinsics_from": {"L": TZUO, "R": TYOU}, "pairs_from": session, "corners_from": session,
            "corners_reused": False, "swapped_lr": bool(sw)},
    }
    return payload, sw, len(keys)

def refresh_meta(cal, session):
    d = RUNS / session; sw = side_map.swapped_for_calib(d, jload(RUNS / TZUO / "calib" / "calibration.json")["mono"]["L"].get("camera_index"))
    fL = d / "raw" / ("right" if sw else "left"); fR = d / "raw" / ("left" if sw else "right")
    cal = copy.deepcopy(cal)
    src = cal.setdefault("source", {})
    src["session"] = str(d.resolve()); src["left_session"] = TZUO; src["right_session"] = TYOU
    src["left_dir"] = str(fL); src["right_dir"] = str(fR); src["swapped_lr"] = bool(sw)
    q = cal.setdefault("quality", {}); q["pairs_from"] = session; q["corners_from"] = session; q["swapped_lr"] = bool(sw)
    q["intrinsics_from"] = {"L": TZUO, "R": TYOU}
    for fr in cal.get("frames") or []: fr["session"] = session
    cal["mono"] = {"L": copy.deepcopy(jload(RUNS / TZUO / "calib" / "calibration.json")["mono"]["L"]),
                   "R": copy.deepcopy(jload(RUNS / TYOU / "calib" / "calibration.json")["mono"]["R"])}
    return cal

def main():
    print("== 四个双目会话校准")
    src_meta = []
    for sid in SOURCES:
        cp = RUNS / sid / "calib" / "calibration.json"
        created = session_time(sid)
        if sid in ("20261224T1710shuang", "20261226T1528shuang"):
            payload, sw, npairs = build_payload(sid)
            st = payload["stereo"]
            print("  新算", sid, "pairs", npairs, "swap", sw, "base %.3f rel %.3f rms %.3f" % (st["baseline_mm"], st["rel_rotation_deg"], st["rms_px"]))
            if APPLY:
                backup(cp, sid); jwrite(cp, payload)
        else:
            cal = jload(cp); st = cal.get("stereo") or {}
            print("  已有", sid, "base %.3f rel %.3f rms %.3f" % (st.get("baseline_mm") or 0, st.get("rel_rotation_deg") or 0, st.get("rms_px") or 0))
            payload = refresh_meta(cal, sid)
            if APPLY:
                backup(cp, sid); jwrite(cp, payload)
        st = payload["stereo"]
        src_meta.append({"session": sid, "created_at": created, "baseline_mm": round(st["baseline_mm"], 3),
                         "rel_rotation_deg": round(st["rel_rotation_deg"], 3), "rms_px": round(st["rms_px"], 4),
                         "swapped_lr": bool((payload.get("source") or {}).get("swapped_lr"))})
    # 收集所有双目（左右都有照片）会话
    rows = []
    for d in RUNS.iterdir():
        if not d.is_dir(): continue
        l = d / "raw" / "left"; r = d / "raw" / "right"
        nl = sum(1 for p in l.glob("*") if p.is_file()) if l.is_dir() else 0
        nr = sum(1 for p in r.glob("*") if p.is_file()) if r.is_dir() else 0
        if nl == 0 or nr == 0: continue
        ca = session_time(d.name)
        if not ca: continue
        rows.append((ca, d.name))
    rows.sort()
    first_t = min(session_time(s) for s in SOURCES)
    by_time = sorted((session_time(s), s) for s in SOURCES)
    assignments = {}
    for ca, name in rows:
        if name in SOURCES:
            assignments[name] = name; continue
        if ca < first_t:
            continue  # 12.16 双目会话之前的老会话保持原样
        pick = None
        for t, s in by_time:
            if t <= ca: pick = s
        if pick: assignments[name] = pick
    print("\n== 时间顺序分配（%d 个其他双目会话）" % (len(assignments) - len(SOURCES)))
    for ca, name in rows:
        if name in assignments:
            print("  %s  %s -> %s%s" % (ca[:19], name, assignments[name], "  (自己)" if name == assignments[name] else ""))
    # 非双目会话自己的标定：备份后移走
    removed = []
    for name in list(assignments):
        if name in SOURCES: continue
        cp = RUNS / name / "calib" / "calibration.json"
        if cp.is_file():
            removed.append(name)
            if APPLY:
                backup(cp, name); cp.unlink()
    print("\n移走非双目会话自己的标定：", removed)
    out = {"schema": "dic-stereo-assignments/1", "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "rule": "每个双目采集会话使用不晚于它创建时间的最近一个双目会话的外参；四个双目会话自己用自己的标定",
           "sources": src_meta, "assignments": assignments}
    p = ROOT / "data" / "stereo_assignments.json"
    if APPLY:
        backup(p, "old_stereo_assignments"); jwrite(p, out)
    print("\n分配表：", p, "（%s）" % ("已写盘" if APPLY else "预览，未写盘"))

if __name__ == "__main__": main()
