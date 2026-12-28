# -*- coding: utf-8 -*-
"""实验五 · 挠度对比的合成真值自检（不起服务、不碰真数据）：假双目 + 7×5 内角点 3 mm 棋盘格 + 贴上去的探杆模板，板子按已知毫米数下移。
验：测头模板中线、最下面一行已知点 P1..Pn、待求点 x、LOESS 局部二次插值回到真值、所用点/外推/权重字段、
e 偏差与 ε 判定、表读数差值与相对误差、标定体检拦截与外参重解、Excel 导出结构。用法：.venv/Scripts/python.exe scripts/test_bridge.py"""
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
import bridge_interp  # noqa: E402
import bridge_probe  # noqa: E402
import bridge_boards  # noqa: E402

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

BG, PAPER, WHITE_SQ, BLACK_SQ = 40, 150, 185, 10
PROBE_X = X_CENTER + 4.09   # 测头物方横坐标 mm：靠第 5 列（0 基 4）
PROBE_Y0, PROBE_Y1 = 17.5, 33.0   # 探杆上下端（物方 y，mm，向下为正）：在棋盘格下方
XQ_EXPECT = PROBE_X - (X_CENTER - (COLS - 1) * SQ / 2.0)   # 待求点沿行位置 mm ≈ 13.09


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


