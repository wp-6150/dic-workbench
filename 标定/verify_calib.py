# -*- coding: utf-8 -*-
"""标定程序的回归检查：拿仿真真值当答案，逐条断言（不是"看着挺好"）。

它守的是用户感受得到的行为：
  · 解出来的焦距/基线跟真值差多少（精度）
  · 故意做坏的那一对有没有被排除（筛废片）
  · 连跑两次结果是否一致（可复现）
  · 结果文件是不是下游能直接读的（落盘契约）

用法：py -3.11 verify_calib.py --session "...\_synthetic\sess07"
退出码 0 = 全过。
"""
from __future__ import annotations
import argparse, json, os, subprocess, sys, tempfile
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []
N = 0


def check(name, ok, detail=""):
    global N
    N += 1
    print("  %s %s%s" % ("[通过]" if ok else "[失败]", name, ("  —— " + detail) if detail else ""))
    if not ok:
        FAILS.append(name)


def run_cli(session, out, cols, rows, square, exclude=""):
    cmd = [sys.executable, os.path.join(HERE, "calib_cli.py"),
           "--session", session, "--cols", str(cols), "--rows", str(rows),
           "--square", str(square), "--out", out]
    if exclude:
        cmd += ["--exclude", exclude]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stdout[-2000:]); print(r.stderr[-2000:])
        raise SystemExit("[失败] calib_cli 退出码 %d" % r.returncode)
    with open(os.path.join(out, "calibration.json"), encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--cols", type=int, default=9)
    ap.add_argument("--rows", type=int, default=6)
    ap.add_argument("--square", type=float, default=18.0)
    args = ap.parse_args()

    truth_path = os.path.join(args.session, "_truth.json")
    if not os.path.isfile(truth_path):
        raise SystemExit("[失败] 没有真值文件：%s（用 make_synthetic_session.py 生成）" % truth_path)
    truth = json.load(open(truth_path, encoding="utf-8"))
    fxL_true = truth["K_L"][0][0]
    fxR_true = truth["K_R"][0][0]
    base_true = float(np.linalg.norm(np.array(truth["T_mm"])))

    tmp = tempfile.mkdtemp(prefix="calibver-")
    print("[信息] 会话：%s" % args.session)
    print("[信息] 真值：fx_L=%.2f  fx_R=%.2f  基线=%.3f mm" % (fxL_true, fxR_true, base_true))

    print("\n== 第 1 次运行 ==")
    a = run_cli(args.session, os.path.join(tmp, "r1"), args.cols, args.rows, args.square)
    print("== 第 2 次运行（同参数，验可复现）==")
    b = run_cli(args.session, os.path.join(tmp, "r2"), args.cols, args.rows, args.square)

    print("\n== 断言 ==")
    fxL, fxR = a["mono"]["L"]["fx"], a["mono"]["R"]["fx"]
    base = a["stereo"]["baseline_mm"]
    eL = abs(fxL - fxL_true) / fxL_true * 100
    eR = abs(fxR - fxR_true) / fxR_true * 100
    eB = abs(base - base_true) / base_true * 100
    check("左 fx 相对误差 ≤ 0.3%", eL <= 0.3, "误差 %.3f%%（解 %.2f / 真 %.2f）" % (eL, fxL, fxL_true))
    check("右 fx 相对误差 ≤ 0.3%", eR <= 0.3, "误差 %.3f%%（解 %.2f / 真 %.2f）" % (eR, fxR, fxR_true))
    check("基线相对误差 ≤ 0.5%", eB <= 0.5, "误差 %.3f%%（解 %.3f / 真 %.3f mm）" % (eB, base, base_true))

    used = set(a["mono"]["L"]["used_files"]) | set(a["mono"]["R"]["used_files"])
    check("故意做坏的那一对被排除（没混进结果）", "P0003" not in used,
          "参与计算：%s" % sorted(used))
    check("参与计算的图数量够（左、右各 ≥14 张）",
          len(a["mono"]["L"]["used_files"]) >= 14 and len(a["mono"]["R"]["used_files"]) >= 14,
          "左 %d / 右 %d" % (len(a["mono"]["L"]["used_files"]), len(a["mono"]["R"]["used_files"])))

    cpath = os.path.join(tmp, "r1", "per_image.csv")
    rows = [r for r in open(cpath, encoding="utf-8-sig").read().splitlines() if r.strip()]
    check("逐图误差表行数 = 左右参与张数之和",
          len(rows) - 1 == len(a["mono"]["L"]["used_files"]) + len(a["mono"]["R"]["used_files"]),
          "表里 %d 行" % (len(rows) - 1))
    worst = max(float(r.split(",")[2]) for r in rows[1:])
    worst_name = [r.split(",")[1] for r in rows[1:] if float(r.split(",")[2]) == worst][0]
    names = {r.split(",")[1] for r in rows[1:]}
    check("被做坏的那张没进逐图误差表（它压根没参与标定）", "P0003" not in names,
          "表里最差 %s = %.3f px" % (worst_name, worst))
    check("参与标定的图里没有离群（最大单图误差 < 0.5 px）", worst < 0.5,
          "最大 %.3f px（%s）" % (worst, worst_name))

    check("结果里带世界坐标系说明（下游要用）",
          all(k in a.get("world_frame", {}) for k in ("board", "camera", "stereo_extrinsics")),
          ",".join(sorted(a.get("world_frame", {}))))

    dfx = abs(a["mono"]["L"]["fx"] - b["mono"]["L"]["fx"])
    dbase = abs(a["stereo"]["baseline_mm"] - b["stereo"]["baseline_mm"])
    rel = max(dfx / a["mono"]["L"]["fx"], dbase / a["stereo"]["baseline_mm"])
    # 位级完全相同是做不到的：OpenCV 标定内部多线程，浮点累加顺序每次可能不同。
    # 这里守的是"实质可复现"：相对差 < 1e-6（对 fx≈5700 就是 <0.006 px）。
    check("同一批图跑两次，结果实质一致（相对差 < 1e-6）", rel < 1e-6,
          "fx 差 %.3e、基线差 %.3e mm，相对 %.2e" % (dfx, dbase, rel))

    print("\n[小结] 通过 %d 条，失败 %d 条" % (N - len(FAILS), len(FAILS)))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
