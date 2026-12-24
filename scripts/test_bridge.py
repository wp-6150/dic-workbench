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
import bridge_probe  # noqa: E402

W, H = 1280, 960
FX, FY, CX, CY = 2500.0, 2500.0, 640.0, 480.0
BASELINE = 60.0
COLS, ROWS, SQ = 7, 5, 3.0
Z0 = 230.0
X_CENTER = 23.9   # 棋盘格中心放在物方 X=+23.9 mm：左右相机都能拍到（和实拍里板在画面右侧一样）
S = 48            # 纹理里每格多少像素
M = 2             # 四周留几格白边（检出棋盘格要靠它）
PHASES = ["load"] * 6 + ["unload"] * 3
TRUE = [0.0, 0.3, 0.6, 0.9, 1.2, 1.5, 1.0, 0.5, 0.0]      # 已知下挠量 mm
DIAL0 = 0.50                                            # 空载表读数 mm
GAUGE_ERR = [0.0, 0.01, 0.0, -0.01, 0.0, 0.01, 0.0, -0.01, 0.0]


BG, PAPER, WHITE_SQ, BLACK_SQ, PROBE_V = 40, 150, 185, 10, 250
PROBE_X = X_CENTER + 4.09   # 测头（探杆）物方横坐标 mm：靠第 5 列（0 基 4）
PROBE_Y0, PROBE_Y1 = 17.5, 33.0   # 探杆上下端（物方 y，mm，向下为正）：在棋盘格下方，约 169 px 长


def make_board_texture():
    tw = (COLS + 1 + 2 * M) * S
    th = (ROWS + 1 + 2 * M) * S
    tex = np.full((th, tw), PAPER, np.uint8)
    for i in range(COLS + 1):
        for j in range(ROWS + 1):
            y0, x0 = (M + j) * S, (M + i) * S
            tex[y0:y0 + S, x0:x0 + S] = BLACK_SQ if (i + j) % 2 == 0 else WHITE_SQ
    return tex


def project(pts, side):
    pts = np.asarray(pts, dtype=float)
    if side == "R":
        pts = pts + np.array([-BASELINE, 0.0, 0.0])
    u = FX * pts[:, 0] / pts[:, 2] + CX
    v = FY * pts[:, 1] / pts[:, 2] + CY
    return np.stack([u, v], axis=1)


def render(tex, d, probe=True):
    x0 = -(COLS - 1) * SQ / 2.0
    y0 = -(ROWS - 1) * SQ / 2.0
    xa = X_CENTER + x0 - (1 + M) * SQ
    ya = y0 - (1 + M) * SQ + d
    xb = xa + tex.shape[1] / S * SQ
    yb = ya + tex.shape[0] / S * SQ
    plane = [(xa, ya, Z0), (xb, ya, Z0), (xb, yb, Z0), (xa, yb, Z0)]
    th, tw = tex.shape
    src = np.float32([[0, 0], [tw, 0], [tw, th], [0, th]])
    out = {}
    ss = 3      # 3 倍超采样再缩回来，免得斜边混叠把角点位置带偏
    for side in ("L", "R"):
        dst = project(plane, side).astype(np.float32) * ss
        Hm = cv2.getPerspectiveTransform(src, dst)
        img = cv2.warpPerspective(tex, Hm, (W * ss, H * ss), flags=cv2.INTER_LINEAR,
                                  borderMode=cv2.BORDER_CONSTANT, borderValue=BG)
        if probe:
            # 假测头：一根竖直的亮金属杆（中间断一小段，像实拍被夹子挡断一样），固定在物方不动
            px = float(project([(PROBE_X, 0.0, Z0)], side)[0, 0]) * ss
            v0 = float(project([(PROBE_X, PROBE_Y0, Z0)], side)[0, 1]) * ss
            v1 = float(project([(PROBE_X, PROBE_Y1, Z0)], side)[0, 1]) * ss
            vm = v0 + (v1 - v0) * 0.55
            hw = 6 * ss
            cv2.rectangle(img, (int(round(px - hw)), int(round(v0))), (int(round(px + hw)), int(round(vm)) - 1), PROBE_V, -1)
            cv2.rectangle(img, (int(round(px - hw)), int(round(vm)) + 14 * ss), (int(round(px + hw)), int(round(v1))), PROBE_V, -1)
        out[side] = cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA)
    return out


