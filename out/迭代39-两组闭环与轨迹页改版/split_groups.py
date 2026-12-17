# -*- coding: utf-8 -*-
"""把 20261216T115205_R0L2 的 18 对照片拆成两个 9 帧闭环会话（原会话原样保留）。

为什么是两组：
  前 9 张（原 P0001–P0009）= 远位闭环（Z≈1154 mm），后 9 张（原 P0010–P0018）= 近位闭环（Z≈1047 mm）。
  每组自己以本组第 1 张（屏幕「位置 1/5」）为起点，按 位置 1→2→3→4→5→4→3→2→1 走完一圈回到起点。

产物（数据/runs 下，进页面「会话」下拉即可看到）：
  20261216T115205_R0L2_闭环A-远位/   raw/left|right/P0001..P0009_*.png（原样复制，编号不变）
  20261216T115205_R0L2_闭环B-近位/   raw/left|right/P0001..P0009_*.png（原 P0010..P0018 顺序重编号）
每个目录带：
  session.json  复制原会话并改写 session_id / session_name / board（7×4·18 mm），记录拆分来源
  plan.json     理论轨迹：5 个屏幕位置 x0 与逐帧位置号 sequence（首尾同位置 0 → 闭环）
  split.json    原文件 ↔ 新文件对应表

跑法：.venv/Scripts/python.exe "out/迭代39-两组闭环与轨迹页改版/split_groups.py"
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNS = ROOT / "数据" / "runs"
SRC = RUNS / "20261216T115205_R0L2"

COLS, ROWS, SQ_MM, SQ_PX = 7, 4, 18.0, 243
W_SCREEN = 3200
MOVES = 5
SEQUENCE = [0, 1, 2, 3, 4, 3, 2, 1, 0]

GROUPS = [
    {"key": "A", "folder": "20261216T115205_R0L2_闭环A-远位",
     "display": "追踪板闭环 A · 远位（原第 1–9 张）", "src_frames": list(range(1, 10)),
     "where": "远位（整板中心 Z≈1154 mm）"},
    {"key": "B", "folder": "20261216T115205_R0L2_闭环B-近位",
     "display": "追踪板闭环 B · 近位（原第 10–18 张）", "src_frames": list(range(10, 19)),
     "where": "近位（整板中心 Z≈1047 mm）"},
]


def js_round(x: float) -> int:
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def positions():
    gw = (COLS + 1) * SQ_PX
    lo, hi = SQ_PX, W_SCREEN - gw - SQ_PX
    x0 = [js_round(lo + (hi - lo) * k / (MOVES - 1)) for k in range(MOVES)]
    mm = [round((x - x0[0]) * SQ_MM / SQ_PX, 6) for x in x0]
    return x0, mm


def build_plan(x0, mm):
    return {
        "schema": "dic-traj-plan/1",
        "kind": "tablet-track-loop",
        "source": "标定/board/tablet.html 追踪板（7×4 · 18 mm · 5 位置 · 5 状态闭环）",
        "cols": COLS, "rows": ROWS, "square_mm": SQ_MM, "square_px": SQ_PX,
        "mm_per_px": round(SQ_MM / SQ_PX, 9),
        "screen_px": [W_SCREEN, 2136],
        "positions_px": x0,
        "positions_mm": mm,
        "sequence": SEQUENCE,
        "closed_loop": True,
        "step_px_nominal": 192.5,
        "note": "positions_px 为 tablet.html geomOf() 取整后的 5 个位置格网左上角 x0（243/436/628/821/1013）；"
                "positions_mm=(x−243)×18/243；sequence 为逐帧位置号（0 起），首尾同为 0 即闭环回到起点。"
                "理论值是该步两帧 positions_mm 之差，所有角点相同（纯平移）。",
    }


def split_one(g, base_sj, plan):
    dst = RUNS / g["folder"]
    if dst.exists():
        raise SystemExit("目标已存在，先确认再删：%s" % dst)
    (dst / "raw" / "left").mkdir(parents=True)
    (dst / "raw" / "right").mkdir(parents=True)
    mapping = []
    for new_i, old_i in enumerate(g["src_frames"], start=1):
        for side, tag in (("left", "L"), ("right", "R")):
            src = SRC / "raw" / side / ("P%04d_%s.png" % (old_i, tag))
            out = dst / "raw" / side / ("P%04d_%s.png" % (new_i, tag))
            if not src.is_file():
                raise SystemExit("缺原图：%s（先确认原会话照片齐全）" % src)
            shutil.copy2(src, out)
            mapping.append({"new": "raw/%s/%s" % (side, out.name), "original": "raw/%s/%s" % (side, src.name),
                            "original_frame": old_i})
    sj = json.loads(json.dumps(base_sj, ensure_ascii=False))
    old_name = SRC.name
    sj["session_id"] = g["folder"]
    sj["session_name"] = {"current": g["display"], "previous": [base_sj.get("session_id") or old_name]}
    sj["board"] = {"cols": COLS, "rows": ROWS, "square_mm": SQ_MM,
                   "given": {"how": "拆分脚本按 tablet.html 追踪板写入", "note": "7×4 内角点，每格 18 mm"}}
    sj["split_from"] = {"session": old_name, "group": g["key"],
                        "original_frames": g["src_frames"], "renumbered_from_1": True,
                        "note": "由 %s 拆出的 9 帧闭环；第 1 帧（本组 P0001）与第 9 帧（P0009）同为屏幕位置 1/5。" % old_name}
    sj["note"] = ("拆分自 %s：%s，%s；本组 9 帧按 位置 1→2→3→4→5→4→3→2→1 闭环，理论轨迹见 plan.json。"
                  % (old_name, g["display"], g["where"]))
    (dst / "session.json").write_text(json.dumps(sj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (dst / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (dst / "split.json").write_text(json.dumps({
        "source_session": old_name, "group": g["key"], "display": g["display"],
        "frames": [{"new_index": i + 1, "original_index": old_i} for i, old_i in enumerate(g["src_frames"])],
        "files": mapping,
        "closed_loop": True,
        "note": "原会话照片未移动/未删除；这里全是复制。第 1 帧与第 9 帧同为位置 1/5，构成闭环。",
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dst, mapping


def main() -> int:
    if not SRC.is_dir():
        raise SystemExit("原会话不存在：%s" % SRC)
    base_sj = json.loads((SRC / "session.json").read_text(encoding="utf-8"))
    x0, mm = positions()
    plan = build_plan(x0, mm)
    print("理论位置 px:", x0)
    print("理论位置 mm:", mm, " 步距:", [round(mm[i + 1] - mm[i], 6) for i in range(4)])
    for g in GROUPS:
        dst, mapping = split_one(g, base_sj, plan)
        print("已拆分:", dst.name, "| 左 %d / 右 %d 张" % (
            len(list((dst / "raw" / "left").glob("*.png"))), len(list((dst / "raw" / "right").glob("*.png")))),
            "| 原帧:", g["src_frames"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
