# -*- coding: utf-8 -*-
"""实验五 · 挠度对比结果导出 Excel（两张表：逐级对照 / 说明）。
从 bridge_core 拆出来（单文件 20 KB 上限），只依赖 xlsx_min 与算好的结果字典。"""
from __future__ import annotations

import time


def export_xlsx(result):
    """把算好的结果做成 Excel。返回 (字节, 文件名)。"""
    if not isinstance(result, dict) or not isinstance(result.get("stages"), list) or not result["stages"]:
        raise ValueError("还没有算好的结果，先点「计算对比」再导出")
    import xlsx_min
    head = ["序号", "照片", "阶段", "荷载", "表读数(mm)", "表位移(mm)", "相机挠度(mm)",
            "水平位移(mm)", "前后位移(mm)", "角点离散(mm)", "立体重投影(px)", "差值(mm)",
            "相对误差(%)", "状态"]

    def nz(v):
        return "" if v is None else v

    rows = [head]
    for r in result["stages"]:
        rows.append([r.get("no"), r.get("pair"), r.get("phase_label") or "",
                     nz(r.get("load")), nz(r.get("dial_mm")), nz(r.get("dial_disp_mm")),
                     nz(r.get("cam_down_mm")), nz(r.get("cam_right_mm")), nz(r.get("cam_depth_mm")),
                     nz(r.get("cam_spread_mm")), nz(r.get("reproj_rms_px")), nz(r.get("diff_mm")),
                     nz(r.get("rel_pct")), "正常" if r.get("ok") else (r.get("why") or "")])
    ref = result.get("reference") or {}
    cal = result.get("calib") or {}
    s = result.get("summary") or {}
    ext = result.get("extrinsic_note") if result.get("extrinsic_resolved") else ""
    notes = [["项目", "内容"],
             ["试验会话", str(result.get("session") or "")],
             ["标定来源", str(result.get("calib_session") or "")],
             ["内参来源", result.get("intrinsics_note") or "标定来源自带"],
             ["外参来源", ext or "标定来源写的外参（与本次照片相符）"],
             ["双目标定基线(mm)", cal.get("baseline_mm")],
             ["双目标定重投影RMS(px)", cal.get("rms_px")],
             ["棋盘格内角点", "%s × %s" % (result.get("cols"), result.get("rows"))],
             ["格子边长(mm)", result.get("square_mm")],
             ["0 点（空载）", str(ref.get("pair") or "")],
             ["0 点表读数(mm)", ref.get("dial_mm") if ref.get("dial_mm") is not None else "没填"],
             ["表的方向", "向下挠读数变大" if s.get("dial_dir", 1) > 0 else "向下挠读数变小"],
             ["参与对比级数", s.get("n_compared")],
             ["相机最大挠度(mm)", s.get("max_cam_down_mm")],
             ["最大绝对差值(mm)", s.get("max_abs_diff_mm")],
             ["差值均方根RMS(mm)", s.get("rms_diff_mm")],
             ["最大相对误差(%)", s.get("max_rel_pct")],
             ["算法", "每级把左右照片的棋盘格内角点三角化成左相机系三维坐标(mm)，位移 = 该级 − 0 点；"
                      "相机挠度 = 所有角点竖向（Y，向下为正）位移的平均；差值 = 相机挠度 − 表位移；"
                      "相对误差 = |差值| ÷ |表位移| × 100%（表位移小于 0.05 mm 时不显示，免得除以接近 0 的数）"],
             ["导出时间", time.strftime("%Y-%m-%d %H:%M:%S")]]
    data = xlsx_min.build_xlsx([
        {"name": "逐级对照", "rows": rows,
         "widths": [6, 10, 8, 9, 11, 11, 12, 11, 11, 12, 13, 10, 11, 34]},
        {"name": "说明", "rows": notes, "widths": [22, 96]},
    ])
    fname = "挠度对比_%s.xlsx" % (result.get("session") or time.strftime("%Y%m%d-%H%M%S"))
    return data, fname
