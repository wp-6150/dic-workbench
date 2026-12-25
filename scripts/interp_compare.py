# -*- coding: utf-8 -*-
"""实验五 · 真实照片批量计算（算法统一为 LOESS 局部二次）：读「图片数据整理.xlsx」真值 → 按会话列 + 现存照片先后顺序绑定 → 逐级算挠度。

用法（项目虚拟环境）：
  .venv/Scripts/python.exe scripts/interp_compare.py [--truth 图片数据整理.xlsx] [--calib 会话名] [--out 目录]
默认真值表 C:/Users/admin/Desktop/图片数据整理.xlsx（不在就读 .scratch/deflection/input.xlsx 副本）；
默认标定来源 20261223T154356_R0L2（立体基线/转角）；默认左右内参 20261216Tzuo / 20261216Tyou；
默认输出 out/迭代55-实验五LOESS统一算法/：results.json / 挠度对比_全部会话.xlsx / 总览.md。

外参：题目给定的标定来源外参只和 23 号那 2 场对得上（重投影 0.58 px）；24 号 11 场用它算会
重投影 2.3~10 px、3 mm 靶重建格长 3.47 mm（偏大 16%），所以 24 号 4 场 3 mm 用当天照片各自重解的外参、
7 场 5 mm 太小借当天 154334 那套。全部计算复用 bridge_core.analyze（不另写一份）。"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import bridge_core as bc  # noqa: E402
import bridge_export  # noqa: E402
import bridge_truth  # noqa: E402

DEFAULT_TRUTH = Path(r"C:\Users\admin\Desktop\图片数据整理.xlsx")
FALLBACK_TRUTH = ROOT / ".scratch" / "deflection" / "input.xlsx"
DEFAULT_CALIB = "20261223T154356_R0L2"
DEFAULT_MONO_L = "20261216Tzuo"
DEFAULT_MONO_R = "20261216Tyou"
DEFAULT_OUT = ROOT / "out" / "迭代55-实验五LOESS统一算法"


def _f(v, d=4):
    return "" if v is None else ("%.*f" % (d, float(v)))


def _kind(k):
    return {"calib": "标定自带", "own": "本次重解", "borrowed": "借相近会话"}.get(k or "", k or "")


def render_md(results, skipped, truth_path, calib_name, mono_l, mono_r):
    L = []
    L.append("# 实验五 · 挠度对比总览（%d 次会话，LOESS 局部二次，真值按会话列 + 现存照片顺序绑定）" % len(results))
    L.append("")
    L.append("- 真值表：`%s`（解析出 %d 条会话列；没绑上的 %d 条%s）" % (truth_path.name, len(results) + len(skipped), len(skipped),
                                                                       "：" + "；".join("%s（%s）" % s for s in skipped) if skipped else ""))
    L.append("- 标定来源：`%s`（立体基线/转角）；左右内参：`%s` / `%s`" % (calib_name, mono_l, mono_r))
    L.append("- 外参：23 号 2 场直接用标定来源外参（对得上，重投影 0.58 px）；24 号 4 场 3 mm 用当天照片各自重解、7 场 5 mm 借当天 154334 那套（用标定外参算 24 号会重投影 2.3~10 px、3 mm 靶格长 3.47 mm）")
    L.append("- 算法：测头（探杆灰度模板归一化互相关）中线 → 与最下面一行网格线的交点 = 待求点 x → 最下面一行已知点 P1..Pn 的竖向位移在 x 处做 LOESS 局部二次插值（最近 4 点 tricube 权重，h=1.2×最远邻点）")
    L.append("- 单位：位移 mm，转角 °（LOESS 在 x 处的斜率 → atan）；差值 = 相机挠度 − 表位移；相对误差 = |差值| ÷ |表位移| × 100%")
    L.append("")
    L.append("## 一、逐次会话汇总")
    L.append("")
    L.append("| 会话 | 标靶 | 外参 | 参与对比 | 相机最大挠度 | 最大绝对差值 | 差值RMS | 最大相对误差 | 外推 | 重建格长 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in results:
        s = r["summary"]
        L.append("| %s | %s | %s | %s | %s | %s | %s | %s%% | %s | %s mm |" % (
            r["session"], r.get("truth_block", ""), _kind(r.get("extrinsic_kind")), s.get("n_compared"),
            _f(s.get("max_cam_down_mm")), _f(s.get("max_abs_diff_mm")), _f(s.get("rms_diff_mm")), _f(s.get("max_rel_pct"), 2),
            s.get("n_extrapolated"), _f(r.get("grid_spacing_mm"), 3)))
    L.append("")
    L.append("## 二、逐张照片对照（按绑定的真值顺序）")
    L.append("")
    for r in results:
        L.append("### %s · %s（%s）" % (r["session"], r.get("truth_block", ""), _kind(r.get("extrinsic_kind"))))
        L.append("")
        L.append("| 级 | 照片 | 阶段 | 表读数 | 表位移 | 待求点x | 相机挠度(LOESS) | 转角 | 差值 | 相对误差 | 外推 |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for st in r["stages"]:
            if not st.get("ok"):
                L.append("| %s | %s | %s | %s | %s | — | — | — | — | — | — |" % (
                    st.get("no"), st.get("pair"), st.get("phase_label"), _f(st.get("dial_mm"), 2), _f(st.get("dial_disp_mm"), 3)))
                continue
            t = st["target"]
            L.append("| %s | %s | %s | %s | %s | %s | %s | %s° | %s | %s | %s |" % (
                st["no"], st["pair"], st["phase_label"], _f(st.get("dial_mm"), 2), _f(st.get("dial_disp_mm"), 3), _f(t["s_mm"], 3),
                _f(st.get("cam_down_mm")), _f(st.get("cam_theta_deg"), 3), _f(st.get("diff_mm"), 3),
                (_f(st.get("rel_pct"), 2) + "%") if st.get("rel_pct") is not None else "—", "是" if t.get("extrap") else "否"))
        L.append("")
        for st in r["stages"]:
            if not st.get("ok"):
                continue
            it = st.get("interp") or {}
            L.append("**%s · %s（真值表读数 %s，表位移 %s mm）** 相机 %s mm ｜ 待求点 x=%s mm ｜ 所用点 %s ｜ 权重 %s ｜ 带宽 h=%s mm ｜ 转角 %s° ｜ 差值 %s mm ｜ 相对误差 %s" % (
                st["pair"], st["phase_label"], _f(st.get("dial_mm"), 2), _f(st.get("dial_disp_mm"), 3),
                _f(st.get("cam_down_mm")), _f((st.get("target") or {}).get("s_mm"), 3), it.get("points", ""),
                "/".join(_f(w, 3) for w in it.get("weights") or []), _f(it.get("h_mm"), 2), _f(st.get("cam_theta_deg"), 3),
                _f(st.get("diff_mm"), 3), (_f(st.get("rel_pct"), 2) + "%") if st.get("rel_pct") is not None else "—"))
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--truth", default=str(DEFAULT_TRUTH))
    ap.add_argument("--calib", default=DEFAULT_CALIB)
    ap.add_argument("--mono-l", default=DEFAULT_MONO_L)
    ap.add_argument("--mono-r", default=DEFAULT_MONO_R)
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    truth_path = Path(a.truth)
    if not truth_path.is_file():
        truth_path = FALLBACK_TRUTH
    if not truth_path.is_file():
        raise SystemExit("真值表找不到：%s（也没有副本 %s）" % (a.truth, FALLBACK_TRUTH))
    parsed = bridge_truth.parse_truth_xlsx(truth_path.read_bytes())
    tc, _ts = bc._modules()
    calib0 = tc.load_calib(bc.resolve_session_dir(a.calib))
    calib, intr_note = bc.overlay_intrinsics(
        calib0,
        bc.resolve_session_dir(a.mono_l) if a.mono_l else None,
        bc.resolve_session_dir(a.mono_r) if a.mono_r else None)
    pairs_by = {s["id"]: s["pairs"] for s in bc.list_sessions().get("sessions") or []}
    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)
    results, skipped = [], []
    print("真值表 %s：%d 块；内参 %s" % (truth_path.name, len(parsed["blocks"]), intr_note))
    for block in parsed["blocks"]:
        cols, rows, sq = block["cols"], block["rows"], block["square_mm"]
        for sess, col in block["sessions"].items():
            if a.limit and len(results) >= a.limit:
                break
            pairs = pairs_by.get(sess)
            if not pairs:
                skipped.append((sess, "数据/runs 里没有这次会话的照片"))
                continue
            vals, phases = col["values"], col["phases"]
            if len(vals) != len(pairs):
                skipped.append((sess, "照片 %d 张、真值 %d 条，对不上，没绑" % (len(pairs), len(vals))))
                print("SKIP", sess, skipped[-1][1], flush=True)
                continue
            rows_in = [{"pair": p, "phase": ph, "dial": v, "use": True} for p, ph, v in zip(pairs, phases, vals)]
            t0 = time.time()
            try:
                res = bc.analyze(bc.resolve_session_dir(sess), calib, cols, rows, sq,
                                 rows_in=rows_in, ref_pair=pairs[0], dial_dir=1,
                                 intrinsics_note=intr_note)
            except Exception as exc:
                skipped.append((sess, str(exc)[:300]))
                print("FAIL", sess, str(exc)[:200], flush=True)
                continue
            res["session"] = sess
            res["calib_session"] = a.calib
            res["truth_block"] = block["label"]
            res["truth_seq"] = col["seq"]
            res["truth_types"] = col["types"]
            res["truth_values"] = vals
            results.append(res)
            s = res["summary"]
            print("OK", sess, block["label"], "外参", res["extrinsic_kind"], "ok %d/%d" % (s["n_ok"], s["n_rows"]),
                  "最大相机 %.4f 最大差值 %+.4f mm" % (s["max_cam_down_mm"], s["max_abs_diff_mm"]),
                  "%.0fs" % (time.time() - t0), flush=True)
    if not results:
        raise SystemExit("一次会话也没算成：%s" % skipped)
    (outdir / "results.json").write_text(json.dumps({"truth_file": str(truth_path), "calib": a.calib,
                                                      "mono_left": a.mono_l, "mono_right": a.mono_r,
                                                      "skipped": skipped, "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    data, fname = bridge_export.export_batch_xlsx(results)
    (outdir / fname).write_bytes(data)
    (outdir / "总览.md").write_text(render_md(results, skipped, truth_path, a.calib, a.mono_l, a.mono_r), encoding="utf-8")
    print("saved:", outdir / "results.json", outdir / fname, outdir / "总览.md")
    print("done, results=%d skipped=%d" % (len(results), len(skipped)))


if __name__ == "__main__":
    main()
