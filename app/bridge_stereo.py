# -*- coding: utf-8 -*-
"""实验五 · 双目外参：体检、重解、借用（从 bridge_core 拆出，给核心文件腾 20 KB 余量）。

· calib_health(calib)：粗体检，畸变系数大得离谱 / fx 与 fy 比例异常 / 基线不合常理的标定标记为不可用；
· solve_extrinsic(session_dir, calib, cols, rows, square_mm)：内参固定，只用本次会话的成对照片重解 R、T；
· borrow_rig_extrinsic(session_dir, calib, board)：本次标靶太小（如 5*5 5mm 只有 15 mm 宽）自己解不稳时，
  到同目录里找时间最接近、用同一套内参能解出合理外参的另一次会话，借它的 R、T；
· grid_badness / fix_grid_pairing：三维网格相邻间距检查与左右角点 4 种重排消歧。"""
from __future__ import annotations

import copy
import re
import sys
import time
from pathlib import Path

import numpy as np

CAPTURE_DIR = Path(__file__).resolve().parent.parent / "采集台"


def _modules():
    p = str(CAPTURE_DIR)
    if p not in sys.path:
        sys.path.insert(0, p)
    import traj_core as tc
    import traj_stereo as ts
    return tc, ts


def _reorder4(corners, cols, rows):
    g = np.asarray(corners, dtype=np.float64).reshape(int(rows), int(cols), 2)
    return [g.reshape(-1, 2), g[::-1, ::-1].reshape(-1, 2), g[::-1, :].reshape(-1, 2), g[:, ::-1].reshape(-1, 2)]


def baseline_of(calib):
    st = calib.get('stereo') if isinstance(calib, dict) else None
    if not isinstance(st, dict):
        return 0.0
    raw = st.get('T_mm') if st.get('T_mm') is not None else st.get('T')
    try:
        return float(np.linalg.norm(np.asarray(raw, dtype=float).reshape(3)))
    except Exception:
        return 0.0


def calib_health(calib):
    """标定体检：返回 {sane: bool, issues: [中文原因]}。只拦明显坏掉的（例如 k2=622、基线 704 mm）。"""
    issues = []
    if not isinstance(calib, dict):
        return {'sane': False, 'issues': ['标定结果不是 JSON 对象']}
    mono = calib.get('mono') or {}
    for side in ('L', 'R'):
        m = mono.get(side)
        if not isinstance(m, dict) or m.get('fx') is None or m.get('fy') is None:
            issues.append('缺%s相机内参' % side)
            continue
        try:
            fx = float(m.get('fx')); fy = float(m.get('fy'))
        except (TypeError, ValueError):
            issues.append('%s相机 fx/fy 不是数字' % side)
            continue
        if fx <= 0 or fy <= 0:
            issues.append('%s相机焦距不是正数' % side)
        elif not (0.75 <= fx / fy <= 1.3):
            issues.append('%s相机 fx/fy=%.2f 比例异常' % (side, fx / fy))
        dist = m.get('dist') if m.get('dist') is not None else m.get('D')
        if isinstance(dist, (list, tuple)) and len(dist) >= 2:
            try:
                k1, k2 = float(dist[0]), float(dist[1])
                if abs(k1) > 2.0 or abs(k2) > 10.0:
                    issues.append('%s相机畸变系数异常（k1=%.2f, k2=%.2f）' % (side, k1, k2))
            except (TypeError, ValueError):
                pass
    b = baseline_of(calib)
    st = calib.get('stereo') if isinstance(calib, dict) else None
    if isinstance(st, dict) and (st.get('T_mm') is not None or st.get('T') is not None):
        if not (20.0 <= b <= 600.0):
            issues.append('双目基线 %.0f mm 不合常理' % b)
    return {'sane': not issues, 'issues': issues}


def with_stereo(calib, R, T, rms, extra=None):
    """复制一份标定，把 stereo 换成给定的 R、T（T 单位 mm）。"""
    cal2 = copy.deepcopy(calib)
    R = np.asarray(R, dtype=float).reshape(3, 3)
    T = np.asarray(T, dtype=float).reshape(3)
    st = {'R': R.tolist(), 'T_mm': T.tolist(), 'baseline_mm': float(np.linalg.norm(T)), 'rms_px': float(rms),
          'rel_rotation_deg': float(np.degrees(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1))))}
    if isinstance(extra, dict):
        st.update(extra)
    cal2['stereo'] = st
    return cal2