def _paste_probe(img, side):
    """把真实探杆模板按当前 px/mm 缩放，贴在棋盘格下方的物方固定位置（和实拍同一套模板）。"""
    tpl = bridge_probe._template()
    if tpl is None:
        return
    pxmm = FX / Z0
    sc = pxmm / bridge_probe.TEMPLATE_PX_PER_MM
    t = cv2.resize(tpl, (max(8, int(round(tpl.shape[1] * sc))), max(8, int(round(tpl.shape[0] * sc)))),
                   interpolation=cv2.INTER_AREA)
    u = float(project([(PROBE_X, 0.0, Z0)], side)[0, 0])
    v0 = float(project([(PROBE_X, PROBE_Y0, Z0)], side)[0, 1])
    x0 = int(round(u - t.shape[1] / 2.0))
    y0 = int(round(v0 - 3 * sc))
    x1, y1 = min(img.shape[1], x0 + t.shape[1]), min(img.shape[0], y0 + t.shape[0])
    xs, ys = max(0, x0), max(0, y0)
    img[ys:y1, xs:x1] = t[ys - y0:y1 - y0, xs - x0:x1 - x0]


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
        img = cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA)
        if probe:
            _paste_probe(img, side)
        out[side] = img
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
        dial = (DIAL0 - d + GAUGE_ERR[k]) if reverse else (DIAL0 + d + GAUGE_ERR[k])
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

    print(bridge_interp.selftest())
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
        chk("相机挠度（LOESS 局部二次）回到已知真值（误差 < 0.05 mm）", worst < 0.05, "最大误差 %.4f mm" % worst)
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
        chk("摘要：参与对比 8 级、最大绝对差值对得上，算法标注为 LOESS，含外推统计",
            s["n_compared"] == 8 and abs(s["max_abs_diff_mm"] - max(abs(r["diff_mm"]) for r in st[1:])) < 1e-9
            and str(s.get("method") or "").startswith("LOESS") and s["n_extrapolated"] == 0,
            str(s))
        chk("阶段标签：前 6 级加载、后 3 级卸载", [r["phase_label"] for r in st] == ["加载"] * 6 + ["卸载"] * 3)

        # —— 测头模板匹配 + 测头中线 ——
        st0 = st[0]
        pr = st0.get("probe") or {}
        u_expect = float(project([(PROBE_X, 0.0, Z0)], "L")[0, 0])
        chk("测头模板匹配：给出外接框、中心、相似度，中线回到物方 %0.1f mm 对应的像素" % PROBE_X,
            pr.get("ok") is True and len(pr.get("bbox") or []) == 4 and len(pr.get("center") or []) == 2
            and abs(pr["center"][0] - u_expect) < 4.0 and (pr.get("score") or 0) > 0.8,
            "center=%s 期望 u=%.1f score=%s" % (pr.get("center"), u_expect, pr.get("score")))
        chk("每级照片各自认测头中线（逐级跟踪；合成场景探杆不动，各级中线一致、measured_on 各是本级照片）",
            all(abs((r.get("probe") or {}).get("center", [0])[0] - pr.get("center")[0]) < 1.0
                and (r.get("probe") or {}).get("measured_on") == r["pair"] for r in st),
            str([(r.get("probe") or {}).get("source") for r in st[:3]]))

        # —— 待求点、已知点、LOESS 插值 ——
        tg = st0.get("target") or {}
        chk("待求点 x = 测头中线与最下面一行网格线的交点（沿行 mm，从 P1 起算 ≈ %.2f）" % XQ_EXPECT,
            abs((tg.get("s_mm") or -99) - XQ_EXPECT) < 0.2 and tg.get("extrap") is False, str(tg))
        kn = st0.get("known") or []
        chk("已知点 = 最下面一行 P1..P7（画面左→右），s_mm = 0,3,…,18",
            len(kn) == COLS and [k["id"] for k in kn] == ["P%d" % i for i in range(1, COLS + 1)]
            and all(abs(k["s_mm"] - i * SQ) < 1e-9 for i, k in enumerate(kn))
            and all(abs(k["dy_mm"] - TRUE[0]) < 1e-6 for k in kn))
        a0 = st0.get("interp") or {}
        chk("只保留一种算法 LOESS：有位移值 / 所用点 / 权重 / 带宽 / 外推标记，没有 algos/e/recommend 旧字段",
            str(a0.get("method") or "").startswith("LOESS") and a0.get("points") == "P4,P5,P6,P7"
            and len(a0.get("weights") or []) == 4 and a0.get("k") == 4 and a0.get("extrap") is False
            and all(k not in st0 for k in ("algos", "e", "recommend", "cam_spread_mm")),
            str({k: a0.get(k) for k in ("points", "k", "h_mm")}))
        worst4 = max(abs(r["interp"]["value"] - d) for r, d in zip(st, TRUE))
        chk("整体平移时 LOESS 插值回到已知真值（误差 < 0.05 mm）", worst4 < 0.05, "最大误差 %.4f mm" % worst4)
        steps = [round(st[i]["cam_down_mm"] - st[i - 1]["cam_down_mm"], 3) for i in range(1, 6)]
        chk("逐级相机挠度台阶≈0.3 mm、转角随下挠增大且为小角度", all(abs(x - 0.3) < 0.05 for x in steps)
            and abs(st[5]["cam_theta_deg"]) > 0.01, "steps=%s θ5=%s" % (steps, st[5]["cam_theta_deg"]))

        # —— 标注图（整幅 + 局部放大 JPEG data URL）——
        anns = [r.get("annot") for r in st]
        chk("每级都带标注图：整幅 + 局部放大（JPEG data URL）",
            all(a and a.get("ok") and str(a.get("png", "")).startswith("data:image/jpeg;base64,")
                and str(a.get("zoom", "")).startswith("data:image/jpeg;base64,") for a in anns),
            "png 字符数 %s" % [len(a.get("png") or "") for a in anns][:3])
        tg0 = (anns[0] or {}).get("target") or {}
        chk("标注图带待求点 x（≈13.09 mm）与从上到下的交点 I1..I5",
            abs(tg0.get("x_mm", -99) - XQ_EXPECT) < 0.2
            and [(it["id"]) for it in (anns[0] or {}).get("I") or []] == ["I1", "I2", "I3", "I4", "I5"]
            and all(anns[0]["I"][i]["v"] < anns[0]["I"][i + 1]["v"] for i in range(4)), "target=%s" % tg0)

        # —— 边界情况 ——
        bp = bridge_probe
        pbad = bp.detect_probe(np.full((300, 400), 30, np.uint8))
        chk("没给角点的旧路径：空白图返回 ok=False 与明确原因", pbad.get("ok") is False and bool(pbad.get("reason")), str(pbad.get("reason")))
        pts_flat = np.array([[100 + c * 20.0, 100 + r * 20.0] for r in range(5) for c in range(7)], float)
        pbg = bp.detect_probe(np.full((600, 800), 40, np.uint8), pts_flat, 7, 5, 3.0)
        chk("给了角点但画面里没有测头：模板相似度不够，返回 ok=False 与原因",
            pbg.get("ok") is False and "没找到测头" in (pbg.get("reason") or ""), str(pbg.get("reason"))[:80])
        try:
            bridge_interp.interpolate_at([0.0, 3.0], [0.0, 0.1], 1.0)
            chk("插值少于 3 个已知点会报中文错", False)
        except ValueError as exc:
            chk("插值少于 3 个已知点会报中文错", "3" in str(exc), str(exc))
        ei = bridge_interp.interpolate_at([0.0, 3.0, 6.0, 9.0], [0.0, 0.30, 0.30, 0.0], 5.0)
        chk("LOESS 在弯曲线形上仍能插值（x=5 处 = 0.3333 mm）且不再输出 e / recommend 旧字段",
            abs(ei["value"] - 0.3333) < 0.002 and all(k not in ei for k in ("e", "recommend", "algos")), str(ei["value"]))

        # 整场没有测头 → 逐级 probe_failed 与原因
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

        # 标定体检：畸变系数大得离谱的标定直接拒绝
        bad_cal = make_calib()
        bad_cal["mono"]["L"]["dist"] = [-3.5, 63.0, 0.0, 0.0, 0.0]
        try:
            bridge_core.analyze(base, bad_cal, COLS, ROWS, SQ, rows_in=make_rows(), ref_pair="P0001")
            chk("体检不过关的标定（畸变系数异常）会被挡下并给中文原因", False)
        except ValueError as exc:
            chk("体检不过关的标定（畸变系数异常）会被挡下并给中文原因", "体检" in str(exc) and "畸变" in str(exc), str(exc)[:60])

        # 标定给的外参和照片对不上（转角过期、基线量级不变）→ 用本次照片 + 标定内参重解外参
        bad = make_calib()
        ang = np.radians(3.0)
        bad["stereo"]["R"] = [[float(np.cos(ang)), 0.0, float(np.sin(ang))], [0.0, 1.0, 0.0],
                               [float(-np.sin(ang)), 0.0, float(np.cos(ang))]]
        bad["stereo"]["T_mm"] = [-58.0, 8.0, 6.0]
        bad["stereo"]["baseline_mm"] = float(np.linalg.norm(bad["stereo"]["T_mm"]))
        res4 = bridge_core.analyze(base, bad, COLS, ROWS, SQ, rows_in=make_rows(), ref_pair="P0001")
        worst4b = max(abs(r["cam_down_mm"] - d) for r, d in zip(res4["stages"], TRUE))
        chk("标定外参与照片对不上时：改用本次照片重解外参并算出挠度",
            res4.get("extrinsic_resolved") is True and res4.get("extrinsic_kind") == "own"
            and "重解外参" in (res4.get("extrinsic_note") or "") and worst4b < 0.05,
            "重解后最大误差 %.4f mm" % worst4b)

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
        chk("Excel 三张表：逐级对照 / 已知点 / 说明；只有 LOESS 一种算法，不再有四种算法对照表",
            all(k in wb for k in ("逐级对照", "已知点", "说明"))
            and all(k not in wb for k in ("插值算法明细", "算法对比"))
            and sheet.count("正常") == 9 and "待求点x(mm)" in sheet and "所用的已知点" in sheet
            and "三点偏差" not in sheet and "插值算法明细" not in wb and "竖向位移dy(mm)" in s2,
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
        tr=os.path.join(base,"数据","runs"); os.makedirs(os.path.join(tr,"s1"),exist_ok=True); os.makedirs(os.path.join(base,"data"),exist_ok=True)
        open(os.path.join(base,"data","bridge_truth_binding.json"),"w",encoding="utf8").write('{"blocks":[{"cols":11,"rows":8,"square_mm":3}]}')
        sp=bridge_boards.known_boards(tr,{"board":{"cols":11,"rows":8,"square_mm":10}})
        chk("含3mm板",(11,8,3.0) in sp and (11,8,10.0) in sp,str(sp))
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print("")
    if fails:
        print("[结果] %d 项没通过：%s" % (len(fails), "、".join(fails)))
        return 1
    print("[结果] 挠度对比合成真值自检全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())