# -*- coding: utf-8 -*-
"""实验五 · 从 Excel 真值表 + 数据/runs 里的现存照片，重建「真值 ↔ 照片」固定配对。

把每列会话的读数按行序钉到该会话现存照片的先后顺序上（照片编号跳号不影响），
写到 <可写数据目录>/data/bridge_truth_binding.json —— 实验五页面打开时自动读它填表。

用法： .venv/Scripts/python.exe scripts/bind_bridge_truth.py [--truth 图片数据整理.xlsx] [--out 路径]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import bridge_binding  # noqa: E402
import bridge_truth  # noqa: E402

DEFAULT_TRUTH = Path(r"C:\Users\admin\Desktop\图片数据整理.xlsx")
FALLBACK_TRUTH = ROOT / ".scratch" / "deflection" / "input.xlsx"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--truth", default=str(DEFAULT_TRUTH))
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    p = Path(a.truth)
    if not p.is_file():
        p = FALLBACK_TRUTH
    if not p.is_file():
        raise SystemExit("真值表找不到：%s" % a.truth)
    parsed = bridge_truth.parse_truth_xlsx(p.read_bytes())
    binding = bridge_binding.build_binding(parsed["blocks"], p.name)
    if a.out:
        Path(a.out).write_text(json.dumps(binding, ensure_ascii=False, indent=1), encoding="utf-8")
        where = a.out
    else:
        bridge_binding.save_binding(binding)
        where = str(bridge_binding.binding_path())
    tot = bad = 0
    for b in binding["blocks"]:
        for sid, e in b["sessions"].items():
            tot += 1
            if not e["count_ok"]:
                bad += 1
            pairs = " ".join("%d→%s" % (x["no"], x["pair"]) for x in e["bindings"])
            print("%s | %s | 照片 %d 张 / 真值 %d 条%s | 缺号 %s" % (
                sid, b["label"], e["n_pairs"], e["n_values"], "" if e["count_ok"] else "（对不上！）",
                e["missing_numbers"] or "无"))
            print("    " + pairs)
    print("saved:", where)
    print("sessions=%d  count_mismatch=%d  warnings=%s" % (tot, bad, parsed.get("warnings") or []))


if __name__ == "__main__":
    main()