def solve_extrinsic(session_dir, calib, cols, rows, square_mm, max_pairs=None):
    """内参固定，用本次会话的成对照片解 R、T（cv2.stereoCalibrate + CALIB_FIX_INTRINSIC）。
    返回 {ok, R, T, rms, n, pairs}；照片不够/检不出时抛 ValueError。不在这里卡 RMS/基线——由调用方判定。"""
    import cv2
    tc, ts = _modules()
    geo = ts.stereo_from_calib(calib)
    KL, DL, KR, DR = geo["KL"], geo["DL"], geo["KR"], geo["DR"]
    cli = tc._cli()
    d = Path(session_dir)
    pairs, _mode = cli.build_pairs(cli.list_images(str(d / "raw" / "left")),
                                   cli.list_images(str(d / "raw" / "right")), [])
    if not pairs:
        raise ValueError("本次会话没有能配对的左右照片，解不出外参")
    obj = cli.board_object_points(cols, rows, square_mm).astype(np.float32)
    objs, img_l, img_r = [], [], []
    prev_l, shape0 = None, None
    use_pairs = pairs[:int(max_pairs)] if max_pairs else pairs
    for _key, lp, rp in use_pairs:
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
        raise ValueError("本次会话能同时检出 %d×%d 内角点的配对只有 %d 对（至少 3 对），解不出外参" % (cols, rows, n))
    size = shape0
    sz = calib.get("image_size") if isinstance(calib, dict) else None
    if isinstance(sz, (list, tuple)) and len(sz) == 2:
        try:
            size = (int(sz[0]), int(sz[1]))
        except (TypeError, ValueError):
            pass
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 500, 1e-10)
    s_rms, _, _, _, _, R, T, _, _ = cv2.stereoCalibrate(
        objs, img_l, img_r, KL.copy(), DL.reshape(1, -1), KR.copy(), DR.reshape(1, -1), size,
        flags=cv2.CALIB_FIX_INTRINSIC, criteria=crit)
    R = np.asarray(R, dtype=np.float64)
    T = np.asarray(T, dtype=np.float64).reshape(3)
    s_rms = float(s_rms)
    if not np.isfinite(s_rms) or not np.all(np.isfinite(R)) or not np.all(np.isfinite(T)):
        raise ValueError("本次会话重解外参没得到有限的结果")
    return {'ok': True, 'R': R, 'T': T, 'rms': s_rms, 'n': n, 'pairs': [str(k) for k, _l, _r in pairs]}


_TS_RE = re.compile(r"(20\d{6})T(\d{6})")


