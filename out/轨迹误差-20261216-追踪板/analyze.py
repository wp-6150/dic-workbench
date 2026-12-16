# -*- coding: utf-8 -*-
"""追踪板（tablet.html 追踪板 7×4 · 18 mm · 5 位置）轨迹 CSV 的误差处理。

输入：轨迹页导出的「双目_全部点」CSV（默认 D:/轨迹_20261216T115205_R0L2_双目_全部点.csv）
输出（都在本脚本同目录）：
  逐帧误差.csv    每帧的位置误差 / 方向串扰 / 旋转偏差 / 形状残差 / 全点三维偏差
  逐步骤误差.csv  相邻两帧之间单步位移 vs 名义步距
  轨迹误差图.svg  位置误差与单步误差条形图
  summary.txt     控制台汇总的留档

口径：
  1. 名义位置：tablet.html geomOf()，x0 = round(243 + (1013-243)*k/4) = 243/436/628/821/1013 px，
     13.5 px/mm（每格 18 mm / 243 px）→ 位置 0/14.296/28.519/42.815/57.037 mm，总行程 57.037 mm。
  2. 实测位移按板面坐标系量：每帧用 28 个角点与名义 18 mm 板做刚体配准（Kabsch），
     相对参考帧的平移转到参考帧板面系；沿板面 X 的位移才和屏幕上的实际位移同向。
     （CSV 里的 dX_mm 是相机 X 分量，板面与相机 X 有 6.7°/10.7° 夹角，且相对帧 1，不能直接当误差。）
  3. 远段（帧 1–9，参考帧 9）剔除帧 1：提示条同为 1/5，但姿态与后续差 1.45°、相对帧 9 偏
     (+4.74, -3.27, +4.38) mm，像素上整板高 19 px，判定第 1 帧后平板/相机被碰动，不参与评定。
"""
from __future__ import annotations

import csv
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
DEFAULT_CSV = Path(r"D:/轨迹_20261216T115205_R0L2_双目_全部点.csv")

COLS, ROWS, SQ_MM = 7, 4, 18.0
N = COLS * ROWS
W_SCREEN, SQ_PX, MOVES = 3200, 243, 5


def js_round(x: float) -> int:
    return int(math.floor(x + 0.5))


def nominal_positions_mm():
    gw = (COLS + 1) * SQ_PX
    lo, hi = SQ_PX, W_SCREEN - gw - SQ_PX
    x0 = [js_round(lo + (hi - lo) * k / (MOVES - 1)) for k in range(MOVES)]
    return x0, [(x - x0[0]) * SQ_MM / SQ_PX for x in x0]


def load(csv_path: Path):
    frames = {}
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            frames.setdefault(int(r["帧号"]), []).append(r)
    out = {}
    for fi in sorted(frames):
        rs = frames[fi]
        Q = np.full((N, 3), np.nan)
        for r in rs:
            if r["点类型"] != "角点":
                continue
            i = (int(r["行"]) - 1) * COLS + (int(r["列"]) - 1)
            Q[i] = [float(r["X_mm"]), float(r["Y_mm"]), float(r["Z_mm"])]
        c = next(r for r in rs if r["点类型"] == "整板中心")
        out[fi] = {
            "file": c["文件"],
            "Q": Q,
            "center": np.array([float(c["X_mm"]), float(c["Y_mm"]), float(c["Z_mm"])]),
            "u": float(c["u_px"]), "v": float(c["v_px"]),
            "reproj": float(c["重投影RMS_px"]),
        }
    return out


def kabsch(P, Q):
    pc, qc = P.mean(0), Q.mean(0)
    H = (P - pc).T @ (Q - qc)
    U, _, Vt = np.linalg.svd(H)
    d = np.sign(np.linalg.det(Vt.T @ U.T))
    R = Vt.T @ np.diag([1.0, 1.0, d]) @ U.T
    return R, qc - R @ pc


def rot_deg(Ra, Rb):
    R = Ra.T @ Rb
    return math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(R) - 1.0) / 2.0))))


