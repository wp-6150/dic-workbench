# -*- coding: utf-8 -*-
"""12.20 以后标定数据重算与修复（左/右内参固定 20261216Tzuo / 20261216Tyou，外参按本场物理左右照片重解）。

用法： .venv/Scripts/python.exe scripts/repair_calib_post1220.py [--apply]
不带 --apply 只打印核对表；带 --apply 才备份旧文件并写盘。
"""
from __future__ import annotations
import copy, json, os, shutil, sys
from datetime import datetime
from pathlib import Path
import numpy as np
import cv2

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "数据" / "runs"
PRODUCTS = ROOT / "产物"
CAP = ROOT / "采集台"
for p in (str(CAP), str(ROOT / "scripts")):
    if p not in sys.path: sys.path.insert(0, p)
import process_api as pa
import side_map

TZUO, TYOU = "20261216Tzuo", "20261216Tyou"
APPLY = "--apply" in sys.argv
BK = ROOT / "out" / "迭代63-1220后数据重算" / "backup"

def jload(p): return json.loads(Path(p).read_text(encoding="utf-8"))
def jwrite(p, j):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp"); tmp.write_text(json.dumps(j, ensure_ascii=False, indent=2), encoding="utf-8"); os.replace(str(tmp), str(p))

def backup(path, label):
    if not APPLY: return
    path = Path(path)
    if path.is_file():
        dst = BK / (label + "__" + path.name); dst.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(path, dst)

def solve_session(session, cols, rows, sq):
    mod = pa._cli_module(); d = RUNS / session
    tL = jload(RUNS / TZUO / "calib" / "calibration.json")["mono"]["L"]
    tR = jload(RUNS / TYOU / "calib" / "calibration.json")["mono"]["R"]
    KL, DL = pa._K_of(tL), np.array(tL["dist"], float).reshape(1, -1)
    KR, DR = pa._K_of(tR), np.array(tR["dist"], float).reshape(1, -1)
    sw = side_map.swapped_for_calib(d, tL.get("camera_index"))
    fL = d / "raw" / ("right" if sw else "left")
    fR = d / "raw" / ("left" if sw else "right")
    detL, nL, _ = pa._detect_on(fL, (cols, rows), 0)
    detR, nR, _ = pa._detect_on(fR, (cols, rows), 0)
    keys = sorted(set(detL) & set(detR))
    if len(keys) < 3: raise SystemExit("%s: 只检出 %d 对，不够解外参" % (session, len(keys)))
    obj = mod.board_object_points(cols, rows, sq)
    imgL = [detL[k][0] for k in keys]; imgR = [detR[k][0] for k in keys]
    size = (int(jload(RUNS / TZUO / "calib" / "calibration.json")["image_size"][0]), 1944)
    rms, _, _, _, _, R, T, _, _ = cv2.stereoCalibrate([obj] * len(keys), imgL, imgR, KL.copy(), DL, KR.copy(), DR, size,
        flags=cv2.CALIB_FIX_INTRINSIC, criteria=(cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 200, 1e-9))
    R = np.asarray(R, float); T = np.asarray(T, float).reshape(3)
    rel = float(np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1))))
    baseline = float(np.linalg.norm(T))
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
                "how": "沿用左目会话 %s / 右目会话 %s 的棋盘格参数" % (TZUO, TYOU), "note": "12.20 后数据重算（修复左右对调）"}},
        "image_size": [size[0], size[1]], "world_frame": tmpl.get("world_frame"),
        "mono": {"L": copy.deepcopy(tL), "R": copy.deepcopy(tR)},
        "stereo": {"R": R.tolist(), "T_mm": T.tolist(), "baseline_mm": baseline, "rms_px": float(rms),
            "rel_rotation_deg": rel, "used_pairs": keys, "per_pair_err_px": per_pair},
        "frames": frames,
        "quality": {"side_mode": "stereo", "used_frames": len(frames), "used_pairs": len(keys),
            "intrinsics_from": {"L": TZUO, "R": TYOU}, "pairs_from": session, "corners_from": session,
            "corners_reused": False, "swapped_lr": bool(sw)},
    }
    return payload, {"sw": sw, "pairs": len(keys), "raw": (nL, nR), "det": (len(detL), len(detR)), "T": np.round(T, 2).tolist()}

TARGETS = [("20261223T154356_R0L2", 11, 8, 10.0), ("20261223T155657_R0L2", 11, 8, 3.0),
           ("20261223T160133_R0L2", 11, 8, 3.0), ("20261226T164928_L0R2", 11, 8, 10.0)]

def main():
    out = {}
    for session, cols, rows, sq in TARGETS:
        payload, meta = solve_session(session, cols, rows, sq)
        out[session] = payload
        st = payload["stereo"]
        print("==", session, "swap", meta["sw"], "pairs", meta["pairs"], "det", meta["det"], "rms %.3f base %.3f rel %.3f T %s" % (st["rms_px"], st["baseline_mm"], st["rel_rotation_deg"], meta["T"]))
        oldp = RUNS / session / "calib" / "calibration.json"
        if oldp.is_file():
            os_ = jload(oldp); ost = os_.get("stereo") or {}
            print("   old: rms %.3f base %.3f rel %.3f fxL %s fxR %s" % (ost.get("rms_px") or 0, ost.get("baseline_mm") or 0, ost.get("rel_rotation_deg") or 0,
                  ((os_.get("mono") or {}).get("L") or {}).get("fx"), ((os_.get("mono") or {}).get("R") or {}).get("fx")))
        if APPLY:
            backup(oldp, session); jwrite(oldp, payload)
    # 164928 的合成产物同步成修正后的结果（保留原目录名，避免旧引用断掉）
    prod = PRODUCTS / "双目-20261216Tzuo-20261216Tyou-20261226-165825" / "calibration.json"
    if APPLY and "20261226T164928_L0R2" in out:
        backup(prod, "product_165825"); jwrite(prod, out["20261226T164928_L0R2"])
    # Tshuang（12-20 19:09 的文件）：用 Tzuo/Tyou 内参 + Tshuang 自己的 28 对照片解出的结果（与 220745 同一份）
    p220 = jload(PRODUCTS / "双目-20261216Tzuo-20261216Tyou-20261226-220745" / "calibration.json")
    st = p220["stereo"]
    print("== 20261216Tshuang <- 220745 同一份：rms %.3f base %.3f rel %.3f" % (st["rms_px"], st["baseline_mm"], st["rel_rotation_deg"]))
    if APPLY:
        xp = RUNS / TZUO if False else RUNS / "20261216Tshuang" / "calib" / "calibration.json"
        backup(xp, "20261216Tshuang"); jwrite(xp, p220)
    # 旧缓存备份后清掉：标定换过，旧结果不能再被恢复出来
    if APPLY:
        for sub in (ROOT / "数据" / "traj" / "_last", ROOT / "数据" / "bridge_last"):
            if not sub.is_dir(): continue
            dst = BK / ("cache_" + sub.name); dst.mkdir(parents=True, exist_ok=True)
            for p in list(sub.iterdir()):
                if p.is_file(): shutil.copy2(p, dst / p.name); p.unlink()
        print("已备份并清空上次结果缓存")

if __name__ == "__main__":
    main()