def _stamp(name):
    m = _TS_RE.search(str(name))
    if not m:
        return None
    try:
        return time.mktime(time.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S"))
    except Exception:
        return None


def _known_boards(root, calib):
    """runs 目录里所有 calibration.json 的 board 规格（去重），外加标定自己带的 board。"""
    import json
    specs = []
    seen = set()

    def add(c, r, q):
        try:
            c, r, q = int(c), int(r), float(q)
        except (TypeError, ValueError):
            return
        if c < 3 or r < 3 or q <= 0:
            return
        key = (c, r, round(q, 4))
        if key not in seen:
            seen.add(key)
            specs.append(key)

    add((calib.get('board') or {}).get('cols'), (calib.get('board') or {}).get('rows'), (calib.get('board') or {}).get('square_mm'))
    try:
        files = sorted(Path(root).glob('*/calib/calibration.json'))
    except Exception:
        files = []
    for p in files:
        try:
            j = json.loads(p.read_text(encoding='utf-8'))
            b = j.get('board') or {}
            add(b.get('cols'), b.get('rows'), b.get('square_mm'))
        except Exception:
            continue
    # 物理尺寸大的板排前面（条件好、解出的外参可信）
    specs.sort(key=lambda s: -((s[0] - 1) * s[2]))
    return specs


def _quick_better(a, b, b0):
    """四个重排的 PnP 重投影一样小；取估出基线最接近标定基线（|T|≈b0）的那个重排。"""
    if a[0] > 3.0 and b[0] <= 3.0:
        return False
    if b[0] > 3.0 and a[0] <= 3.0:
        return True
    return abs(a[1] - b0) < abs(b[1] - b0)


def quick_baseline(session_dir, calib, cols, rows, square_mm):
    """便宜的外参预检：只看第一对照片，左右各自 PnP 后估相对平移 T 与基线长度 |T|（mm）。
    用于「借外参」时快速筛掉板子规格对不上的候选（规格错了，估出的基线会成倍偏）。失败返回 None。"""
    import cv2
    tc, ts = _modules()
    geo = ts.stereo_from_calib(calib)
    KL, DL, KR, DR = geo['KL'], geo['DL'], geo['KR'], geo['DR']
    cli = tc._cli()
    d = Path(session_dir)
    pairs, _mode = cli.build_pairs(cli.list_images(str(d / 'raw' / 'left')),
                                   cli.list_images(str(d / 'raw' / 'right')), [])
    if not pairs:
        return None
    gl, gr = cli.imread_gray(str(pairs[0][1])), cli.imread_gray(str(pairs[0][2]))
    if gl is None or gr is None:
        return None
    rl, _m1 = cli.detect_corners(gl, (cols, rows), 'SB')     # 预检只用快检测器：规格不对时立刻失败
    rr, _m2 = cli.detect_corners(gr, (cols, rows), 'SB')
    if rl is None or rr is None or len(rl) != cols * rows or len(rr) != cols * rows:
        return None
    obj = np.asarray(cli.board_object_points(cols, rows, square_mm), dtype=np.float64).reshape(-1, 3)
    L = np.asarray(rl, dtype=np.float64).reshape(-1, 2)
    b0 = baseline_of(calib)
    best = None
    for g in _reorder4(rr, cols, rows):
        R2 = np.asarray(g, dtype=np.float64).reshape(-1, 2)
        ok1, rv1, tv1 = cv2.solvePnP(obj, L, KL, DL, flags=cv2.SOLVEPNP_SQPNP)
        ok2, rv2, tv2 = cv2.solvePnP(obj, R2, KR, DR, flags=cv2.SOLVEPNP_SQPNP)
        if not (ok1 and ok2):
            continue
        R1, _ = cv2.Rodrigues(rv1)
        R2m, _ = cv2.Rodrigues(rv2)
        Rrel = R2m @ R1.T
        Trel = tv2.ravel() - Rrel @ tv1.ravel()
        Rb = Rrel @ R1                      # 右相机看物点的位姿：X_R = Rrel·X_L + Trel
        tb = Rrel @ tv1.ravel() + Trel
        pc, _ = cv2.projectPoints(obj, cv2.Rodrigues(Rb)[0], tb.reshape(3, 1), KR, DR)
        err = float(np.sqrt(((pc.reshape(-1, 2) - R2) ** 2).sum(axis=1).mean()))
        cand = (err, float(np.linalg.norm(Trel)), Trel)
        if best is None or _quick_better(cand, best, b0):
            best = cand
    if best is None:
        return None
    return {'err_px': float(best[0]), 'baseline_mm': float(best[1])}


_BORROW_MEMO = {}
_SOLVE_MEMO = {}


def _fits(sd, cal2, board):
    """借来的外参能否用在本次会话上：拿第一对照片三角化，重投影 <= 门槛才算数。"""
    try:
        tc, ts = _modules()
        geo = ts.stereo_from_calib(cal2); cli = tc._cli(); d = Path(sd)
        pairs, _m = cli.build_pairs(cli.list_images(str(d / 'raw' / 'left')), cli.list_images(str(d / 'raw' / 'right')), [])
        if not pairs: return False
        gl = cli.imread_gray(str(pairs[0][1])); gr = cli.imread_gray(str(pairs[0][2]))
        cols, rows = int(board[0]), int(board[1])
        if gl is None or gr is None: return False
        rl, _a = cli.detect_corners(gl, (cols, rows), 'auto'); rr, _b = cli.detect_corners(gr, (cols, rows), 'auto')
        if rl is None or rr is None or len(rl) != cols * rows or len(rr) != cols * rows: return False
        best = ts.order_right_by_stereo(rr, np.asarray(rl, float), cols, rows, geo)
        thr = max(1.0, 4.0 * float((cal2.get('stereo') or {}).get('rms_px') or 0.0))
        return best is not None and float(best['rms']) <= thr
    except Exception:
        return False


def borrow_rig_extrinsic(session_dir, calib, board=None, runs_root=None, max_tries=32, max_hours=12.0):
    """借同目录里时间最接近、能解出合理外参的另一次会话的 R、T（内参仍用 calib 的）。
    先用 quick_baseline 预检（基线要在标定 ±12% 内）+ 本次第一对验证，过了才用。找不到抛 ValueError。"""
    sd = Path(session_dir).resolve()
    root = Path(runs_root).resolve() if runs_root else sd.parent
    b0 = baseline_of(calib)
    if b0 <= 0:
        raise ValueError("标定来源没有可用的基线，没法判断借来的外参靠不靠谱")
    memo_key = (str(root), round(b0, 3), tuple(board) if board else None, sd.name)
    if memo_key in _BORROW_MEMO:
        return _BORROW_MEMO[memo_key]
    cur_t = _stamp(sd.name)
    cands = []
    for d in (root.iterdir() if root.is_dir() else []):
        if not d.is_dir() or d.name == sd.name:
            continue
        if not ((d / 'raw' / 'left').is_dir() and (d / 'raw' / 'right').is_dir()):
            continue
        t = _stamp(d.name)
        dt = abs(t - cur_t) if (t is not None and cur_t is not None) else 1e12
        if dt > max_hours * 3600.0:
            continue
        cands.append((dt, d.name, d))
    cands.sort(key=lambda x: (0 if x[1][:8] == sd.name[:8] else 1, x[0], x[1]))
    specs = _known_boards(root, calib)
    if board:
        try:
            specs.append((int(board[0]), int(board[1]), float(board[2])))
        except Exception:
            pass
    seen_specs = set()
    uniq = []
    for s in specs:
        if s not in seen_specs:
            seen_specs.add(s)
            uniq.append(s)
    specs = uniq
    tries = 0
    for _dt, name, d in cands[:48]:
        for (c, r, q) in specs:
            if tries >= max_tries:
                break
            qb = quick_baseline(d, calib, c, r, q)
            if qb is None:
                continue
            if not (0.88 <= qb['baseline_mm'] / b0 <= 1.12) or qb['err_px'] > 3.0:
                continue
            tries += 1
            mm = calib.get('mono') or {}
            skey = (name, c, r, q, round(float((mm.get('L') or {}).get('fx') or 0.0), 2), round(float((mm.get('R') or {}).get('fx') or 0.0), 2))
            if skey in _SOLVE_MEMO:
                sol = _SOLVE_MEMO[skey]
            else:
                try:
                    sol = solve_extrinsic(d, calib, c, r, q, max_pairs=5)
                except Exception:
                    continue
                _SOLVE_MEMO[skey] = sol
            ratio = float(np.linalg.norm(sol['T'])) / b0
            if sol['rms'] <= 0.6 and 0.90 <= ratio <= 1.10:
                cal2 = with_stereo(calib, sol['R'], sol['T'], sol['rms'],
                                   {'used_pairs': sol['pairs'], 'resolved_from_session': True,
                                    'borrowed_from': name, 'borrowed_board': [c, r, q]})
                # 借来的外参必须真能用在本次会话上（24 号当天有几套外参略有差别），不验可能借到对不上的组
                if board and not _fits(sd, cal2, board):
                    continue
                out = {'ok': True, 'calib': cal2, 'session': name, 'board': [c, r, q],
                       'rms': float(sol['rms']), 'n': int(sol['n']),
                       'baseline_mm': float(np.linalg.norm(sol['T']))}
                _BORROW_MEMO[memo_key] = out
                return out
        if tries >= max_tries:
            break
    raise ValueError("同目录里没找到能借外参的会话（试了 %d 次）" % tries)


def _num_ext(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _brief_ext(text, n=78):
    s0 = str(text or "").strip()
    m = re.search(r"平均重投影误差\s*([0-9.]+)\s*px（上限\s*([0-9.]+)\s*px）", s0)
    if m:
        return "三角化平均重投影 %s px，上限 %s px" % (m.group(1), m.group(2))
    return s0 if len(s0) <= n else s0[:n] + "…"


def recover_extrinsic(session_dir, calib, cols, rows, square_mm, first):
    """标定自带的外参对不上时：先本次重解（RMS≤1、基线在标定的 ±10%）；不行就借条件好的相近会话。"""
    sd = Path(session_dir)
    b0 = baseline_of(calib)
    own = ""
    try:
        sol = solve_extrinsic(sd, calib, cols, rows, square_mm)
        bt = float(np.linalg.norm(sol["T"]))
        ratio = bt / b0 if b0 > 0 else 0.0
        if sol["rms"] <= 1.0 and 0.90 <= ratio <= 1.10:
            cal2 = with_stereo(calib, sol["R"], sol["T"], sol["rms"],
                               {"used_pairs": sol["pairs"], "resolved_from_session": True})
            note = ("标定来源的外参与这次照片对不上（%s）。已改用这份标定的左右内参 + 本次会话的 %d 对照片重解外参："
                    "立体 RMS %.3f px、基线 %.1f mm（原标定自带立体 RMS %.2f px）。"
                    % (_brief_ext(first), sol["n"], sol["rms"], bt, _num_ext((calib.get("stereo") or {}).get("rms_px"))))
            return cal2, note, "own"
        own = "本次重解立体 RMS %.3f px、基线 %.1f mm（标定基线 %.1f mm）靠不住" % (sol["rms"], bt, b0)
    except ValueError as exc:
        own = str(exc)
    try:
        br = borrow_rig_extrinsic(sd, calib, board=(cols, rows, square_mm))
    except ValueError as exc2:
        raise ValueError("本次照片重解外参不可靠（%s）；借相近会话的外参也没成（%s）" % (own, exc2))
    cal2 = br["calib"]
    note = ("标定来源的外参与这次照片对不上（%s）。%s——本次标靶只有 %.0f×%.0f mm、自己解不稳；"
            "已借用时间相近的会话 %s（%d×%d 内角点、每格 %g mm，同一套内参重解）的外参：立体 RMS %.3f px、基线 %.1f mm。"
            % (_brief_ext(first), own, (cols - 1) * square_mm, (rows - 1) * square_mm,
               br["session"], br["board"][0], br["board"][1], br["board"][2], br["rms"], br["baseline_mm"]))
    return cal2, note, "borrowed"




def grid_badness(X, cols, rows, square_mm):
    """三维网格相邻角点间距相对真实格边长的最大偏离（0.01 表示都在 ±1% 内）。"""
    Xa = np.asarray(X, dtype=float).reshape(int(rows), int(cols), 3)
    parts = []
    if int(cols) > 1:
        parts.append(np.linalg.norm(Xa[:, 1:, :] - Xa[:, :-1, :], axis=2).ravel())
    if int(rows) > 1:
        parts.append(np.linalg.norm(Xa[1:, :, :] - Xa[:-1, :, :], axis=2).ravel())
    if not parts:
        return 0.0
    vals = np.concatenate(parts) / float(square_mm)
    return float(max(abs(float(vals.max()) - 1.0), abs(float(vals.min()) - 1.0)))


def fix_grid_pairing(fr, cols, rows, square_mm, calib):
    """左右角点配对后三维网格被明显拉歪时（棋盘格左右对称，右侧角点可能被镜像着配上，重投影误差照样很小）：
    把右侧角点在 4 种重排里各三角化一次，取「相邻角点三维间距最接近真实格子边长」的那种。失败返回 None。"""
    import traj_geom as tg
    _tc, ts = _modules()
    geo = ts.stereo_from_calib(calib)
    KL, DL, KR, DR = geo["KL"], geo["DL"], geo["KR"], geo["DR"]
    Rm, T = geo["Rmat"], geo["T"]
    L = np.asarray(fr.get("corners"), dtype=np.float64).reshape(-1, 2)
    Rraw = np.asarray(fr.get("corners_r"), dtype=np.float64).reshape(int(rows), int(cols), 2)
    best = None
    for k, g in enumerate([Rraw, Rraw[::-1, ::-1], Rraw[::-1, :], Rraw[:, ::-1]]):
        pts = np.ascontiguousarray(g.reshape(-1, 2))
        X, why = tg.triangulate(L, pts, KL, DL, KR, DR, Rm, T)
        if why:
            continue
        rms = tg.reproj_rms(X, L, pts, KL, DL, KR, DR, Rm, T)
        bad = grid_badness(X, cols, rows, square_mm)
        comb = float(rms[2])
        if best is None or (bad, comb) < best[0]:
            best = ((bad, comb), k, X, pts, comb)
    if best is None or best[0][0] > 0.35:
        return None
    _score, k, X, pts, comb = best
    return {"coords_mm": np.round(X, 4).tolist(), "corners_r": np.round(pts, 3).tolist(),
            "reproj_rms_px": round(comb, 3),
            "flip_r": ("原序", "整体倒序(180°)", "上下翻转", "左右翻转")[k],
            "grid_fixed": True}