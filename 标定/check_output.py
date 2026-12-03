# -*- coding: utf-8 -*-
"""校验任何一份 calibration.json 的结构是否自洽（真数据没有真值，只能查"内部一致性"）。

守的是用户能看见、下游要用的那几件事：
  · 每张参与计算的照片，结果里都有一条记录（不缺不重）
  · 每条记录的角点数 = 列×行
  · 角点确实落在图像范围内
  · 姿态是 6 个数（rvec 3 + tvec 3）
  · 单目模式时 stereo 必须是 null（不能凭空给出 R、T）
  · 棋盘格尺寸参数被记下来了（谁输的、多少）
  · 误差表和报告里的数对得上
"""
from __future__ import annotations
import argparse, json, sys

FAILS, N = [], 0


def check(name, ok, detail=""):
    global N
    N += 1
    print("  %s %s%s" % ("[通过]" if ok else "[失败]", name, ("  —— " + detail) if detail else ""))
    if not ok:
        FAILS.append(name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calibration", required=True)
    args = ap.parse_args()
    cal = json.load(open(args.calibration, encoding="utf-8"))

    cols, rows = cal["board"]["cols"], cal["board"]["rows"]
    want = cols * rows
    frames = cal.get("frames") or []
    mono = cal.get("mono") or {}
    mode = cal["source"].get("side_mode")

    print("[信息] %s" % args.calibration)
    print("[信息] schema=%s  mode=%s  board=%dx%d@%.2fmm  frames=%d"
          % (cal.get("schema"), mode, cols, rows, cal["board"]["square_mm"], len(frames)))

    check("棋盘格尺寸被记下来了（含来源）",
          bool(cal["board"].get("source")) and bool(cal["board"].get("given")),
          "source=%s given=%s" % (cal["board"].get("source"),
                                  json.dumps(cal["board"].get("given"), ensure_ascii=False)[:80]))

    used_total = sum(len(mono[s]["used_files"]) for s in mono)
    keys = [f["frame_key"] for f in frames]
    check("每张参与计算的照片都有一条帧记录", len(frames) == used_total,
          "frames=%d 参与计算=%d" % (len(frames), used_total))
    check("帧记录不重复", len(set(keys)) == len(keys), "去重后 %d / 共 %d" % (len(set(keys)), len(keys)))
    pair_keys = [f.get("pair_key") for f in frames]
    check("帧记录覆盖两侧的全部文件名",
          all(k in pair_keys for s in mono for k in mono[s]["used_files"]), "")

    bad_n = [f["frame_key"] for f in frames if len(f.get("corners") or []) != want]
    check("每条记录的角点数 = 列×行", not bad_n, "不合格：%s" % bad_n[:5] if bad_n else "全部 %d 个" % want)

    W, H = cal["image_size"]
    out_of_range = [f["frame_key"] for f in frames
                    if any(not (0 <= x < W and 0 <= y < H) for x, y in f["corners"])]
    check("角点都落在图像范围内", not out_of_range, "越界：%s" % out_of_range[:5])

    bad_pose = [f["frame_key"] for f in frames
                if len((f.get("pose") or {}).get("rvec") or []) != 3
                or len((f.get("pose") or {}).get("tvec") or []) != 3]
    check("每条记录都有 6 自由度的姿态（rvec3+tvec3）", not bad_pose, "缺姿势：%s" % bad_pose[:5])

    errs = [f["reproj_err_px"] for f in frames]
    check("每条记录都有重投影误差且为有限正数",
          all(isinstance(e, (int, float)) and e == e and e >= 0 for e in errs),
          "误差区间 %.3f ~ %.3f px" % (min(errs), max(errs)) if errs else "")

    per_side_ok = True
    for s, dict_ in mono.items():
        pairs = list(zip(dict_["used_files"], dict_["per_image_err_px"]))
        got = {f.get("pair_key"): f["reproj_err_px"] for f in frames if f["side"] == s}
        for k, e in pairs:
            if abs(got.get(k, -1) - e) > 1e-9:
                per_side_ok = False
    check("frames 里的误差与 mono.per_image_err_px 一一对得上", per_side_ok, "")

    if mode == "stereo":
        st = cal.get("stereo") or {}
        check("双目模式必须给出 R、T、基线",
              "R" in st and "T_mm" in st and st.get("baseline_mm", 0) > 0,
              "基线 %.3f mm" % (st.get("baseline_mm") or 0))
    else:
        check("单目模式不给 R、T（stereo 必须是 null）", cal.get("stereo") is None,
              "stereo=%s" % ("null" if cal.get("stereo") is None else "非空"))
        check("单目模式只含一侧", list(mono.keys()) == [mode.split("-")[-1]], "mono 侧：%s" % list(mono.keys()))

    # ---- 质量闸（真数据没有真值，但有两件事能自证不对）----
    import os
    W_, H_ = cal["image_size"]
    cover = []
    for f in frames:
        xs = [p[0] for p in f["corners"]]
        ys = [p[1] for p in f["corners"]]
        cover.append(((max(xs) - min(xs)) * (max(ys) - min(ys))) / (W_ * H_) * 100.0)
    cover_sorted = sorted(cover)
    med_cover = cover_sorted[len(cover_sorted) // 2] if cover_sorted else 0.0
    check("[质量] 板子占画面 ≥ 8%（太小则角点定不准、参数会虚高）", med_cover >= 8.0,
          "实测中位 %.1f%%" % med_cover)

    prof = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "采集台", "profile.json")
    fx_nominal = None
    if os.path.isfile(prof):
        p = json.load(open(prof, encoding="utf-8"))
        if p.get("focal_mm") and p.get("pixel_size_um"):
            fx_nominal = p["focal_mm"] * 1000.0 / p["pixel_size_um"]
    if fx_nominal:
        devs = {s: abs(m["fx"] - fx_nominal) / fx_nominal * 100.0 for s, m in mono.items()}
        worst = max(devs.items(), key=lambda kv: kv[1])
        check("[质量] 焦距与镜头标称值（%.0f px）相差 ≤ 10%%" % fx_nominal, worst[1] <= 10.0,
              "最大偏差 %s 侧 %.1f%%（%s）" % (worst[0], worst[1],
                                              "、".join("%s %.1f%%" % (k, v) for k, v in devs.items())))

    print("\n[小结] 通过 %d 条，失败 %d 条" % (N - len(FAILS), len(FAILS)))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