def main():
    csv_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CSV
    data = load(csv_path)
    frames = sorted(data)
    P = np.stack([(np.arange(N) % COLS) * SQ_MM, (np.arange(N) // COLS) * SQ_MM, np.zeros(N)], axis=1).astype(float)
    x0, nom = nominal_positions_mm()

    # ---------- 1) 板面几何（每帧形状 vs 18 mm 名义板） ----------
    poses, shape = {}, []
    for f in frames:
        Q = data[f]["Q"]
        R, t = kabsch(P, Q)
        e = np.linalg.norm((R @ P.T).T + t - Q, axis=1)
        g = Q.reshape(ROWS, COLS, 3)
        ex = np.linalg.norm(np.diff(g, axis=1), axis=2).ravel()
        ey = np.linalg.norm(np.diff(g, axis=0), axis=2).ravel()
        Qc = Q - Q.mean(0)
        _, _, vt = np.linalg.svd(Qc)
        plan = float(np.sqrt(np.mean((Qc @ vt[2]) ** 2)))
        poses[f] = (R, t)
        shape.append((f, np.sqrt(np.mean(e ** 2)), e.max(), ex, ey, plan))
        data[f]["ex"], data[f]["ey"], data[f]["plan"] = ex, ey, plan

    all_e = []
    ex_all, ey_all, plan_all = [], [], []
    per_shape = {}
    for f, rms, mx, ex, ey, plan in shape:
        per_shape[f] = (rms, mx)
        ex_all.append(ex)
        ey_all.append(ey)
        plan_all.append(plan)
    # 全点刚性残差需要逐点合并，重新算一遍
    for f in frames:
        Q = data[f]["Q"]
        R, t = poses[f]
        all_e.append(np.linalg.norm((R @ P.T).T + t - Q, axis=1))
    all_e = np.concatenate(all_e)
    ex_all = np.concatenate(ex_all)
    ey_all = np.concatenate(ey_all)

    # ---------- 2) 轨迹：分段、参考帧、名义位置 ----------
    groups = [
        {"name": "远段", "frames": list(range(1, 10)), "seq": [0, 1, 2, 3, 4, 3, 2, 1, 0], "ref": 9, "exclude": {1}},
        {"name": "近段", "frames": list(range(10, 19)), "seq": [0, 1, 2, 3, 4, 3, 2, 1, 0], "ref": 10, "exclude": set()},
    ]
    rec = []
    for g in groups:
        Rr, tr = poses[g["ref"]]
        for f, k in zip(g["frames"], g["seq"]):
            R, t = poses[f]
            d = Rr.T @ (t - tr)
            ang = rot_deg(Rr, R)
            Q = data[f]["Q"]
            Qid = (Rr @ (P + np.array([nom[k], 0.0, 0.0])).T).T + tr
            e3 = np.linalg.norm(Q - Qid, axis=1)
            s_rms, s_max = per_shape[f]
            rec.append({
                "group": g["name"], "f": f, "file": data[f]["file"], "k": k,
                "x_nom": nom[k], "x_meas": d[0], "err": d[0] - nom[k],
                "dy": d[1], "dz": d[2], "rot": ang,
                "shape_rms": s_rms, "shape_max": s_max,
                "e3_rms": float(np.sqrt(np.mean(e3 ** 2))), "e3_max": float(e3.max()),
                "excluded": f in g["exclude"], "u": data[f]["u"], "v": data[f]["v"],
                "reproj": data[f]["reproj"],
            })
    rmap = {r["f"]: r for r in rec}

    # ---------- 3) 单步位移误差 ----------
    steps = []
    for g in groups:
        fs = g["frames"]
        for a, b in zip(fs[:-1], fs[1:]):
            ra, rb = rmap[a], rmap[b]
            if ra["excluded"] or rb["excluded"]:
                note = "前一帧异常，不参与"
            elif a == 2 and b == 3:
                note = "帧2偏大（见报告）"
            else:
                note = ""
            sm = rb["x_meas"] - ra["x_meas"]
            sn = nom[rb["k"]] - nom[ra["k"]]
            steps.append({"group": g["name"], "a": a, "b": b, "nom": sn, "meas": sm,
                          "err": sm - sn, "note": note if ra["excluded"] or rb["excluded"] else ""})
    valid_steps = [s for s in steps if not s["note"]]

    # ---------- 4) 统计 ----------
    def stats(vals):
        v = np.asarray(vals, float)
        return {"n": int(v.size), "rms": float(np.sqrt(np.mean(v ** 2))),
                "mean_abs": float(np.mean(np.abs(v))), "max_abs": float(np.abs(v).max())}

    gsum = {}
    for g in groups:
        ok = [r for r in rec if r["group"] == g["name"] and not r["excluded"]]
        st = [s for s in steps if s["group"] == g["name"] and not s["note"]]
        Z = np.array([data[f]["center"][2] for f in g["frames"]])
        gsum[g["name"]] = {
            "frames": g["frames"], "n_ok": len(ok), "z_mean": float(Z.mean()),
            "err": stats([r["err"] for r in ok]),
            "dy_max": float(np.abs([r["dy"] for r in ok]).max()),
            "dz_max": float(np.abs([r["dz"] for r in ok]).max()),
            "rot_max": float(np.abs([r["rot"] for r in ok]).max()),
            "step": stats([s["err"] for s in st]),
            "travel_meas": max(r["x_meas"] + (r["x_nom"] * 0) for r in ok if r["k"] == 4) if any(r["k"] == 4 for r in ok) else None,
            "travel_nom": nom[4],
        }
    # 整组 3D 点偏差要按点合并，重新算
    e3_by_group = {}
    for g in groups:
        Rr, tr = poses[g["ref"]]
        es = []
        for f, k in zip(g["frames"], g["seq"]):
            if f in g["exclude"]:
                continue
            Q = data[f]["Q"]
            Qid = (Rr @ (P + np.array([nom[k], 0.0, 0.0])).T).T + tr
            es.append(np.linalg.norm(Q - Qid, axis=1))
        es = np.concatenate(es)
        e3_by_group[g["name"]] = es
        gsum[g["name"]]["e3_all_rms"] = float(np.sqrt(np.mean(es ** 2)))
        gsum[g["name"]]["e3_all_max"] = float(es.max())
        gsum[g["name"]]["e3_p95"] = float(np.percentile(es, 95))
    # 整体：18 帧不拆会话，只是帧 1 异常不参与、每 9 帧各自以本段位置 1 为参考
    all_ok = [r for r in rec if not r["excluded"]]
    all_steps = [s for s in steps if not s["note"]]
    all_es = np.concatenate([e3_by_group["远段"], e3_by_group["近段"]])
    combined = {
        "pos": stats([r["err"] for r in all_ok]),
        "step": stats([s["err"] for s in all_steps]),
        "e3_rms": float(np.sqrt(np.mean(all_es ** 2))),
        "e3_p95": float(np.percentile(all_es, 95)),
        "e3_max": float(all_es.max()),
        "dy_max": float(np.abs([r["dy"] for r in all_ok]).max()),
        "dz_max": float(np.abs([r["dz"] for r in all_ok]).max()),
        "rot_max": float(np.abs([r["rot"] for r in all_ok]).max()),
        "n_frames": len(all_ok), "n_points": int(all_es.size),
    }

    f1 = rmap[1]
    # ---------- 5) 写 CSV ----------
    with open(HERE / "逐帧误差.csv", "w", encoding="utf-8-sig", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["组别", "帧号", "文件", "位置k(0起)", "名义X_mm", "实测X_mm", "位置误差_mm",
                    "Y向偏移_mm", "Z向偏移_mm", "旋转偏差_deg", "形状残差RMS_mm", "形状残差最大_mm",
                    "全点3D误差RMS_mm", "全点3D误差最大_mm", "左目中心v_px", "立体重投影RMS_px", "备注"])
        for r in rec:
            w.writerow([r["group"], r["f"], r["file"], r["k"], f"{r['x_nom']:.4f}", f"{r['x_meas']:.4f}",
                        f"{r['err']:+.4f}", f"{r['dy']:+.4f}", f"{r['dz']:+.4f}", f"{r['rot']:.3f}",
                        f"{r['shape_rms']:.4f}", f"{r['shape_max']:.4f}", f"{r['e3_rms']:.4f}",
                        f"{r['e3_max']:.4f}", f"{r['v']:.2f}", f"{r['reproj']:.3f}",
                        "异常：第1帧姿态与后续不一致，未计入统计" if r["excluded"] else ""])
    with open(HERE / "逐步骤误差.csv", "w", encoding="utf-8-sig", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["组别", "从帧", "到帧", "名义步距_mm", "实测步距_mm", "步距误差_mm", "备注"])
        for s in steps:
            w.writerow([s["group"], s["a"], s["b"], f"{s['nom']:.4f}", f"{s['meas']:.4f}",
                        f"{s['err']:+.4f}", s["note"]])

    # ---------- 6) SVG ----------
    make_svg(rec, steps, nom)

    # ---------- 7) 汇总文本 ----------
    lines = []
    ap = lines.append
    ap("输入: %s" % csv_path)
    ap("名义位置 px: %s → mm: %s；总行程 %.3f mm" % (x0, [round(v, 3) for v in nom], nom[-1]))
    ap("几何(全部18帧): 刚体残差 RMS %.4f / 95%% %.4f / max %.4f mm" % (
        np.sqrt(np.mean(all_e ** 2)), np.percentile(all_e, 95), all_e.max()))
    ap("  相邻角点间距: X 均值 %.4f (±%.3f, %.3f~%.3f)  Y 均值 %.4f (±%.3f, %.3f~%.3f) mm" % (
        ex_all.mean(), ex_all.std(), ex_all.min(), ex_all.max(),
        ey_all.mean(), ey_all.std(), ey_all.min(), ey_all.max()))
    ap("  平面度 RMS: 均值 %.4f (%.4f~%.4f) mm" % (np.mean(plan_all), min(plan_all), max(plan_all)))
    for g in groups:
        s = gsum[g["name"]]
        ap("%s %d–%d (剔除%s, 参考帧%d): Z 均值 %.2f mm" % (
            g["name"], g["frames"][0], g["frames"][-1], sorted(g["exclude"]) or "无", g["ref"], s["z_mean"]))
        ap("  位置误差 n=%d RMS %.3f 平均绝对 %.3f max %.3f mm" % (
            s["err"]["n"], s["err"]["rms"], s["err"]["mean_abs"], s["err"]["max_abs"]))
        ap("  单步误差 n=%d RMS %.3f 平均绝对 %.3f max %.3f mm" % (
            s["step"]["n"], s["step"]["rms"], s["step"]["mean_abs"], s["step"]["max_abs"]))
        ap("  Y向max %.3f  Z向max %.3f mm  旋转max %.3f deg" % (s["dy_max"], s["dz_max"], s["rot_max"]))
        ap("  总行程(pos0→pos4) 实测 %.3f / 名义 %.3f mm → %+.3f mm (%+.2f%%)" % (
            s["travel_meas"], s["travel_nom"], s["travel_meas"] - s["travel_nom"],
            100.0 * (s["travel_meas"] - s["travel_nom"]) / s["travel_nom"]))
        ap("  全部角点对名义模型: RMS %.3f  P95 %.3f  max %.3f mm" % (s["e3_all_rms"], s["e3_p95"], s["e3_all_max"]))
    ap("帧1异常: 相对帧9 d=(%+.3f, %+.3f, %+.3f) mm, rot=%.3f deg; 像素v=%.2f vs 帧9 %.2f" % (
        f1["x_meas"], f1["dy"], f1["dz"], f1["rot"], f1["v"], rmap[9]["v"]))
    ap("帧2: pos2 去程 %.3f vs 回程(帧8) %.3f → 差 %+.3f mm" % (rmap[2]["x_meas"], rmap[8]["x_meas"],
                                                         rmap[2]["x_meas"] - rmap[8]["x_meas"]))
    ap("整体(18帧不拆会话；帧2–18 共17帧有效；每9帧各以本段位置1为参考):")
    ap("  位置误差 n=%d RMS %.3f 平均绝对 %.3f max %.3f mm" % (
        combined["pos"]["n"], combined["pos"]["rms"], combined["pos"]["mean_abs"], combined["pos"]["max_abs"]))
    ap("  单步误差 n=%d RMS %.3f 平均绝对 %.3f max %.3f mm" % (
        combined["step"]["n"], combined["step"]["rms"], combined["step"]["mean_abs"], combined["step"]["max_abs"]))
    ap("  Y向max %.3f  Z向max %.3f mm  旋转max %.3f deg" % (combined["dy_max"], combined["dz_max"], combined["rot_max"]))
    ap("  全部 %d 点对名义模型: RMS %.3f  P95 %.3f  max %.3f mm" % (
        combined["n_points"], combined["e3_rms"], combined["e3_p95"], combined["e3_max"]))
    txt = "\n".join(lines)
    (HERE / "summary.txt").write_text(txt + "\n", encoding="utf-8")
    print(txt)


def make_svg(rec, steps, nom):
    W, H = 980, 720
    fs = "Microsoft YaHei, PingFang SC, Noto Sans CJK SC, sans-serif"
    out = []
    a = out.append

    def fmt(v):
        return "0.00" if abs(v) < 0.005 else ("%+.2f" % v)

    a('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="%s">' % (W, H, W, H, fs))
    a('<rect width="%d" height="%d" fill="#ffffff"/>' % (W, H))
    a('<text x="32" y="36" font-size="20" font-weight="700" fill="#1a1a1a">追踪板轨迹误差（实测 − 名义，沿板面 X）</text>')
    a('<text x="32" y="58" font-size="13" fill="#555">tablet.html 追踪板 7×4 · 18 mm · 5 位置 · 步距 14.296/14.222 mm · 总行程 57.037 mm · 标定：合成双目 169.544 mm / 0.291 px</text>')

    # ---- panel A: position error per frame (valid frames 2..18) ----
    x0, y0, pw, ph = 70, 124, 860, 245
    a('<text x="%d" y="%d" font-size="15" font-weight="600" fill="#1a1a1a">A · 各帧位置误差（相对本段参考帧，按名义位置归位）</text>' % (x0, y0 - 34))
    ymin, ymax = -0.4, 1.1

    def Y(v):
        return y0 + ph - (v - ymin) / (ymax - ymin) * ph

    for tick in [-0.4, -0.2, 0.0, 0.4, 0.8]:
        yy = Y(tick)
        a('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="%s"/>' % (
            x0, yy, x0 + pw, yy, "#888" if tick == 0 else "#e5e7eb", 1.2 if tick == 0 else 1))
        a('<text x="%d" y="%.1f" font-size="11" fill="#666" text-anchor="end">%s</text>' % (x0 - 8, yy + 4, "0" if tick == 0 else "%+.1f" % tick))
    a('<text x="18" y="%.1f" font-size="12" fill="#666" transform="rotate(-90 18 %.1f)" text-anchor="middle">误差 mm</text>' % (y0 + ph / 2, y0 + ph / 2))
    valid = [r for r in rec if not r["excluded"]]
    n = len(valid)
    slot = pw / n
    bw = slot * 0.62
    for i, r in enumerate(valid):
        cx = x0 + slot * (i + 0.5)
        ytop = min(Y(r["err"]), Y(0))
        hgt = abs(Y(r["err"]) - Y(0))
        col = "#3b6ea5" if r["group"] == "远段" else "#d97706"
        a('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" rx="2"/>' % (cx - bw / 2, ytop, bw, max(hgt, 0.8), col))
        ty = ytop - 5 if r["err"] >= 0 else ytop + hgt + 12
        a('<text x="%.1f" y="%.1f" font-size="10.5" fill="#333" text-anchor="middle">%s</text>' % (cx, ty, fmt(r["err"])))
        a('<text x="%.1f" y="%d" font-size="11" fill="#444" text-anchor="middle">帧%d</text>' % (cx, y0 + ph + 16, r["f"]))
        a('<text x="%.1f" y="%d" font-size="10" fill="#888" text-anchor="middle">p%d</text>' % (cx, y0 + ph + 30, r["k"] + 1))
    # legend + note above plot
    lx, ly = x0, y0 - 12
    a('<rect x="%d" y="%d" width="12" height="12" fill="#3b6ea5" rx="2"/><text x="%d" y="%d" font-size="12" fill="#333">远段 帧2–9（Z≈1152 mm）</text>' % (lx, ly - 10, lx + 18, ly))
    a('<rect x="%d" y="%d" width="12" height="12" fill="#d97706" rx="2"/><text x="%d" y="%d" font-size="12" fill="#333">近段 帧10–18（Z≈1047 mm）</text>' % (lx + 215, ly - 10, lx + 233, ly))
    a('<text x="%d" y="%d" font-size="11.5" fill="#b91c1c" text-anchor="end">帧1 异常（同 1/5 位置但姿态偏 1.45°、X+4.74 mm），已剔除</text>' % (x0 + pw, ly))

    # ---- panel B: step error ----
    x0b, y0b, phb = 70, 452, 185
    a('<text x="%d" y="%d" font-size="15" font-weight="600" fill="#1a1a1a">B · 单步位移误差（相邻两帧实测位移 − 名义步距）</text>' % (x0b, y0b - 14))
    smin, smax = -0.6, 0.25

    def Yb(v):
        return y0b + phb - (v - smin) / (smax - smin) * phb

    for tick in [-0.6, -0.4, -0.2, 0.0, 0.2]:
        yy = Yb(tick)
        a('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="%s" stroke-width="%s"/>' % (
            x0b, yy, x0b + pw, yy, "#888" if tick == 0 else "#e5e7eb", 1.2 if tick == 0 else 1))
        a('<text x="%d" y="%.1f" font-size="11" fill="#666" text-anchor="end">%s</text>' % (x0b - 8, yy + 4, "0" if tick == 0 else "%+.1f" % tick))
    a('<text x="18" y="%.1f" font-size="12" fill="#666" transform="rotate(-90 18 %.1f)" text-anchor="middle">误差 mm</text>' % (y0b + phb / 2, y0b + phb / 2))
    vs = [s for s in steps if not s["note"]]
    n2 = len(vs)
    slot2 = pw / n2
    bw2 = slot2 * 0.62
    for i, s in enumerate(vs):
        cx = x0b + slot2 * (i + 0.5)
        ytop = min(Yb(s["err"]), Yb(0))
        hgt = abs(Yb(s["err"]) - Yb(0))
        col = "#3b6ea5" if s["group"] == "远段" else "#d97706"
        a('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" rx="2"/>' % (cx - bw2 / 2, ytop, bw2, max(hgt, 0.8), col))
        ty = ytop - 5 if s["err"] >= 0 else ytop + hgt + 12
        a('<text x="%.1f" y="%.1f" font-size="10.5" fill="#333" text-anchor="middle">%s</text>' % (cx, ty, fmt(s["err"])))
        a('<text x="%d" y="%d" font-size="11" fill="#444" text-anchor="middle">%d→%d</text>' % (cx, y0b + phb + 16, s["a"], s["b"]))
    a('<text x="%d" y="%d" font-size="11.5" fill="#555">已跳过 1→2（帧1异常）。远段 2→3 那一步 −0.50 mm 是帧2偏大所致，其余单步均在 ±0.27 mm 内。</text>' % (x0b, y0b + phb + 38))
    a('<text x="32" y="%d" font-size="11" fill="#777">数据：D:/轨迹_20261216T115205_R0L2_双目_全部点.csv · 会话 20261216T115205_R0L2 · 板面 7×4 · 18 mm · 由 out/轨迹误差-20261216-追踪板/analyze.py 生成</text>' % (H - 18))
    a('</svg>')
    (HERE / "轨迹误差图.svg").write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    main()
