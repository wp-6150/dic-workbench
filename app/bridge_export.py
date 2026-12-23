# -*- coding: utf-8 -*-
"""实验五 · 挠度对比结果导出 Excel（三张表：逐级对照 / 列明细 / 说明）。
从 bridge_core 拆出来（单文件 20 KB 上限），只依赖 xlsx_min 与算好的结果字典。"""
from __future__ import annotations

import time


def _status_text(r):
    if not r.get("ok"):
        return "没算成" if r.get("use") else "没用"
    if (r.get("status") or "ok") == "ok":
        return "正常"
    miss = (r.get("column_pick") or {}).get("missing") or []
    if miss:
        return "缺" + "、".join("左邻列" if m == "left" else "右邻列" for m in miss)
    return str(r.get("status"))


def export_xlsx(result):
    """把算好的结果做成 Excel。返回 (字节, 文件名)。"""
    if not isinstance(result, dict) or not isinstance(result.get("stages"), list) or not result["stages"]:
        raise ValueError("还没有算好的结果，先点「计算对比」再导出")
    import xlsx_min

    def nz(v):
        return "" if v is None else v

    head = ["序号", "照片", "阶段", "荷载", "表读数(mm)", "表位移(mm)", "相机挠度·加权(mm)", "差值(mm)",
            "相对误差(%)", "测头中心x(px)", "测头中心y(px)", "测头外接框(px)", "中心列", "选用列", "缺列",
            "重投影(px)", "状态", "说明"]
    rows = [head]
    detail = [["序号", "照片", "阶段", "列", "角色", "角点序号(0基)", "角点像素坐标(u,v)", "列均值u(px)",
               "列均值v(px)", "到测头水平距离(px)", "归一化权重", "该列竖向位移(mm)", "该列水平位移(mm)",
               "该列前后位移(mm)"]]
    role_cn = {"center": "中心列", "left": "左邻列", "right": "右邻列"}
    for r in result["stages"]:
        pr = r.get("probe") or {}
        pick = r.get("column_pick") or {}
        pc = pr.get("center") if pr.get("ok") else None
        bb = pr.get("bbox") if pr.get("ok") else None
        miss = pick.get("missing") or []
        miss_txt = "无" if not miss else "、".join("左邻列" if m == "left" else "右邻列" for m in miss)
        note = r.get("why") or ""
        if not pr.get("ok") and pr.get("reason"):
            note = "测头识别失败：" + str(pr.get("reason"))
        rows.append([r.get("no"), r.get("pair"), r.get("phase_label") or "", nz(r.get("load")),
                     nz(r.get("dial_mm")), nz(r.get("dial_disp_mm")), nz(r.get("cam_down_mm")),
                     nz(r.get("diff_mm")), nz(r.get("rel_pct")),
                     pc[0] if pc else "", pc[1] if pc else "",
                     ("%s,%s,%s,%s" % tuple(bb)) if bb else "",
                     ("第%d列" % pick["center_col_no"]) if pick.get("ok") else "",
                     "、".join("第%d列" % c for c in pick.get("selected_col_no") or []) if pick.get("ok") else "",
                     miss_txt if pick.get("ok") else "",
                     nz(r.get("reproj_rms_px")), _status_text(r), note])
        for c in r.get("columns") or []:
            corners = " ".join("(%.2f,%.2f)" % (p[0], p[1]) for p in (c.get("corners_px") or []))
            detail.append([r.get("no"), r.get("pair"), r.get("phase_label") or "", c.get("col_no"),
                           role_cn.get(c.get("role"), c.get("role") or ""),
                           ",".join(str(i) for i in (c.get("corner_indices") or [])),
                           corners, c.get("mean_u"), c.get("mean_v"), c.get("distance_px"),
                           c.get("weight"), c.get("down_mm"), c.get("right_mm"), c.get("depth_mm")])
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
             ["测头识别失败级数", s.get("n_probe_failed")],
             ["缺邻列级数", s.get("n_missing_neighbor")],
             ["算法", "① 测头识别：在左相机照片里把高亮金属反光块按横坐标聚成一根竖直探杆，取反光像素质心为测头中心；"
                      "② 中心列：从测头中心沿垂直向上找最近的内角点，它所在的列即中心列；"
                      "③ 选列：中心列 + 左右相邻列（缺哪列就只用实际存在的列并重新归一化）；"
                      "④ 各列内角点求像素平均坐标 (u,v)；"
                      "⑤ 权重（非线性，不能用线性分摊——梁的挠度沿梁不是直线）：d_i = |第 i 列平均横坐标 − 测头中心横坐标|，"
                      "w_i = (1/d_i²) ÷ Σ(1/d_j²)（平方反比，距离越近权重越大，距离 2:1 时权重 4:1；d=0 时该列独占权重）；"
                      "⑥ 每列竖向位移 = 该列所有角点三维坐标相对 0 点位移（相机系 Y 向下为正）的平均；"
                      "⑦ 相机挠度 = Σ w_i × 该列竖向位移；差值 = 相机挠度 − 表位移；"
                      "相对误差 = |差值| ÷ |表位移| × 100%（表位移 < 0.05 mm 不显示）"],
             ["导出时间", time.strftime("%Y-%m-%d %H:%M:%S")]]
    data = xlsx_min.build_xlsx([
        {"name": "逐级对照", "rows": rows, "widths": [6, 10, 7, 7, 9, 9, 14, 9, 10, 11, 11, 20, 9, 14, 10, 10, 14, 30]},
        {"name": "列明细", "rows": detail, "widths": [6, 10, 7, 7, 8, 16, 60, 10, 10, 14, 10, 13, 13, 13]},
        {"name": "说明", "rows": notes, "widths": [22, 120]},
    ])
    fname = "挠度对比_%s.xlsx" % (result.get("session") or time.strftime("%Y%m%d-%H%M%S"))
    return data, fname
