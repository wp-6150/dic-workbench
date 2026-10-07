#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""内容缺陷修复 · 第 01 轮

来自 out/迭代01-首轮体验与三个死接口/content.json（指导教师登记，persona=teacher, kind=content）：
  CN-01  terms.json  t04.formula  张正友法第二条约束多乘了一个 K^{-T}
  CN-02  terms.json  t02.code     calibrateCamera 返回的第 1 个值 → 应为第 2 个
  CN-03  pipeline.json a5.trap    「三人各用各的单相机时做不了」过于绝对
  CN-04  pipeline.json a2.call/accept  铺满 2/3 与 覆盖度 >90% 口径不一致

纪律（照《agent小组-体验反馈迭代》§A.6）：
  备份 → 回依据比对 → 订正 → 留台账。改完必须能说清「前 → 后 + 依据」。
用法：python scripts/fix_content_01.py            # 预演，只打印
      python scripts/fix_content_01.py --apply    # 真改
"""
import json
import os
import shutil
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
APPLY = "--apply" in sys.argv
TS = datetime.now().strftime("%Y%m%d-%H%M%S")


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def save(name, obj):
    p = os.path.join(DATA, name)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(p + ".tmp", p)


def backup(name):
    src, dst = os.path.join(DATA, name), os.path.join(DATA, f"{name}.bak-{TS}")
    if APPLY:
        shutil.copy2(src, dst)
    return os.path.basename(dst)


FIXES = []

# --------------------------------------------------------------------- CN-01
# 依据：Zhang Z., A Flexible New Technique for Camera Calibration, TPAMI 2000, §3.1 式(5)
#   h1^T K^-T K^-1 h2 = 0   且   h1^T K^-T K^-1 h1 = h2^T K^-T K^-1 h2
# （原写成 ‖K^-T K^-1 h1‖ = ‖K^-T K^-1 h2‖，左边等于 ‖B h1‖，不是同一表达式）
CN01_NEW = (r"\text{每张图求 }H \;\Rightarrow\; "
            r"h_1^\top K^{-\top}K^{-1}h_2=0,\; "
            r"h_1^\top K^{-\top}K^{-1}h_1=h_2^\top K^{-\top}K^{-1}h_2")

# --------------------------------------------------------------------- CN-02
# 依据：cv2.calibrateCamera 返回 retval, cameraMatrix, distCoeffs, rvecs, tvecs
#   retval = 重投影误差 RMS（第 1 个），cameraMatrix = 内参 K（第 2 个）
CN02_NEW = ("`cv2.calibrateCamera` 返回的**第 2 个**值（第 1 个是 `retval`，即重投影误差 RMS）；"
            "MATLAB `cameraParams.IntrinsicMatrix`（**是 K 的转置**）")

# --------------------------------------------------------------------- CN-03
# 依据：外参永远是「相对某个世界系」的位姿，世界系选择带 gauge 自由度。
#   单相机把标定板平面取作世界系时 solvePnP 完全可解；缺共享世界系时
#   无意义的只是「跨相机」的相对位姿换算。
CN03_NEW = ("单相机把标定板平面取作世界系时，solvePnP 求出的板位姿本身就是外参，是可以做的；"
            "真正做不了的是**三人之间共享同一个世界系** —— 各算各的会得到自洽却互不相容的位姿，"
            "拼到一起立刻穿模。所以 A5 的前置任务不是算外参，而是先约定世界系（公共靶标 / 全站仪）")

# --------------------------------------------------------------------- CN-04
# 依据：单帧标定板占画面过大（>90%）时边缘角点会贴边甚至越界，检测反而不可靠；
#   常见建议是单帧占 1/3～2/3 且完整落在画面内。「> 90%」应指多帧的累计覆盖。
CN04_CALL_NEW = "同上，锁定曝光与对焦；单帧标定板完整落在画面内、约占画面 1/3～2/3，多帧姿态铺满四角"
CN04_ACCEPT_NEW = "≥ 15 张有效图，姿态覆盖倾斜、旋转、远近；多帧累计覆盖画面 > 90%（口径为累计覆盖，非单帧面积占比）"

# 总览验收线：把口径写进描述
ACCEPT_DESC_NEW = "多帧累计覆盖画面，非单帧面积占比"


def main():
    print("=" * 70)
    print(f"内容缺陷修复 01   {'【真改】' if APPLY else '【预演，未写盘】'}")
    print("=" * 70)

    if APPLY:
        for n in ("terms.json", "pipeline.json"):
            print(f"  备份 → {backup(n)}")

    terms = load("terms.json")
    changed = []
    for t in terms:
        if t["id"] == "t04":
            changed.append(("CN-01", "t04.formula", t["formula"], CN01_NEW))
            t["formula"] = CN01_NEW
        if t["id"] == "t02":
            changed.append(("CN-02", "t02.code", t["code"], CN02_NEW))
            t["code"] = CN02_NEW

    pl = load("pipeline.json")
    for s in pl.get("steps", []):
        if s["id"] == "a5":
            changed.append(("CN-03", "a5.trap", s["trap"], CN03_NEW))
            s["trap"] = CN03_NEW
        if s["id"] == "a2":
            changed.append(("CN-04", "a2.call", s["call"], CN04_CALL_NEW))
            changed.append(("CN-04", "a2.accept", s["accept"], CN04_ACCEPT_NEW))
            s["call"] = CN04_CALL_NEW
            s["accept"] = CN04_ACCEPT_NEW

    for cid, field, before, after in changed:
        print(f"\n[{cid}] {field}")
        print(f"  前: {before}")
        print(f"  后: {after}")

    if APPLY:
        save("terms.json", terms)
        save("pipeline.json", pl)
        print("\n已写盘。下一步：重启服务并复核（python app/server.py）")
    print(f"\n共 {len(changed)} 处。")


if __name__ == "__main__":
    main()
