#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把工作台的记录层清空到「只剩实验一 / 实验二」的状态（2026-11-28 重构，决策 D4 + D8）。

为什么是一个脚本而不是手点：
  清数据这个动作会被重复执行（换机器、重跑、演示前重置），写成脚本才能保证
  「每次清到同一个状态」。旧的三条「三角化算例」按 D8 删除，只留两条新实验；
  备份在 out/_重构前备份/<时间戳>/dic.db，随时能翻回去。

清哪些表：lab / section_read / handout / term_draft / task / upload_log / sync_log /
          conflict / sample_log / content_audit / learn_recite / step_progress
留哪张：  app_meta（库自身的版本与时间戳）

用法：
    .venv/Scripts/python.exe scripts/seed_labs.py            # 清空 + 种两条实验
    .venv/Scripts/python.exe scripts/seed_labs.py --dry-run  # 只打印会清掉什么
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "dic.db")

WIPE = ["lab", "section_read", "handout", "term_draft", "task", "upload_log",
        "sync_log", "conflict", "sample_log", "content_audit", "learn_recite",
        "step_progress"]

LABS = [
    {
        "id": "lab-0001", "seq": 1, "part": "A", "name": "实验一：单目标定",
        "goal": "用一块平面棋盘格标出单台相机的内参与畸变系数，用重投影误差验收。",
        "method": "张正友标定法（单机拍照：一台相机、人手动逐张按快门，不做自动连拍）→ 求单应 → 由旋转约束解 ω → 分解得 K → 解畸变 → 复核重投影误差。",
        "steps": [
            {"做什么": "打印并贴板", "怎么做": "棋盘格打印后贴到硬板上压平；格子边长用钢尺实测并记下来（标定要的是真实尺寸）。"},
            {"做什么": "摆放机位并单机拍照", "怎么做": "相机架稳不动，移动标定板；每一张都由人手动按快门单张拍下，不用自动连拍或连续采集。覆盖画面四角与中心，倾斜与远近都变，20 张以上。"},
            {"做什么": "检出角点", "怎么做": "OpenCV findChessboardCorners + cornerSubPix 亚像素；角点顺序要一致，否则后面的点对全错。"},
            {"做什么": "解内参", "怎么做": "先由点对解每张图的单应 H，再用 r1、r2 正交且等长两条约束解 ω，Cholesky 或 RQ 分解回 K。"},
            {"做什么": "解畸变并校正", "怎么做": "先径向后切向，解完在一张原图上做去畸变，看直线是否真的变直。"},
            {"做什么": "验收", "怎么做": "看重投影误差 RMS、fx/fy 一致性、覆盖度、单张突刺；不达标就补拍，不要靠调参硬压误差。"},
        ],
        "data": [], "results": [], "status": "planned", "owner": "",
        "tags": ["lab1", "单目标定"],
    },
    {
        "id": "lab-0002", "seq": 2, "part": "A", "name": "实验二：双目标定",
        "goal": "两台相机分别拍同一块静止的标定板（单机拍照：一次只用一台相机、人手动按快门），先各自标内参，再解两台相机之间的旋转与平移，用于三角化。",
        "method": "单机手动拍照（左、右各拍一组）→ 左右各自单目标定 → 用同一板位的点对做立体标定（stereoCalibrate）解 R、t → 三角化已知尺寸验证。",
        "steps": [
            {"做什么": "左右各拍一组（单机手动）", "怎么做": "标定板摆好保持不动：先用左相机手动拍一组，再用右相机手动拍一组，每组 20 张以上，两组板位尽量一一对应。pair_capture_v8.py 是可选连拍工具、需单独运行（工作台不提供采集按钮）；本实验记录的数据是手动单张拍的，不用它也能做完。"},
            {"做什么": "左右各自单目标定", "怎么做": "各自跑完实验一的流程，得到内参与畸变；两台都达标才继续。"},
            {"做什么": "立体标定", "怎么做": "同一板位的左、右两张图找同一组角点，解 R、t；注意标定板在左右图里的可见部分可能不同。"},
            {"做什么": "三角化验证", "怎么做": "用已知板宽的角点做三角化，量 3D 点误差；工程上按 < 1 mm 验收。"},
            {"做什么": "记录", "怎么做": "把内参、畸变、R、t、重投影误差、三角化误差写进本页的实验数据与结果。"},
        ],
        "data": [], "results": [], "status": "planned", "owner": "",
        "tags": ["lab2", "双目标定"],
    },
    {
        "id": "lab-0003", "seq": 3, "part": "A", "name": "实验三：轨迹追踪",
        "goal": "使用平板追踪板（7×4·18 mm）与已标定好的双目结果进行三维轨迹追踪；本实验不重新标定，只用之前的标定结果做角点匹配、三角化和毫米换算。",
        "method": "复用平板标定板（11×8·10 mm）的单目内参与合成双目外参 → 对同一瞬间左右照片做角点检测与同名匹配 → 双目三角化 → 与名义位置序列比较位移误差。",
        "steps": [
            {"做什么": "准备标定结果", "怎么做": "用平板标定板 11×8·10 mm 分别完成左右单目标定，再用同一瞬间的双目会话做合成双目，得到内参与外参；实验三不再重新标定。"},
            {"做什么": "摆放追踪板", "怎么做": "平板切到追踪板（7×4·18 mm）并全屏显示，用直尺校验实际每格毫米数；保持相机不动。"},
            {"做什么": "按位置序列拍摄", "怎么做": "按 5 个位置（0→1→2→3→4→3→2→1→0）让平板依次移动，每个位置用双目各拍一对照片；前 9 帧与后 9 帧分别在远位、近位完成。"},
            {"做什么": "轨迹追踪", "怎么做": "在轨迹页选会话、追踪方式双目立体、标定来源选合成双目结果，输出整板中心与角点的三维坐标、位移曲线和 CSV。"},
            {"做什么": "误差核对", "怎么做": "把重建角点与名义 18 mm 网格做刚体配准，按板面 X 方向比较各位置位移与名义位置，检查 Y/Z 串扰与闭合误差。"}
        ],
        "data": [], "results": [], "status": "planned", "owner": "",
        "tags": ["lab3", "轨迹追踪"],
    },
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not os.path.isfile(DB):
        print("[x] 找不到 dic.db：%s" % DB)
        return 1

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    report = []
    for t in WIPE:
        try:
            n = conn.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0]
        except sqlite3.OperationalError:
            continue
        report.append("%s=%d" % (t, n))
    print("[现状] " + " ".join(report))
    if args.dry_run:
        print("[dry-run] 不写盘")
        return 0

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with conn:
        for t in WIPE:
            try:
                conn.execute('DELETE FROM "%s"' % t)
            except sqlite3.OperationalError:
                pass
        for lab in LABS:
            conn.execute(
                "INSERT INTO lab(id,seq,part,name,goal,method,steps,data,results,status,owner,tags,"
                "origin,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (lab["id"], lab["seq"], lab["part"], lab["name"], lab["goal"], lab["method"],
                 json.dumps(lab["steps"], ensure_ascii=False),
                 json.dumps(lab["data"], ensure_ascii=False),
                 json.dumps(lab["results"], ensure_ascii=False),
                 lab["status"], lab["owner"], json.dumps(lab["tags"], ensure_ascii=False),
                 "self", now, now))
    n = conn.execute("SELECT COUNT(*) FROM lab").fetchone()[0]
    print("[完成] lab 表 %d 条：%s" % (n, "、".join(l["name"] for l in LABS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
