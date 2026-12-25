# -*- coding: utf-8 -*-
"""轨迹追踪 · 标定来源绑定（左目内参 / 右目内参 / 配对照片 → 合成双目结果）。

绑定关系存在 data/traj_gauge_binding.json 的 calib_recipe / calib_bindings 里：
  · 六个千分表拍摄会话 + 配对照片会话 20261224T171026_R0L2 都指向同一份来源；
  · 产物/双目-* 里找「左目内参=left、右目内参=right、外参配对照片=pair」的最新一份；
  · 若用户重新合成双目，这里会自动用更新的结果，无需改代码。

外参重解/借用的几何工具也放这里（千分表模块按需调用；不影响实验五的桥挠度代码）。
"""
from __future__ import annotations

import copy
import json
import re
import time
from pathlib import Path

import numpy as np

import rt_paths
import traj_core as tc
import traj_stereo as ts

PRODUCTS = Path(rt_paths.PRODUCTS)
_STAMP_RE = re.compile(r"(20\d{6})T(\d{6})")


def session_dir(name):
    root = Path(rt_paths.DATA_RUNS).resolve()
    s = str(name or "").strip()
    if not s or any(ch in s for ch in "/\\") or ".." in s:
        raise ValueError("会话名不合法：%s" % name)
    d = (root / s).resolve()
    if d.parent != root or not d.is_dir():
        raise ValueError("会话不存在：%s" % s)
    return d


