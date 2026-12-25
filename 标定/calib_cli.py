# -*- coding: utf-8 -*-
"""双目相机标定 · 命令行版（第一版，2026-12-01）

为什么先做命令行：拍完照片第一件事是"这批图到底行不行、误差几个像素"。
命令行 30 秒给答案；界面等参数和口径都稳了再做（见 docs/decisions-相机标定程序.md D5/Q12）。

用法（py -3.11 已装 opencv-python 5.0 / numpy 2.2）：
    py -3.11 calib_cli.py --session "…\data\runs\20261201T1430_L1R2" --cols 9 --rows 6 --square 18
    py -3.11 calib_cli.py --left "…\20261201_1430_L" --right "…\20261201_1430_R" --cols 9 --rows 6 --square 18
    py -3.11 calib_cli.py --session … --exclude P0003,P0007     # 剔掉废片后整批重算
    py -3.11 calib_cli.py --session … --dry-run                 # 只检测角点，不标定

产出（默认写 <来源>/calib/）：
    calibration.json   给下游程序吃的真身（含世界坐标系说明、K、畸变、R、T、逐图误差）
    per_image.csv      每张图的重投影误差，按误差从大到小排，用来挑废片

几条不商量的口径：
  · 先单目后双目：双目标定时左/右内参**固定不动**（CALIB_FIX_INTRINSIC），
    否则双目标定会顺手把内参也拧一遍，你就再也说不清内参到底来自哪一步。
  · 删图 = 整批重算，不做增量。20 张图重算不到 1 秒，增量只会带来"算的到底是哪一批"的疑问。
  · 程序只报告、不自动淘汰照片：废片由人点掉。数据决策不交给程序（同采集台文档 §6.2 的口径）。
  · --side auto 只标"真有照片的那一侧"（单目会话就出单目结果），--side both 才强制两侧+双目。
    2026-12-16 实测：三个会话角点都 100% 检出，但两个单侧会话在旧 auto 下被当成双目、
    报"另一侧 0 张"而失败；这跟角点检测参数无关，是缺侧判定的 bug（见 D41）。
  · 检测器按"哪套认得出就用哪套"：逐张先试 SB(flags=0)，认不出再退回经典算法。两套算法翻正后
    同一张图的点只差 0.03 px，所以不因为"这张走了另一套算法"而剔照片；逐张用了哪套记在结果里。
  · 角点几何自检（默认开，--no-geo-check 可关）：角点按 rows×cols 排成网格，某点偏离左右
    （或上下）邻居的均值 > 3.0 px 即判离群。这种局部错位会把整批内参带偏、而 RMS 看不出来，
    所以整张照片挡在标定之外，并逐张报出是哪几个点错了多少。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from datetime import datetime

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:      # 被同目录脚本 import 时（check_synthetic / verify_calib）也能找到 grade
    sys.path.insert(0, HERE)
from grade import grade_for_payload, describe as describe_grade  # noqa: E402

SCHEMA = "dic-calibration/2"
IMG_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff")
L_NAMES, R_NAMES = ("left", "L", "左"), ("right", "R", "右")


# --------------------------------------------------------------- 小工具
def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def imread_gray(path):
    """中文路径必须走 imdecode：cv2.imread 在 Windows 的非 ASCII 路径上会直接返回 None
    （本项目的目录全是中文，这条是硬要求，不是洁癖）。"""
    try:
        buf = np.fromfile(path, dtype=np.uint8)
        if buf.size == 0:
            return None
        return cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
    except Exception:
        return None


def list_images(folder):
    if not folder or not os.path.isdir(folder):
        return []
    out = [os.path.join(folder, f) for f in os.listdir(folder)
           if f.lower().endswith(IMG_EXT)]
    return sorted(out, key=lambda p: natural_key(os.path.basename(p)))


def find_child(parent, names):
    for n in names:
        p = os.path.join(parent, n)
        if os.path.isdir(p):
            return p
    return None


def pair_key(path, side_hint):
    stem = os.path.splitext(os.path.basename(path))[0]
    stem = re.sub(r"_(L|R|left|right|左|右)$", "", stem, flags=re.I)
    return stem


def _norm_exclude(exclude):
    """剔除名单归一化：P0003 / P0003_L / P0003_R 都认成同一个 pair_key（小写）。
    所有查 --exclude 的地方只走这一个函数，免得一处剥后缀、一处没剥。"""
    return {re.sub(r"_(l|r|left|right|左|右)$", "", str(e).strip().lower())
            for e in (exclude or []) if str(e).strip()}


def parse_camera_map(session_dir):
    """从会话目录名里读相机编号：..._R0L2 表示 右=编号0、左=编号2；..._L1R2 则反过来。
    读不出来返回 {}（界面上显示"未记录"，不猜）。"""
    name = os.path.basename(os.path.normpath(session_dir or ""))
    m = re.search(r"[_-]([LR])(\d+)([LR])(\d+)$", name)
    if not m:
        return {}
    return {m.group(1): int(m.group(2)), m.group(3): int(m.group(4))}


def frame_seq(frame_key):
    """P0007_L -> 7（拿来排序、和 manifest 的 pair_seq 对得上）。"""
    m = re.search(r"(\d+)", frame_key or "")
    return int(m.group(1)) if m else None


def board_object_points(cols, rows, square_mm):
    obj = np.zeros((cols * rows, 3), np.float32)
    grid = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2)
    obj[:, :2] = grid * float(square_mm)
    return obj


# 角点几何自检的阈值：网格里某点与"邻居均值"差超过这个值（px）就判它离群。
# 3.0 px 前后空得很开——正常照片最大偏差 < 1.5 px，而角点局部错位是 8~25 px。
CORNER_DEV_TOL_PX = 3.0


def corner_geometry_check(corners, cols, rows, tol=CORNER_DEV_TOL_PX):
    """把角点按 rows×cols 排成网格，逐点跟"左右（或上下）邻居的均值"比，偏差大的判离群。

    规则（照已验证的算法，别改）：
      · (r,c) 满足 0<c<cols-1 —— 预测点 = (C[r,c-1] + C[r,c+1]) / 2（左右两点均值）
      · 否则 0<r<rows-1       —— 预测点 = (C[r-1,c] + C[r+1,c]) / 2（上下两点均值）
      · 否则（板子四个角的点）没有可靠邻居，跳过不判
    偏差 = 实测点与预测点的距离；> tol 判该点离群，整张照片不进标定。

    为什么值得这道闸：畸变/光照/局部反光会让检测器在少数点上"滑"到格子边上，
    这张照片的重投影误差只涨一点点，但整批内参会跟着偏；而 RMS 只告诉你"这批不太行"，
    说不出"是哪一张的哪几个点"。这道检查能直接点名到点。

    返回 (max_dev_px, outliers, detail)：
      max_dev_px —— 被判定点里的最大偏差（板角不参与）
      outliers   —— [[r,c], ...]，落盘契约的形状
      detail     —— [(r,c,dev), ...]，只给日志用（带具体偏差值）
    """
    grid = np.asarray(corners, dtype=np.float64).reshape(rows, cols, 2)
    max_dev = 0.0
    detail = []
    for r in range(rows):
        for c in range(cols):
            if 0 < c < cols - 1:
                pred = (grid[r, c - 1] + grid[r, c + 1]) / 2.0
            elif 0 < r < rows - 1:
                pred = (grid[r - 1, c] + grid[r + 1, c]) / 2.0
            else:
                continue                      # 板子四个角：没有可用的邻居，不判
            dev = float(np.hypot(*(grid[r, c] - pred)))
            if dev > max_dev:
                max_dev = dev
            if dev > tol:
                detail.append((r, c, dev))
    return max_dev, [[r, c] for r, c, _ in detail], detail


def detect_corners_sb(gray, pattern):
    """SB（Sector Based，亚像素一步到位，5.0 里最稳）。认不出来返回 None。

    ★ 踩过的坑（2026-12-01 实测，30 张仿真图）：findChessboardCornersSB 返回的角点顺序
      与经典算法**整体相反**——拿生成时的真值反投影去比，正序差 313 px、整体倒序差 0.18 px。
      单用 SB 时内参不受影响（整批一致翻转＝板子绕法向转 180°，等价解），
      但只要同一批图里两种检测器混用，两套顺序混在一起，标定就会烂掉且**看不出来**
      （RMS 可能不大，参数全偏）。所以这里一律翻回经典顺序，逐张只留一份角点（见 main 的检测段）。

    flags=0 就是 OpenCV 的默认组合。别再叠 EXHAUSTIVE|ACCURACY|NORMALIZE_IMAGE：20261209T163518
    左目 26 张实测，那套"更严"的组合只认出 6 张、flags=0 认出 24 张；且 flags=0 的角点与
    MATLAB detectCheckerboardPoints 的平均偏差 0.192 px，比经典+cornerSubPix(7,7) 的 0.225 px 还准。
    """
    try:
        ok, corners = cv2.findChessboardCornersSB(gray, pattern, flags=0)
        if ok:
            # OpenCV 5.0 的 calibrateCamera 只收 float32（Point2f），float64 会直接抛
            # "imagePoints1 should contain vector of vectors of points of type Point2f"
            return corners.reshape(-1, 2).astype(np.float32)[::-1].copy()
    except cv2.error:
        pass
    return None


def detect_corners_classic(gray, pattern):
    """经典 findChessboardCorners + cornerSubPix 亚像素细化。认不出来返回 None。"""
    flags2 = int(getattr(cv2, "CALIB_CB_ADAPTIVE_THRESH", 0)) | int(getattr(cv2, "CALIB_CB_NORMALIZE_IMAGE", 0))
    ok, corners = cv2.findChessboardCorners(gray, pattern, flags=flags2)
    if not ok:
        return None
    corners = cv2.cornerSubPix(
        gray, corners, (7, 7), (-1, -1),
        (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 40, 1e-4))
    return corners.reshape(-1, 2).astype(np.float32)


def detect_corners(gray, pattern, method="auto"):
    """返回 (corners, 用的哪种检测器)。method="SB"/"classic" 时只用那一种，认不出就是 (None, None)。

    默认 "auto"（先 SB，不行退回 classic）就是 calib_cli 逐张用的策略，也兼容老调用方
    （brightness_probe、check_synthetic）——它们拿到的仍是"能认出来就行"的结果。
    """
    if method in ("auto", "SB"):
        corners = detect_corners_sb(gray, pattern)
        if corners is not None:
            return corners, "SB"
        if method == "SB":
            return None, None
    corners = detect_corners_classic(gray, pattern)
    if corners is None:
        return None, None
    return corners, "classic"


def pick_sides(lf, rf, side, exclude):
    """按 --side 决定这一批要标哪几侧，返回 (want_sides, 提示行)。

    ★ auto 必须按"哪侧真有照片"来选，不能跟 both 一样写死 ("L","R")：
      采集台允许只拍一侧（session.json 的 capture.shot_mode = L 或 R），
      那种会话另一侧目录是空的。角点明明全检出了，却因为写入了 ("L","R")
      在单目标定段被判"另一侧 0 张"直接失败（2026-12-16 三个会话实测，D41）。

      · auto —— 有照片的侧才标；两侧都有就走双目，只有一侧就走单目。
      · both —— 强制两侧，缺侧按原来的错误提示处理（用户明确要双目，不该偷偷降级）。
      · L / R —— 只标指定侧。

    exclude 里被整对剔掉的照片不算"有照片"（用 pair_key 认，和 build_pairs 同一把尺子）。
    """
    ex = _norm_exclude(exclude)
    avail = {"L": [p for p in lf if pair_key(p, "L").lower() not in ex],
             "R": [p for p in rf if pair_key(p, "R").lower() not in ex]}
    if side == "both":
        return ("L", "R"), "强制两侧（--side both）"
    if side in ("L", "R"):
        return (side,), "只标 %s 侧（--side %s）" % (side, side)
    # auto
    have = tuple(s for s in ("L", "R") if avail[s])
    if not have:
        return (), "两侧都没有照片"
    note = "两侧都有照片，走双目" if len(have) == 2 else "只有 %s 侧有照片，按单目标定" % have[0]
    return have, note


def calibrate_mono(objs, imgs, size, extra_k3=False):
    """默认只解 k1、k2、p1、p2 四个畸变系数，k3 固定为 0。

    为什么：照片都拍在同一个距离、倾角又小的时候，k3 完全没有约束，
    求解器会拿它去凑误差 —— 实测同一批 12 张图，放开 k3 会得到 k2=-12、k3=600、
    fx 偏 1%（本该 0.05%）。MATLAB 标定 App 的默认也是"2 个径向 + 切向"，
    跟它对齐既更稳，也方便两边对结果。
    """
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 200, 1e-9)
    flags = 0 if extra_k3 else int(cv2.CALIB_FIX_K3)
    rms, K, D, rvecs, tvecs = cv2.calibrateCamera(objs, imgs, size, None, None,
                                                  flags=flags, criteria=crit)
    return float(rms), K, D.reshape(-1), rvecs, tvecs


def reproj_errors(objs, imgs, rvecs, tvecs, K, D):
    out = []
    for obj, img, rv, tv in zip(objs, imgs, rvecs, tvecs):
        proj, _ = cv2.projectPoints(obj, rv, tv, K, D)
        d = np.linalg.norm(proj.reshape(-1, 2) - img.reshape(-1, 2), axis=1)
        out.append(float(d.mean()))
    return out


def fx_crossval(objs, imgs, size):
    """留一法：每次去掉一张图重新标定，看 fx 抖多少。
    这一条直接对应用户的精度口径「fx 复测的相对标准差 ≤ 0.3%」。"""
    n = len(objs)
    if n < 5:
        return None
    fxs = []
    for k in range(n):
        o = [objs[j] for j in range(n) if j != k]
        i = [imgs[j] for j in range(n) if j != k]
        try:
            _, K, _, _, _ = cv2.calibrateCamera(o, i, size, None, None)
            fxs.append(float(K[0, 0]))
        except cv2.error:
            continue
    if len(fxs) < 3:
        return None
    mean = float(np.mean(fxs))
    std = float(np.std(fxs, ddof=1))
    return {"n": len(fxs), "fx_mean": mean, "fx_std": std,
            "fx_rel_std_pct": 100.0 * std / mean,
            "fx_range_pct": 100.0 * (max(fxs) - min(fxs)) / mean}


# --------------------------------------------------------------- 找图与配对
def discover(args):
    # 单目录模式：一个文件夹里平铺着一台相机的照片（手机拍的、别人给的都算）。
    # 这是"导入任意文件夹"的入口——不需要 raw\left、也不需要左右配对。
    if getattr(args, "single", None):
        d = os.path.abspath(args.single)
        if not os.path.isdir(d):
            sys.exit("[失败] 目录不存在：%s" % d)
        return d, "", None
    if args.left and args.right:
        return args.left, args.right, None
    session = os.path.abspath(args.session)
    if not os.path.isdir(session):
        sys.exit("[失败] 会话目录不存在：%s" % session)
    # 采集台的落盘结构：<会话>/raw/left, <会话>/raw/right
    for base in (os.path.join(session, "raw"), session):
        l, r = find_child(base, L_NAMES), find_child(base, R_NAMES)
        if l and r:
            return l, r, session
    # 工作台建的空文件夹结构：<根>/YYYYMMDD_HHMM_L 与 _R 两个并列目录
    parent = os.path.dirname(session.rstrip("\\/"))
    stem = os.path.basename(session.rstrip("\\/"))
    if re.search(r"[_-][LR]$", stem):
        core = stem[:-2]
        cand_l = [os.path.join(parent, core + s + "L") for s in ("_", "-")]
        cand_r = [os.path.join(parent, core + s + "R") for s in ("_", "-")]
        for cl, cr in zip(cand_l, cand_r):
            if os.path.isdir(cl) and os.path.isdir(cr):
                return cl, cr, session
    sys.exit("[失败] 在 %s 里找不到 left/right 两个图片目录（试过 raw\\left、left、_L/-L 并列）。\n"
             "       用 --left 与 --right 直接指路。" % session)


def build_pairs(left_files, right_files, exclude):
    """按 --exclude 剔废片再配左右对。剔的单位是**一对**：写 P0003 或 P0003_L 都剔掉左右两张。"""
    ex = _norm_exclude(exclude)
    def kept(p):
        return pair_key(p, "").lower() not in ex
    left_files = [p for p in left_files if kept(p)]
    right_files = [p for p in right_files if kept(p)]
    Lk = {pair_key(p, "L"): p for p in left_files}
    Rk = {pair_key(p, "R"): p for p in right_files}
    common = sorted(set(Lk) & set(Rk), key=natural_key)
    pairs = [(k, Lk[k], Rk[k]) for k in common]
    mode = "同名配对"
    if not pairs and left_files and right_files and len(left_files) == len(right_files):
        pairs = [(os.path.splitext(os.path.basename(a))[0], a, b)
                 for a, b in zip(left_files, right_files)]
        mode = "按顺序配对（两边文件名不同，请自行确认顺序一致）"
    return pairs, mode


# --------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser(description="双目相机标定（命令行版）")
    ap.add_argument("--session", help="采集会话目录（含 raw\\left、raw\\right）")
    ap.add_argument("--left"); ap.add_argument("--right")
    ap.add_argument("--cols", type=int, required=True, help="列方向内角点数")
    ap.add_argument("--rows", type=int, required=True, help="行方向内角点数")
    ap.add_argument("--square", type=float, required=True, help="方格边长（毫米）")
    ap.add_argument("--out", help="输出目录，默认 <来源>/calib")
    ap.add_argument("--exclude", default="", help="要剔掉的照片名（不带后缀），逗号分隔；"
                                                    "双目里剔的是整对，写 P0003 或 P0003_L 都一样")
    ap.add_argument("--flag-above", type=float, default=1.0, help="重投影误差超过这个值就打 ! 提示")
    ap.add_argument("--no-crossval", action="store_true", help="跳过留一法 fx 稳定性检查")
    ap.add_argument("--extra-k3", action="store_true",
                    help="额外解 k3（只在远近姿态都拍全了才开，否则会过拟合）")
    ap.add_argument("--dry-run", action="store_true", help="只检测角点")
    ap.add_argument("--board-note", default="",
                    help="这个尺寸是从哪儿来的（例如：板子印着 www.calib.io | 9x12 | Checker Size: 8 mm）")
    ap.add_argument("--single", metavar="DIR",
                    help="单目录模式：这个文件夹里的照片属于一台相机（自动按单目标定处理）")
    ap.add_argument("--side", choices=("auto", "L", "R", "both"), default="auto",
                    help="标哪一侧：auto=哪一侧够图就标哪一侧；L/R=只做该侧单目；both=强制双目")
    ap.add_argument("--detector", choices=("auto", "SB", "classic"), default="auto",
                    help="哪种角点检测器：auto=逐张先试 SB(flags=0)、认不出退回 classic（默认，"
                         "不因检测器不同而剔照片）；SB/classic=整批强制只用这一种")
    ap.add_argument("--no-geo-check", action="store_true",
                    help="关掉角点几何自检（默认开着）：关掉后只把偏差写进结果、不剔照片")
    args = ap.parse_args()

    ldir, rdir, session = discover(args)
    if args.single:
        args.side = "L"          # 单目录只有"一台相机"，按左目那一路走
        print("[模式] 单目录导入：%s（只做单目标定）" % os.path.abspath(args.single))
    exclude = [x for x in re.split(r"[,;，；\s]+", args.exclude or "") if x]
    lf, rf = list_images(ldir), list_images(rdir)
    pairs, pmode = build_pairs(lf, rf, exclude)
    print("[来源] 左 %d 张 / 右 %d 张 → 配成 %d 对（%s）" % (len(lf), len(rf), len(pairs), pmode))
    if exclude:
        print("[剔除] %s" % "、".join(exclude))
    if not lf and not rf:
        sys.exit("[失败] 左右两边都没有图片。检查 --session / --left / --right 指对了没有。")
    if not pairs:
        print("[提示] 两边没有配成对：按单侧模式继续，只做单目标定（不做双目外参）。")

    pattern = (args.cols, args.rows)
    objp = board_object_points(args.cols, args.rows, args.square)

    # ---- 角点检测：整批只留一种检测器 ----
    # SB 与经典算法的角点顺序整体相反（见 detect_corners_sb 的注释）。一批图里混用，
    # 标定会烂掉却看不出来：RMS 可能不大，参数全偏。所以先整批试 SB，再把 SB 没认出的
    # 整批试经典算法，最后只保留占比最多的那一种；另一种认出来的照片整批剔除，逐张报名字与原因。
    det = {}
    det_how = {}
    size = None
    want_sides, side_note = pick_sides(lf, rf, args.side, exclude)
    print("[方向] %s" % side_note)
    if not want_sides:
        sys.exit("[失败] 剔除后两侧都没有可标定的照片（--exclude 把全部照片都剔了？）")
    methods = ("SB", "classic") if args.detector == "auto" else (args.detector,)
    # 本批要检测的照片（先按 --exclude 剔掉人工点掉的废片），左右按 side 归位。
    # 这里跟 build_pairs 用同一把尺子：认 pair_key，所以剔掉的是整个瞬间的两张。
    _ex = _norm_exclude(exclude)
    pending = [(side, p) for side in want_sides for p in (lf if side == "L" else rf)
               if pair_key(p, side).lower() not in _ex]
    hits, hit_how, path_by_key, unreadable = {}, {}, {}, set()
    for method in methods:
        rest = []
        for side, p in pending:
            if p in unreadable:
                continue
            img = imread_gray(p)
            if img is None:
                unreadable.add(p)
                print("  [跳过] 读不出来：%s" % os.path.basename(p))
                continue
            if size is None:
                size = (img.shape[1], img.shape[0])
            elif (img.shape[1], img.shape[0]) != size:
                sys.exit("[失败] 图像尺寸不一致：%s 是 %dx%d，前面是 %dx%d"
                         % (os.path.basename(p), img.shape[1], img.shape[0], size[0], size[1]))
            corners, _ = detect_corners(img, pattern, method=method)
            if corners is None:
                rest.append((side, p))
                continue
            key = (side, pair_key(p, side))
            hits[key] = corners
            hit_how[key] = method
            path_by_key[key] = p
        pending = rest
    for side, p in pending:
        if p not in unreadable:
            print("  [没找到] %s（板子是否完整、是否反光/糊了？）" % os.path.basename(p))

    # 逐张只留一份角点：auto 下 SB(flags=0) 认得出就用 SB、认不出才用 classic。
    # **不因为"这张走了另一套算法"而剔照片**——两套算法翻正后同一张图的点只差 0.03 px，
    # 而"整批统一"会把 53 张扔成 41 张、双目可配对从 26 对掉到 17 对，亏得远。
    for (side, key), corners in hits.items():
        det.setdefault(side, {})[key] = corners
        det_how.setdefault(side, {})[key] = hit_how[(side, key)]
    counts = {m: sum(1 for v in hit_how.values() if v == m) for m in ("SB", "classic")}
    if args.detector == "auto":
        print("[检测器] 逐张 SB(flags=0) 优先、认不出退回 classic：SB %d 张 / classic %d 张"
              "（%d 张全部参与标定，不因检测器不同剔照片）"
              % (counts["SB"], counts["classic"], len(hits)))
    else:
        print("[检测器] 命令行强制整批只用 %s：命中 %d 张（这一套认不出的照片不参与标定）"
              % (args.detector, len(hits)))

    # ---- 角点几何自检：局部错位的照片挡在标定之外 ----
    checks = {}                      # (side, key) -> (max_dev_px, outliers, detail)
    for side in want_sides:
        for key in (det.get(side) or {}):
            checks[(side, key)] = corner_geometry_check(det[side][key], args.cols, args.rows)
    rejected = []                    # 只为日志与顶层 corner_rejected（不进标定）
    if not args.no_geo_check:
        for side, key in sorted(checks, key=lambda k: (k[0], natural_key(k[1]))):
            max_dev, outliers, detail = checks[(side, key)]
            if not outliers:
                continue
            rejected.append({"side": side,
                             "file": os.path.splitext(os.path.basename(path_by_key[(side, key)]))[0],
                             "max_dev_px": max_dev, "outliers": outliers, "detail": detail,
                             # 角点坐标也带上：这张照片没进 frames[]，页面要画它的错位点就只剩这一处来源
                             "corners": det[side][key]})
            det[side].pop(key, None)
            (det_how.get(side) or {}).pop(key, None)
    n_before = len(hits)
    n_after = sum(len(v) for v in det.values())

    print("[角点自检] 角点按 %d×%d 排成网格，逐点比左右（或上下）邻居均值，偏差 > %.1f px 判该点离群；"
          "板子四个角没有可靠邻居，不判" % (args.cols, args.rows, CORNER_DEV_TOL_PX))
    if args.no_geo_check:
        print("[角点自检] 已按 --no-geo-check 关闭：偏差只记录、不剔照片")
    elif rejected:
        print("[自检剔图] 下面 %d 张角点局部错位，已挡在标定之外：" % len(rejected))
        for it in rejected:
            print("   %s %-12s 最大偏差 %.1f px  离群点 %s"
                  % (it["side"], it["file"], it["max_dev_px"],
                     "、".join("(%d,%d)%.1fpx" % t for t in it["detail"])))
        print("       原因：这几个点跟左右/上下邻居的连线不共线（检测器沿格子边缘滑位），"
              "它的重投影误差只涨一点，却会把整批内参带偏；这种错位看 RMS 看不出来，只能逐点查。")
    else:
        print("[自检剔图] 没有照片被剔除：全部角点偏差都在 %.1f px 以内。" % CORNER_DEV_TOL_PX)
    print("[可用张数] %d → %d（几何自检剔掉 %d 张）" % (n_before, n_after, len(rejected)))
    print("[角点] 左 %d 张 / 右 %d 张 命中（共 %d×%d 内角点）"
          % (len(det.get("L", {})), len(det.get("R", {})), args.cols, args.rows))
    if args.dry_run:
        print("[dry-run] 不标定。")
        return 0

    # ---- 单目标定 ----
    mono = {}
    for side in want_sides:
        keys = [k for k in det.get(side, {})]
        if len(keys) < 3:
            sys.exit("[失败] %s 侧只检测到 %d 张，至少要 3 张（实用上要 15 张以上）" % (side, len(keys)))
        objs = [objp for _ in keys]
        imgs = [det[side][k] for k in keys]
        rms, K, D, rvecs, tvecs = calibrate_mono(objs, imgs, size, args.extra_k3)
        errs = reproj_errors(objs, imgs, rvecs, tvecs, K, D)
        cv = None if args.no_crossval else fx_crossval(objs, imgs, size)
        mono[side] = {"rms_px": rms, "K": K, "D": D, "files": keys, "errors": errs, "crossval": cv,
                      "corners": imgs, "rvecs": rvecs, "tvecs": tvecs, "how": det_how.get(side, {}),
                      "fx": float(K[0, 0]), "fy": float(K[1, 1]),
                      "cx": float(K[0, 2]), "cy": float(K[1, 2])}
        print("\n[单目 %s] 用 %d 张，整体 RMS %.4f px  fx=%.2f fy=%.2f cx=%.2f cy=%.2f"
              % (side, len(keys), rms, K[0, 0], K[1, 1], K[0, 2], K[1, 2]))
        print("          畸变 k1=%.5f k2=%.5f p1=%.6f p2=%.6f k3=%.5f" % tuple(D[:5]))
        if cv:
            print("          留一法 fx 相对标准差 %.3f%%（区间 %.3f%%）" %
                  (cv["fx_rel_std_pct"], cv["fx_range_pct"]))
            if cv["fx_rel_std_pct"] > 0.3:
                print("          [警告] fx 抖动超过 0.3%：姿态/距离不够散，或该剔废片了")
        if abs(D[1]) > 5 or abs(D[0]) > 1.5:
            print("          [警告] 畸变系数异常大（k1=%.3f k2=%.3f）："
                  "多半是同距离、小倾角的照片太多，改 --extra-k3 之外先补拍不同距离" % (D[0], D[1]))

    # ---- 双目标定（内参固定）----
    # 单侧模式（--side L/R，或这个会话只有一侧够图）不做双目：没有第二台相机就没有 R、T。
    both, pair_err = [], []
    s_rms = R = T = baseline = rot_deg = None
    if len(want_sides) == 2:
        both = [k for k, _, _ in pairs if k in det.get("L", {}) and k in det.get("R", {})]
        if len(both) < 3:
            sys.exit("[失败] 左右都检出角点的只有 %d 对，双目标定至少要 3 对（实用上 15 对以上）" % len(both))
        objs = [objp for _ in both]
        imgL = [det["L"][k] for k in both]
        imgR = [det["R"][k] for k in both]
        crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_COUNT, 200, 1e-9)
        s_rms, KL, DL, KR, DR, R, T, E, F = cv2.stereoCalibrate(
            objs, imgL, imgR,
            mono["L"]["K"], mono["L"]["D"].reshape(1, -1),
            mono["R"]["K"], mono["R"]["D"].reshape(1, -1),
            size, flags=cv2.CALIB_FIX_INTRINSIC, criteria=crit)
        T = T.reshape(3)
        baseline = float(np.linalg.norm(T))

        # 逐对双目误差：先解每对的左位姿，再用 R、T 推右位姿，各自投影回原图
        for k, o, il, ir in zip(both, objs, imgL, imgR):
            ok, rvL, tvL = cv2.solvePnP(o, il, mono["L"]["K"], mono["L"]["D"], flags=cv2.SOLVEPNP_ITERATIVE)
            Rm, _ = cv2.Rodrigues(rvL)
            rvR, _ = cv2.Rodrigues(R @ Rm)
            tvR = R @ tvL + T.reshape(3, 1)
            pL, _ = cv2.projectPoints(o, rvL, tvL, mono["L"]["K"], mono["L"]["D"])
            pR, _ = cv2.projectPoints(o, rvR, tvR, mono["R"]["K"], mono["R"]["D"])
            eL = float(np.linalg.norm(pL.reshape(-1, 2) - il.reshape(-1, 2), axis=1).mean())
            eR = float(np.linalg.norm(pR.reshape(-1, 2) - ir.reshape(-1, 2), axis=1).mean())
            pair_err.append({"pair": k, "err_L_px": eL, "err_R_px": eR})

        print("\n[双目] 用 %d 对，整体 RMS %.4f px" % (len(both), float(s_rms)))
        print("       基线 |T| = %.3f mm    T = [%.3f, %.3f, %.3f] mm" % (baseline, T[0], T[1], T[2]))
        print("       R = [[%.6f, %.6f, %.6f], [%.6f, %.6f, %.6f], [%.6f, %.6f, %.6f]]"
              % tuple(np.asarray(R).reshape(-1)))
        rot_deg = float(np.degrees(np.arccos(max(-1.0, min(1.0, (np.trace(R) - 1) / 2)))))
        print("       左右相对转角 = %.3f°（两台相机各自安装时 5~10° 很常见，"
              "这个数反映装配关系、**不能单独判好坏**；判好坏看基线稳定性与 RMS）" % rot_deg)
    else:
        print("\n[单目模式] 这次只标 %s 一侧（另一侧不参与），所以没有 R、T 与基线。"
              % "/".join(want_sides))

    # ---- 误差表（挑废片用）----
    rows = []
    for side in want_sides:
        for k, e in zip(mono[side]["files"], mono[side]["errors"]):
            rows.append({"side": side, "file": k, "err_px": e})
    rows.sort(key=lambda r: -r["err_px"])
    print("\n[逐图重投影误差]（从大到小；> %.2f px 打 !，优先怀疑这几张）" % args.flag_above)
    for r in rows[:15]:
        print("   %s %-10s %7.3f px %s" % (r["side"], r["file"], r["err_px"],
                                           "!" if r["err_px"] > args.flag_above else ""))
    if len(rows) > 15:
        print("   … 其余 %d 张见 per_image.csv" % (len(rows) - 15))
    if pair_err:
        worst_pair = sorted(pair_err, key=lambda r: -max(r["err_L_px"], r["err_R_px"]))[:5]
        print("[双目最差 5 对] " + "；".join("%s L%.2f/R%.2f" % (p["pair"], p["err_L_px"], p["err_R_px"])
                                            for p in worst_pair))

    # ---- 落盘 ----
    outdir = args.out or os.path.join(session or os.path.dirname(ldir), "calib")
    os.makedirs(outdir, exist_ok=True)
    # ---- 把"每张照片"的信息收成一张表（照片/相机/姿态/误差/角点，靠 frame_key 关联）----
    cam_map = parse_camera_map(session)
    rel = (lambda p: os.path.relpath(p, session).replace("\\", "/")) if session else (lambda p: os.path.basename(p))
    path_of = {}
    for side, files in (("L", lf), ("R", rf)):
        for p in files:
            path_of.setdefault((side, pair_key(p, side)), p)
    # 人工剔除的废片（--exclude）：它们不进 frames[]（不参与标定），但结果里必须留名 ——
    # 重新打开数据处理页时要能看到这些照片「已删除」并放在列表最下面，而不是凭空消失。
    # 2026-12-15 加的字段；老结果没有也不影响（页面按缺省空数组处理）。
    _ex_pairs = _norm_exclude(exclude)
    excluded_frames = []
    for side, files in (("L", lf), ("R", rf)):
        for p in files:
            k = pair_key(p, side)
            if k.lower() not in _ex_pairs:
                continue
            excluded_frames.append({
                "file": rel(p),
                "frame_key": os.path.splitext(os.path.basename(p))[0],
                "pair_key": k,
                "side": side,
                "camera_index": cam_map.get(side),
                "pair_seq": frame_seq(k),
                "reason": "excluded",
            })
    excluded_frames.sort(key=lambda f: (f["side"], f["pair_seq"] or 0))
    frames = []
    for side in want_sides:
        for i, k in enumerate(mono[side]["files"]):
            p = path_of.get((side, k))
            # 角点几何自检结论（每张都写，关掉闸门时同样写，供页面/附录显示"这张的点齐不齐"）
            max_dev, outliers, _ = checks.get((side, k), (0.0, [], []))
            frames.append({
                "file": rel(p) if p else None,
                # frame_key 必须**每张照片唯一**（带 _L/_R 后缀）；pair_key 才是左右配对用的（不带后缀）
                "frame_key": os.path.splitext(os.path.basename(p))[0] if p else k,
                "pair_key": k,
                "side": side,
                "camera_index": cam_map.get(side),
                "pair_seq": frame_seq(k),
                "used": True,
                "detector": (mono[side]["how"] or {}).get(k),
                "pose": {"rvec": [float(x) for x in np.asarray(mono[side]["rvecs"][i]).reshape(-1)],
                         "tvec": [float(x) for x in np.asarray(mono[side]["tvecs"][i]).reshape(-1)]},
                "reproj_err_px": float(mono[side]["errors"][i]),
                "corner_check": {"max_dev_px": max_dev, "outliers": outliers, "ok": not outliers},
                "corners": [[float(x), float(y)] for x, y in np.asarray(mono[side]["corners"][i]).reshape(-1, 2)],
            })
    frames.sort(key=lambda f: (f["side"], f["pair_seq"] or 0))

    payload = {
        "schema": SCHEMA,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": {"session": session, "left_dir": ldir, "right_dir": rdir,
                   "excluded": exclude, "pairing": pmode,
                   "side_mode": ("stereo" if len(want_sides) == 2 else "mono-" + want_sides[0]),
                   "camera_index": cam_map,
                   # 这批走的是哪套检测器策略、逐张分别用了哪套（每张的结论在 frames[].detector 里）
                   "detector": args.detector,
                   "detector_counts": {m: counts.get(m, 0) for m in ("SB", "classic")},
                   # 不因"检测器不同"剔照片：auto 下恒为空数组（字段留着，免得下游改形状）
                   "detector_dropped": []},
        "board": {"cols": args.cols, "rows": args.rows, "square_mm": float(args.square),
                  "outer_mm": [round((args.cols + 1) * float(args.square), 3),
                               round((args.rows + 1) * float(args.square), 3)],
                  "source": "manual-input",
                  "given": {"cols": args.cols, "rows": args.rows, "square_mm": float(args.square),
                            "how": "命令行参数 --cols / --rows / --square（手工输入）",
                            "note": args.board_note}},
        "image_size": list(size),
        "world_frame": {
            "board": "原点=第 1 个内角点（左上）；X 沿列方向（向右）、Y 沿行方向（向下）、Z 垂直板面向外；单位 mm",
            "camera": "双目坐标系以左相机光心为原点，X 向右、Y 向下、Z 指向景物（OpenCV 约定）；单位 mm",
            "stereo_extrinsics": "X_right = R @ X_left + T；基线 = ||T||",
        },
        "mono": {s: {"camera_index": cam_map.get(s),
                     "fx": mono[s]["fx"], "fy": mono[s]["fy"], "cx": mono[s]["cx"], "cy": mono[s]["cy"],
                     "dist": [float(x) for x in mono[s]["D"][:5]],
                     "rms_px": mono[s]["rms_px"],
                     "used_files": mono[s]["files"],
                     "per_image_err_px": mono[s]["errors"],
                     "fx_crossval": mono[s]["crossval"]} for s in want_sides},
        "stereo": ({"R": np.asarray(R).tolist(), "T_mm": T.tolist(), "baseline_mm": baseline,
                    "rms_px": float(s_rms), "rel_rotation_deg": rot_deg,
                    "used_pairs": both, "per_pair_err_px": pair_err}
                   if len(want_sides) == 2 else None),
        "frames": frames,
        # 人工剔除的照片只留名字与所属配对（不参与标定，所以没有误差/姿态）。
        "excluded_frames": excluded_frames,
        # 被角点几何自检挡在标定之外的照片（默认开着闸门；关掉时为空）。
        # 这些照片不在 frames[] 里，所以它们自己的角点坐标也在这儿带一份（同 frames[].corners 的格式与精度），
        # 页面才能把错位点画在照片上。
        "corner_rejected": [{"file": it["file"], "side": it["side"],
                             "max_dev_px": it["max_dev_px"], "outliers": it["outliers"],
                             "corners": [[float(x), float(y)]
                                         for x, y in np.asarray(it["corners"]).reshape(-1, 2)]}
                            for it in rejected],
        "quality": {"side_mode": ("stereo" if len(want_sides) == 2 else "mono-" + want_sides[0]),
                    "used_frames": len(frames),
                    "excluded": [f["frame_key"] for f in excluded_frames],
                    "excluded_pairs": sorted(_ex_pairs),
                    "geo_rejected": len(rejected),
                    "used_pairs": len(both),
                    **{("used_" + s): len(mono[s]["files"]) for s in want_sides},
                    **{("fx_rel_std_pct_" + s): (mono[s]["crossval"] or {}).get("fx_rel_std_pct")
                       for s in want_sides}},
    }
    # 档位：拿刚拼好的 payload 判（metric 口径在 grade.py，别在这里重算一遍 RMS）
    payload["grade"] = grade_for_payload(payload)
    print("\n[档位] %s" % describe_grade(payload["grade"]))

    jpath = os.path.join(outdir, "calibration.json")
    with open(jpath, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    cpath = os.path.join(outdir, "per_image.csv")
    with open(cpath, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["side", "file", "err_px", "flag"])
        w.writeheader()
        for r in rows:
            w.writerow({**r, "flag": "!" if r["err_px"] > args.flag_above else ""})
    print("\n[落盘] %s" % jpath)
    print("[落盘] %s" % cpath)
    print("[提示] 挑掉废片后重跑同一条命令（或加 --exclude 那几张），整批重算即可。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