def make_calib():
    mono = {"fx": FX, "fy": FY, "cx": CX, "cy": CY, "dist": [0.0, 0.0, 0.0, 0.0, 0.0], "rms_px": 0.1}
    return {"image_size": [W, H],
            "board": {"cols": 11, "rows": 8, "square_mm": 10.0},
            "mono": {"L": dict(mono), "R": dict(mono)},
            "stereo": {"R": np.eye(3).tolist(), "T_mm": [-BASELINE, 0.0, 0.0],
                       "baseline_mm": BASELINE, "rms_px": 0.1}}


def build_session(base, probe=True):
    ld, rd = os.path.join(base, "raw", "left"), os.path.join(base, "raw", "right")
    os.makedirs(ld, exist_ok=True)
    os.makedirs(rd, exist_ok=True)
    tex = make_board_texture()
    for k, d in enumerate(TRUE):
        imgs = render(tex, d, probe=probe)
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

        # —— 测头识别 + 三列反距离加权 ——
        st0 = st[0]
        pr = st0.get("probe") or {}
        chk("测头识别：给出外接框与中心坐标",
            pr.get("ok") is True and len(pr.get("bbox") or []) == 4 and len(pr.get("center") or []) == 2,
            "center=%s bbox=%s" % (pr.get("center"), pr.get("bbox")))
        cp = st0.get("column_pick") or {}
        cds = st0.get("columns") or []
        chk("中心列 = 测头上方最近内角点所在列（第 5 列 / 0 基 4），取它和左右相邻共三列",
            cp.get("ok") is True and cp.get("center_col") == 4 and cp.get("selected") == [3, 4, 5]
            and cp.get("missing") == [] and len(cds) == 3,
            "center_col=%s selected=%s" % (cp.get("center_col"), cp.get("selected")))
        chk("每列返回全部角点坐标、序号、平均值、距离、权重、该列位移",
            all(len(c.get("corners_px") or []) == ROWS and len(c.get("corner_indices") or []) == ROWS
                and c.get("mean_u") is not None and c.get("weight") is not None and c.get("down_mm") is not None
                for c in cds))
        wsum = sum(c["weight"] for c in cds)
        center_c = [c for c in cds if c["role"] == "center"][0]
        chk("权重归一化为 1，离测头越近权重越大（中心列最重）",
            abs(wsum - 1.0) < 0.002 and center_c["weight"] == max(c["weight"] for c in cds),
            "w=%s" % [c["weight"] for c in cds])
        px0 = pr["center"][0]
        chk("水平距离 = |该列平均横坐标 − 测头中心横坐标|",
            all(abs(c["distance_px"] - abs(c["mean_u"] - px0)) < 0.05 for c in cds),
            str([(c["mean_u"], c["distance_px"]) for c in cds]))

        # —— 边界情况（直接测 bridge_probe 的纯函数）——
        bp = bridge_probe
        pbad = bp.detect_probe(np.full((300, 400), 30, np.uint8))
        chk("测头识别失败：返回 ok=False 与明确原因", pbad.get("ok") is False and bool(pbad.get("reason")), str(pbad.get("reason")))
        pts = np.array([[100 + c * 20.0, 100 + r * 20.0] for r in range(5) for c in range(7)], float)
        pk = bp.pick_columns(pts, 7, 5, [160.0, 50.0])
        chk("测头上方没有内角点：返回 no_corner_above 与原因",
            pk.get("ok") is False and pk.get("status") == "no_corner_above" and bool(pk.get("reason")), str(pk)[:80])
        pk2 = bp.pick_columns(pts, 7, 5, [160.0, 250.0])
        chk("测头在板下方：中心列取最近内角点所在列", pk2.get("ok") and pk2.get("center_col") == 3 and pk2.get("selected") == [2, 3, 4])
        pk3 = bp.pick_columns(pts, 7, 5, [100.0, 250.0])
        chk("中心列贴画面左边：缺左邻列，只用中心列与右邻列（状态标注缺列）",
            pk3.get("ok") and pk3.get("center_col") == 0 and pk3.get("selected") == [0, 1]
            and pk3.get("missing") == ["left"] and pk3.get("status") == "ok_missing_left", str(pk3.get("missing")))
        pk4 = bp.pick_columns(pts, 7, 5, [220.0, 250.0])
        chk("中心列贴画面右边：缺右邻列",
            pk4.get("ok") and pk4.get("center_col") == 6 and pk4.get("selected") == [5, 6]
            and pk4.get("missing") == ["right"] and pk4.get("status") == "ok_missing_right", str(pk4.get("missing")))
        pts_m = np.array([[240 - c * 20.0, 100 + r * 20.0] for r in range(5) for c in range(7)], float)
        pkm = bp.pick_columns(pts_m, 7, 5, [240.0, 250.0])
        chk("角点列序在画面里左右镜像时，缺列仍按画面左右标注",
            pkm.get("ok") and pkm.get("center_col") == 0 and pkm.get("missing") == ["right"], str(pkm.get("missing")))
        dxs, ws = bp.distance_weights([100.0, 120.0], 100.0)
        chk("某列与测头横坐标重合：该列独占权重", abs(ws[0] - 1.0) < 1e-9 and abs(ws[1]) < 1e-9)
        _, ws2 = bp.distance_weights([160.0, 180.0], 170.0)
        chk("等距两列权重各半、归一化为 1", abs(ws2[0] - 0.5) < 1e-9 and abs(ws2[1] - 0.5) < 1e-9)
        _, ws3 = bp.distance_weights([10.0, 20.0], 0.0)
        chk("权重是平方反比（非线性）：距离 2:1 时权重 4:1（0.8 / 0.2），不是线性的二比一",
            abs(ws3[0] - 0.8) < 1e-9 and abs(ws3[1] - 0.2) < 1e-9, str(ws3))
        cds5 = st[5]["columns"]
        dd5 = [max(c["distance_px"], 1e-9) for c in cds5]
        tot5 = sum(1.0 / (x * x) for x in dd5)
        chk("返回的归一化权重与平方反比公式一致",
            all(abs(c["weight"] - round((1.0 / (x * x)) / tot5, 4)) <= 0.0002 for c, x in zip(cds5, dd5)),
            str([(c["distance_px"], c["weight"]) for c in cds5]))

        # —— 标注图（页面显示用）：每级带整幅 + 局部放大 JPEG data URL，且给出所求点 x 与 I1..In 交点表 ——
        anns = [r.get("annot") for r in st]
        chk("每级都带标注图：整幅 + 局部放大（JPEG data URL）",
            all(a and a.get("ok") and str(a.get("png", "")).startswith("data:image/jpeg;base64,")
                and str(a.get("zoom", "")).startswith("data:image/jpeg;base64,") for a in anns),
            "png 字符数 %s" % [len(a.get("png") or "") for a in anns][:3])
        a0 = anns[0] or {}
        tg = a0.get("target") or {}
        chk("标注图带所求点 x（垂线与离测头最近一行网格线的交点，mm）与从上到下的交点 I1..I5",
            abs(tg.get("x_mm", -99) - 13.09) < 0.15
            and [it["id"] for it in a0.get("I") or []] == ["I1", "I2", "I3", "I4", "I5"]
            and all(a0["I"][i]["v"] < a0["I"][i + 1]["v"] for i in range(4)), "target=%s" % tg)

        # 整场没有测头 → 逐级给 probe_failed 与原因
        base2 = tempfile.mkdtemp(prefix="bridge_noprobe_")
        try:
            build_session(base2, probe=False)
            res5 = bridge_core.analyze(base2, calib, COLS, ROWS, SQ, rows_in=make_rows(), ref_pair="P0001")
            r5b = res5["stages"][1]
            chk("整场认不出测头：逐级 probe_failed、写明原因，不计入结果",
                (not r5b["ok"]) and r5b["status"] == "probe_failed" and "测头识别失败" in r5b["why"]
                and res5["summary"]["n_probe_failed"] == 9,
                "why=%s" % r5b["why"])
            chk("没认出测头的级不给标注图（annot 为空）", r5b.get("annot") is None)
        finally:
            shutil.rmtree(base2, ignore_errors=True)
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
        s2 = z.read("xl/worksheets/sheet2.xml").decode("utf-8")
        chk("Excel 三张表：逐级对照 / 列明细 / 说明；9 级正常、含加权挠度与列权重",
            all(k in wb for k in ("逐级对照", "列明细", "说明")) and sheet.count("正常") == 9
            and "相机挠度·加权(mm)" in sheet and "中心列" in sheet and "权重" in s2 and "中心列" in s2,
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