def stamp(name):
    m = _STAMP_RE.search(str(name))
    if not m:
        return None
    try:
        return time.mktime(time.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S"))
    except Exception:
        return None


def _recipe_of(ent):
    if not isinstance(ent, dict):
        return None
    r = {k: ent.get(k) for k in ("left_session", "right_session", "pair_session")}
    return r if all(r.values()) else None


def _product_from_dir(d):
    cp = d / "calibration.json"
    if not cp.is_file():
        return None
    try:
        j = json.loads(cp.read_text(encoding="utf-8"))
    except Exception:
        return None
    st = j.get("stereo") if isinstance(j, dict) else None
    if not isinstance(st, dict):
        return None
    return {"product": d.name, "product_id": "product:" + d.name, "path": str(cp),
            "baseline_mm": st.get("baseline_mm"), "rms_px": st.get("rms_px"),
            "created_at": j.get("created_at"), "image_size": j.get("image_size"),
            "board": (dict(j["board"], source="合成双目结果") if isinstance(j.get("board"), dict) else None)}


def find_calib_product(recipe, products=None):
    """按配方找最新的合成双目结果：左目内参 L、右目内参 R、外参配对照片 pair 三者全对上。"""
    rec = _recipe_of(recipe)
    if rec is None:
        return None
    root = Path(products) if products else PRODUCTS
    best = None
    if root.is_dir():
        for d in sorted(root.glob("双目-*")):
            cp = d / "calibration.json"
            if not cp.is_file():
                continue
            try:
                j = json.loads(cp.read_text(encoding="utf-8"))
            except Exception:
                continue
            q = j.get("quality") or {}
            intr = q.get("intrinsics_from") or {}
            src = j.get("source") or {}
            L = intr.get("L") or src.get("left_session")
            R = intr.get("R") or src.get("right_session")
            P = q.get("pairs_from") or Path(str(src.get("session") or "")).name
            if (L, R, P) != (rec["left_session"], rec["right_session"], rec["pair_session"]):
                continue
            mt = cp.stat().st_mtime
            if best is None or mt > best[0]:
                best = (mt, _product_from_dir(d))
    if best is None:
        return None
    out = dict(best[1])
    out["recipe"] = rec
    out.update(rec)
    return out


def calib_for_session(session_id, binding):
    """某会话绑定的标定来源：返回 {available, recipe, product, product_id, baseline_mm, rms_px...}。"""
    sid = str(session_id or "")
    b = binding if isinstance(binding, dict) else {}
    cb = b.get("calib_bindings") if isinstance(b.get("calib_bindings"), dict) else {}
    ent = cb.get(sid) if isinstance(cb.get(sid), dict) else None
    if ent is None:
        se = (b.get("sessions") or {}).get(sid)
        if isinstance(se, dict) and isinstance(se.get("calib"), dict):
            ent = se["calib"]
    if ent is None:
        rec0 = _recipe_of(b.get("calib_recipe"))
        if rec0 and sid in rec0.values():
            ent = dict(rec0)
            blob = b.get("calib") if isinstance(b.get("calib"), dict) else {}
            for k in ("product", "product_id", "baseline_mm", "rms_px", "created_at"):
                if blob.get(k) is not None:
                    ent[k] = blob[k]
    rec = _recipe_of(ent)
    base = {"available": False, "session": sid, "recipe": rec, "product": None,
            "product_id": None, "left_session": rec and rec["left_session"],
            "right_session": rec and rec["right_session"], "pair_session": rec and rec["pair_session"]}
    if rec is None:
        return base
    prod = find_calib_product(rec)
    if prod is None and ent.get("product"):
        nm = str(ent.get("product"))
        if nm and nm == Path(nm).name and ".." not in nm and "/" not in nm and "\\" not in nm:
            p = _product_from_dir(PRODUCTS / nm)
            if p is not None:
                prod = dict(p)
                prod["recipe"] = rec
                prod.update(rec)
    if prod is None:
        return base
    out = dict(prod)
    out.update({"available": True, "session": sid, "recipe": rec})
    return out


def load_product_calib(name):
    nm = str(name or "")
    root = PRODUCTS.resolve()
    if not nm or nm != Path(nm).name or ".." in nm or "/" in nm or "\\" in nm:
        raise ValueError("合成双目结果名不合法：%s" % name)
    p = (root / nm / "calibration.json").resolve()
    if p.parent.parent != root or not p.is_file():
        raise ValueError("找不到合成双目结果：%s" % nm)
    try:
        j = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError("合成双目结果读不出来（%s）：%s" % (nm, exc))
    if not isinstance(j, dict):
        raise ValueError("合成双目结果格式不对：%s" % nm)
    return j


def _reorder4(corners, cols, rows):
    g = np.asarray(corners, dtype=np.float64).reshape(int(rows), int(cols), 2)
    return [g.reshape(-1, 2), g[::-1, ::-1].reshape(-1, 2), g[::-1, :].reshape(-1, 2), g[:, ::-1].reshape(-1, 2)]


def with_stereo(base, R, T, rms, extra=None):
    cal = copy.deepcopy(base)
    R = np.asarray(R, dtype=float).reshape(3, 3)
    T = np.asarray(T, dtype=float).reshape(3)
    st = {"R": R.tolist(), "T_mm": T.tolist(), "baseline_mm": float(np.linalg.norm(T)),
          "rms_px": float(rms),
          "rel_rotation_deg": float(np.degrees(np.arccos(np.clip((np.trace(R) - 1.0) / 2.0, -1.0, 1.0))))}
    if isinstance(extra, dict):
        st.update(extra)
    cal["stereo"] = st
    return cal


def solve_extrinsic_from_session(session_id, base, cols, rows, square_mm):
    """固定左右内参，用这次会话的成对照片重解 R、T（cv2.stereoCalibrate + CALIB_FIX_INTRINSIC）。"""
    import cv2
    geo = ts.stereo_from_calib(base)
    KL, DL, KR, DR = geo["KL"], geo["DL"], geo["KR"], geo["DR"]
    cli = tc._cli()
    d = session_dir(session_id)
    pairs, _mode = cli.build_pairs(cli.list_images(str(d / "raw" / "left")),
                                   cli.list_images(str(d / "raw" / "right")), [])
    if not pairs:
        raise ValueError("这次会话没有能配对的左右照片")
    obj = cli.board_object_points(int(cols), int(rows), float(square_mm)).astype(np.float32)
    objs, img_l, img_r = [], [], []
    prev_l = shape0 = None
    for _key, lp, rp in pairs:
        gl, gr = cli.imread_gray(str(lp)), cli.imread_gray(str(rp))
        if gl is None or gr is None:
            continue
        rl, _ml = cli.detect_corners(gl, (cols, rows), "auto")
        rr, _mr = cli.detect_corners(gr, (cols, rows), "auto")
        if rl is None or rr is None or len(rl) != cols * rows or len(rr) != cols * rows:
            continue
        cand_l = _reorder4(rl, cols, rows)
        left = cand_l[0] if prev_l is None else min(
            cand_l, key=lambda c: float(np.median(np.linalg.norm(c - prev_l, axis=1))))
        right = min(_reorder4(rr, cols, rows), key=lambda c: float((c - left).std(axis=0).sum()))
        objs.append(obj)
        img_l.append(np.ascontiguousarray(left, dtype=np.float32))
        img_r.append(np.ascontiguousarray(right, dtype=np.float32))
        prev_l = left
        if shape0 is None:
            shape0 = (int(gl.shape[1]), int(gl.shape[0]))
    n = len(objs)
    if n < 3:
        raise ValueError("能同时检出 %d×%d 内角点的配对只有 %d 对（至少 3 对），解不出外参" % (cols, rows, n))
    size = shape0
    sz = base.get("image_size") if isinstance(base, dict) else None
    if isinstance(sz, (list, tuple)) and len(sz) == 2:
        try:
            size = (int(sz[0]), int(sz[1]))
        except (TypeError, ValueError):
            pass
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 500, 1e-10)
    rms, _, _, _, _, R, T, _, _ = cv2.stereoCalibrate(
        objs, img_l, img_r, KL.copy(), DL.reshape(1, -1), KR.copy(), DR.reshape(1, -1), size,
        flags=cv2.CALIB_FIX_INTRINSIC, criteria=crit)
    R = np.asarray(R, dtype=np.float64)
    T = np.asarray(T, dtype=np.float64).reshape(3)
    rms = float(rms)
    if not (np.isfinite(rms) and np.all(np.isfinite(R)) and np.all(np.isfinite(T))):
        raise ValueError("重解外参没得到有限的结果")
    return {"ok": True, "R": R, "T": T, "rms": rms, "n": n}