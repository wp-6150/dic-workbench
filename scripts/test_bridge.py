# -*- coding: utf-8 -*-
"""实验五 · 挠度对比的合成真值自检（不起服务、不碰真数据）：

造一台假的双目相机（内参、外参已知）和一块 7×5 内角点、每格 3 mm 的棋盘格，
按透视关系画出每一级的左右照片，让板子按已知毫米数往下移；然后跑 bridge_core.analyze，
验：① 相机挠度回到真值；② 与手填的百分表读数的差值/相对误差算得对；③ 没用的级被排除；
④ 表读数反向（向下读数变小）时取负号；⑤ 导出的 .xlsx 结构完整、内容对得上。

用法：  .venv/Scripts/python.exe scripts/test_bridge.py
"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
import bridge_core  # noqa: E402
import bridge_export  # noqa: E402

W, H = 960, 640
FX, FY, CX, CY = 900.0, 900.0, 480.0, 320.0
BASELINE = 60.0
COLS, ROWS, SQ = 7, 5, 3.0
Z0 = 230.0
S = 48            # 纹理里每格多少像素
M = 2             # 四周留几格白边（检出棋盘格要靠它）
PHASES = ["load"] * 6 + ["unload"] * 3
TRUE = [0.0, 0.3, 0.6, 0.9, 1.2, 1.5, 1.0, 0.5, 0.0]      # 已知下挠量 mm
DIAL0 = 0.50                                            # 空载表读数 mm
GAUGE_ERR = [0.0, 0.01, 0.0, -0.01, 0.0, 0.01, 0.0, -0.01, 0.0]


def make_board_texture():
    tw = (COLS + 1 + 2 * M) * S
    th = (ROWS + 1 + 2 * M) * S
    tex = np.full((th, tw), 255, np.uint8)
    for i in range(COLS + 1):
        for j in range(ROWS + 1):
            if (i + j) % 2 == 0:
                y0, x0 = (M + j) * S, (M + i) * S
                tex[y0:y0 + S, x0:x0 + S] = 0
    return tex


def project(pts, side):
    pts = np.asarray(pts, dtype=float)
    if side == "R":
        pts = pts + np.array([-BASELINE, 0.0, 0.0])
    u = FX * pts[:, 0] / pts[:, 2] + CX
    v = FY * pts[:, 1] / pts[:, 2] + CY
    return np.stack([u, v], axis=1)


def render(tex, d):
    x0 = -(COLS - 1) * SQ / 2.0
    y0 = -(ROWS - 1) * SQ / 2.0
    xa = x0 - (1 + M) * SQ
    ya = y0 - (1 + M) * SQ + d
    xb = xa + tex.shape[1] / S * SQ
    yb = ya + tex.shape[0] / S * SQ
    plane = [(xa, ya, Z0), (xb, ya, Z0), (xb, yb, Z0), (xa, yb, Z0)]
    th, tw = tex.shape
    src = np.float32([[0, 0], [tw, 0], [tw, th], [0, th]])
    out = {}
    for side in ("L", "R"):
        dst = project(plane, side).astype(np.float32)
        Hm = cv2.getPerspectiveTransform(src, dst)
        out[side] = cv2.warpPerspective(tex, Hm, (W, H), flags=cv2.INTER_LINEAR,
                                        borderMode=cv2.BORDER_CONSTANT, borderValue=255)
    return out


def make_calib():
    mono = {"fx": FX, "fy": FY, "cx": CX, "cy": CY, "dist": [0.0, 0.0, 0.0, 0.0, 0.0], "rms_px": 0.1}
    return {"image_size": [W, H],
            "board": {"cols": 11, "rows": 8, "square_mm": 10.0},
            "mono": {"L": dict(mono), "R": dict(mono)},
            "stereo": {"R": np.eye(3).tolist(), "T_mm": [-BASELINE, 0.0, 0.0],
                       "baseline_mm": BASELINE, "rms_px": 0.1}}


def build_session(base):
    ld, rd = os.path.join(base, "raw", "left"), os.path.join(base, "raw", "right")
    os.makedirs(ld, exist_ok=True)
    os.makedirs(rd, exist_ok=True)
    tex = make_board_texture()
    for k, d in enumerate(TRUE):
        imgs = render(tex, d)
        for side, folder in (("L", ld), ("R", rd)):
            path = os.path.join(folder, "P%04d_%s.png" % (k + 1, side))
            ok, buf = cv2.imencode(".png", imgs[side])
            assert ok
            buf.tofile(path)


def make_rows(reverse=False):
    rows = []
    for k, d in enumerate(TRUE):
        dial = DIAL0 + (GAUGE_ERR[k] if not reverse else -GAUGE_ERR[k])
        if reverse:
            dial = DIAL0 - d + GAUGE_ERR[k]
        else:
            dial = DIAL0 + d + GAUGE_ERR[k]
        rows.append({"pair": "P%04d" % (k + 1), "phase": PHASES[k],
                     "load": None if k == 0 else 5.0 * min(k, 5) if k <= 5 else None,
                     "dial": round(dial, 3), "use": True})
    return rows


def main():
    fails = []

    def chk(name, cond, detail=""):
        print(("[通过] " if cond else "[失败] ") + name + ("  " + detail if detail else ""))
        if not cond:
            fails.append(name)

    base = tempfile.mkdtemp(prefix="bridge_test_")
    try:
        build_session(base)
        calib = make_calib()
        rows = make_rows()
        res = bridge_core.analyze(base, calib, COLS, ROWS, SQ, rows_in=rows, ref_pair="P0001", dial_dir=1)
        st = res["stages"]
        chk("9 级全部算成", len(st) == 9 and all(r["ok"] for r in st), "ok=%d" % sum(1 for r in st if r["ok"]))
        worst = 0.0
        for r, d in zip(st, TRUE):
            worst = max(worst, abs(r["cam_down_mm"] - d))
        chk("相机挠度回到已知真值（误差 < 0.05 mm）", worst < 0.05, "最大误差 %.4f mm" % worst)
        chk("0 点（空载）挠度为 0", abs(st[0]["cam_down_mm"]) < 1e-6, str(st[0]["cam_down_mm"]))
        okdiff = True
        for r in st:
            dd = round(r["dial_mm"] - DIAL0, 4)
            if abs(r["dial_disp_mm"] - dd) > 1e-6: okdiff = False
            if abs(r["diff_mm"] - round(r["cam_down_mm"] - dd, 4)) > 1e-6: okdiff = False
            if abs(dd) >= 0.05:
                if r["rel_pct"] is None:
                    okdiff = False
                else:
                    want = round(abs(r["diff_mm"]) / abs(dd) * 100.0, 2)
                    if abs(r["rel_pct"] - want) > 1e-6: okdiff = False
            elif r["rel_pct"] is not None:
                okdiff = False
        chk("表位移 / 差值 / 相对误差按定义算对", okdiff)
        s = res["summary"]
        chk("摘要：参与对比 8 级、最大绝对差值对得上",
            s["n_compared"] == 8 and abs(s["max_abs_diff_mm"] - max(abs(r["diff_mm"]) for r in st[1:])) < 1e-9,
            str(s))
        chk("阶段标签：前 6 级加载、后 3 级卸载",
            [r["phase_label"] for r in st] == ["加载"] * 6 + ["卸载"] * 3)

        # 没用的一级 → 不参与对比
        rows2 = make_rows()
        rows2[3]["use"] = False
        res2 = bridge_core.analyze(base, calib, COLS, ROWS, SQ, rows_in=rows2, ref_pair="P0001")
        r3 = res2["stages"][3]
        chk("取消勾选的级不参与计算", (not r3["ok"]) and r3["why"] == "这一级没参与计算" and res2["summary"]["n_compared"] == 7,
            "n_compared=%s" % res2["summary"]["n_compared"])

        # 表读数方向反过来（向下挠读数变小）
        rows3 = make_rows(reverse=True)
        res3 = bridge_core.analyze(base, calib, COLS, ROWS, SQ, rows_in=rows3, ref_pair="P0001", dial_dir=-1)
        r5 = res3["stages"][5]
        chk("表读数反向时（读数随下挠变小）表位移仍为正", abs(r5["dial_disp_mm"] - TRUE[5]) <= 0.011,
            "dial_disp=%.4f 真值=%.2f" % (r5["dial_disp_mm"], TRUE[5]))

        # 标定给的外参和照片对不上（模拟标定过期）→ 用本次照片 + 标定内参重解外参
        bad = make_calib()
        ang = np.radians(3.0)
        bad["stereo"]["R"] = [[float(np.cos(ang)), 0.0, float(np.sin(ang))], [0.0, 1.0, 0.0],
                               [float(-np.sin(ang)), 0.0, float(np.cos(ang))]]
        bad["stereo"]["T_mm"] = [-150.0, 10.0, 5.0]
        bad["stereo"]["baseline_mm"] = float(np.linalg.norm(bad["stereo"]["T_mm"]))
        res4 = bridge_core.analyze(base, bad, COLS, ROWS, SQ, rows_in=make_rows(), ref_pair="P0001")
        worst4 = max(abs(r["cam_down_mm"] - d) for r, d in zip(res4["stages"], TRUE))
        chk("标定外参与照片对不上时：改用本次照片重解外参并算出挠度",
            res4.get("extrinsic_resolved") is True and "重解外参" in (res4.get("extrinsic_note") or "")
            and worst4 < 0.05, "重解后最大误差 %.4f mm" % worst4)

        # 左右内参可以分别改用另两次单目标定的结果（只借 mono.L / mono.R）
        ld, rd = os.path.join(base, "monoL"), os.path.join(base, "monoR")
        os.makedirs(os.path.join(ld, "calib")); os.makedirs(os.path.join(rd, "calib"))
        base_cal = make_calib()
        ml = dict(base_cal["mono"]["L"]); ml["fx"] = 1234.5
        mr = dict(base_cal["mono"]["R"]); mr["fx"] = 2345.5
        with open(os.path.join(ld, "calib", "calibration.json"), "w", encoding="utf-8") as f:
            json.dump({"image_size": base_cal["image_size"], "mono": {"L": ml}}, f)
        with open(os.path.join(rd, "calib", "calibration.json"), "w", encoding="utf-8") as f:
            json.dump({"image_size": base_cal["image_size"], "mono": {"R": mr}}, f)
        c3, note3 = bridge_core.overlay_intrinsics(base_cal, ld, rd)
        chk("左右内参可分别换成另两次单目标定（只借 mono.L / mono.R）",
            c3["mono"]["L"]["fx"] == 1234.5 and c3["mono"]["R"]["fx"] == 2345.5
            and "左相机" in note3 and "右相机" in note3, note3)
        try:
            bridge_core.overlay_intrinsics(base_cal, rd, None)
            chk("内参来源里没有对应那一侧（mono.L）会被挡下", False)
        except ValueError as e:
            chk("内参来源里没有对应那一侧（mono.L）会被挡下", "mono.L" in str(e), str(e)[:60])

        # 导出 xlsx
        data, fname = bridge_export.export_xlsx(dict(res, session="合成会话", calib_session="合成标定"))
        z = zipfile.ZipFile(io.BytesIO(data))
        names = z.namelist()
        xml_ok = True
        for n in names:
            try:
                ET.fromstring(z.read(n))
            except Exception:
                xml_ok = False
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        wb = z.read("xl/workbook.xml").decode("utf-8")
        chk("Excel 是合法 zip、每份 XML 都能解析", xml_ok and "[Content_Types].xml" in names and "xl/workbook.xml" in names)
        chk("Excel 两张表：逐级对照 / 说明，且写着 9 级的正常",
            "逐级对照" in wb and "说明" in wb and sheet.count("正常") == 9 and "相机挠度(mm)" in sheet,
            "正常×%d" % sheet.count("正常"))
        chk("导出文件名带会话名", fname == "挠度对比_合成会话.xlsx", fname)

        # 错误提示
        try:
            bridge_core.analyze(base, calib, COLS, ROWS, SQ, rows_in=make_rows(), ref_pair="P9999")
            chk("0 点选不存在的照片会报中文错", False)
        except ValueError as e:
            chk("0 点选不存在的照片会报中文错", "0 点" in str(e), str(e)[:60])
        try:
            bridge_export.export_xlsx({"stages": []})
            chk("没算过就导出会被挡住", False)
        except ValueError as e:
            chk("没算过就导出会被挡住", "计算对比" in str(e), str(e))
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print("" )
    if fails:
        print("[结果] %d 项没通过：%s" % (len(fails), "、".join(fails)))
        return 1
    print("[结果] 挠度对比合成真值自检全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
