# -*- coding: utf-8 -*-
"""实验五 · 挠度对比结果导出 Excel（算法统一为 LOESS 局部二次）。
只依赖 xlsx_min 与算好的结果字典（bridge_core.analyze 的返回）。"""
from __future__ import annotations

import time


def _status_text(r):
    if not r.get("use"):
        return "没用"
    if not r.get("ok"):
        return "没算成"
    st = r.get("status") or "ok"
    if st == "ok":
        return "正常"
    if st == "ok_extrapolated":
        return "外推(谨慎)"
    return str(st)


def _interp_bits(st):
    """一级的 LOESS 插值明细：所用点 / 权重 / 带宽 / 外推。"""
    it = st.get("interp") or {}
    w = " / ".join("%.3f" % float(x) for x in (it.get("weights") or []))
    return {"points": it.get("points") or "", "weights": w,
            "h": it.get("h_mm"), "extrap": bool(it.get("extrap")), "k": it.get("k")}


def export_xlsx(result):
    """把算好的结果做成 Excel。返回 (字节, 文件名)。"""
    if not isinstance(result, dict) or not isinstance(result.get("stages"), list) or not result["stages"]:
        raise ValueError("还没有算好的结果，先点「计算对比」再导出")
    import xlsx_min

    def nz(v):
        return "" if v is None else v

    head = ["序号", "照片", "阶段", "荷载", "表读数(mm)", "表位移(mm)", "待求点x(mm)", "相机挠度(mm)",
            "转角θ(°)", "差值(mm)", "相对误差(%)", "外推", "所用的已知点", "权重", "带宽h(mm)",
            "重投影(px)", "状态", "说明"]
    rows = [head]
    for r in result["stages"]:
        pr = r.get("probe") or {}
        tg = r.get("target") or {}
        ib = _interp_bits(r)
        note = r.get("why") or ""
        if (r.get("use") and not r.get("ok") and not pr.get("ok") and pr.get("reason")):
            note = "测头识别失败：" + str(pr.get("reason"))
        rows.append([r.get("no"), r.get("pair"), r.get("phase_label") or "", nz(r.get("load")),
                     nz(r.get("dial_mm")), nz(r.get("dial_disp_mm")), nz(tg.get("s_mm")), nz(r.get("cam_down_mm")),
                     nz(r.get("cam_theta_deg")), nz(r.get("diff_mm")), nz(r.get("rel_pct")),
                     ("是" if ib["extrap"] else "否") if r.get("ok") else "", ib["points"], ib["weights"],
                     ib["h"] if r.get("ok") else "", nz(r.get("reproj_rms_px")), _status_text(r), note])

    known_rows = [["序号", "照片", "点编号", "列号(1基)", "角点序号(0基)", "像素u", "像素v", "沿行x(mm)",
                   "竖向位移dy(mm)", "水平位移dx(mm)", "前后位移dz(mm)"]]
    for r in result["stages"]:
        for k in (r.get("known") or []):
            px = k.get("px") or [None, None]
            known_rows.append([r.get("no"), r.get("pair"), k.get("id"), k.get("col_no"), k.get("index"),
                               px[0], px[1], k.get("s_mm"), k.get("dy_mm"), k.get("dx_mm"), k.get("depth_mm")])

    s = result.get("summary") or {}
    cal = result.get("calib") or {}
    ext = result.get("extrinsic_note") if result.get("extrinsic_resolved") else ""
    notes = [["项目", "内容"],
             ["试验会话", str(result.get("session") or "")],
             ["标定来源", str(result.get("calib_session") or "")],
             ["内参来源", result.get("intrinsics_note") or "标定来源自带"],
             ["外参来源", ext or "标定来源写的外参（与本次照片相符）"],
             ["双目标定基线(mm)", cal.get("baseline_mm")],
             ["双目标定重投影RMS(px)", cal.get("rms_px")],
             ["棋盘格内角点", "%s × %s" % (result.get("cols"), result.get("rows"))],
             ["格子边长标称值(mm)", result.get("square_mm")],
             ["重建出的实测格长(mm)", result.get("grid_spacing_mm")],
             ["实测格长说明", "由标定尺度的三维重建量出；与标称不一致只提示打印/标靶偏大偏小，测量仍按标定尺度，不按标称格长改"],
             ["0 点（空载）", str((result.get("reference") or {}).get("pair") or "")],
             ["表的方向", "向下挠读数变大" if s.get("dial_dir", 1) > 0 else "向下挠读数变小"],
             ["参与对比级数", s.get("n_compared")],
             ["相机最大挠度(mm)", s.get("max_cam_down_mm")],
             ["最大绝对差值(mm)", s.get("max_abs_diff_mm")],
             ["差值均方根RMS(mm)", s.get("rms_diff_mm")],
             ["最大相对误差(%)", s.get("max_rel_pct")],
             ["测头识别失败级数", s.get("n_probe_failed")],
             ["外推级数", s.get("n_extrapolated")],
             ["算法", "① 测头：左相机照片里用探杆灰度模板做归一化互相关（抗亮度变化），模板中心横坐标 = 测头中线；"
                      "② 待求点：测头中线与最下面一行网格线的交点，沿行位置 xq（mm，从 P1 起算）；"
                      "③ 已知点：最下面一行内角点 P1..Pn（画面从左到右）相对 0 点的竖向位移 dy（相机系 Y 向下为正）；"
                      "④ 在 xq 处用 LOESS 局部二次插值：取最近 %s 点（不足取全部），tricube 权重 w=(1-(d/h)^3)^3，"
                      "h=%s×最远邻点距离，拟合 a·t²+b·t+c，取常数项 c 为挠度、b 为斜率（转角 = atan(b)）；"
                      "⑤ 差值 = 相机挠度 − 表位移；相对误差 = |差值| ÷ |表位移| × 100%%（表位移 < 0.05 mm 不显示）。"
                      % (result.get("loess_k") or 4, result.get("loess_widen") or 1.2)],
             ["导出时间", time.strftime("%Y-%m-%d %H:%M:%S")]]
    data = xlsx_min.build_xlsx([
        {"name": "逐级对照", "rows": rows, "widths": [6, 10, 7, 7, 9, 9, 9, 10, 9, 9, 10, 6, 12, 22, 9, 9, 11, 30]},
        {"name": "已知点", "rows": known_rows, "widths": [6, 10, 8, 9, 11, 10, 10, 11, 13, 13, 13]},
        {"name": "说明", "rows": notes, "widths": [22, 120]},
    ])
    fname = "挠度对比_%s.xlsx" % (result.get("session") or time.strftime("%Y%m%d-%H%M%S"))
    return data, fname


def export_batch_xlsx(results):
    """把多次会话的结果合成一本工作簿（总览 / 已知点 / 会话统计 / 说明）。"""
    if not isinstance(results, list) or not results:
        raise ValueError("还没有算好的结果")
    import xlsx_min
    from collections import Counter
    cnt = Counter()
    for r in results:
        blk = "%d×%d / %g mm" % (int(r.get("cols") or 0), int(r.get("rows") or 0), float(r.get("square_mm") or 0))
        cnt[blk] += 1
    group = {}
    for i, k in enumerate(sorted(cnt)):
        group[k] = "第%d组" % (i + 1)
    head = ["会话", "标靶(内角点/格长)", "分组", "照片", "阶段", "表读数(mm)", "表位移(mm)", "待求点x(mm)",
            "相机挠度(mm)", "转角θ(°)", "差值(mm)", "相对误差(%)", "所用的已知点", "外推", "状态"]
    over = [head]
    known = [["会话", "照片", "点编号", "列号(1基)", "像素u", "像素v", "沿行x(mm)", "竖向位移dy(mm)",
              "水平位移dx(mm)", "前后位移dz(mm)"]]
    sess_stat = [["会话", "标靶", "参与对比级数", "相机最大挠度(mm)", "最大绝对差值(mm)", "差值RMS(mm)",
                  "最大相对误差(%)", "外推级数", "重建格长(mm)", "外参来源", "内参来源"]]
    for r in results:
        sess = str(r.get("session") or "")
        blk = "%d×%d / %g mm" % (int(r.get("cols") or 0), int(r.get("rows") or 0), float(r.get("square_mm") or 0))
        grp = group.get(blk, "")
        for st in r.get("stages") or []:
            t = st.get("target") or {}
            ib = _interp_bits(st)
            over.append([sess, blk, grp, st.get("pair"), st.get("phase_label") or "", st.get("dial_mm"),
                         st.get("dial_disp_mm"), t.get("s_mm"), st.get("cam_down_mm"), st.get("cam_theta_deg"),
                         st.get("diff_mm"), st.get("rel_pct"), ib["points"] if st.get("ok") else "",
                         ("是" if ib["extrap"] else "否") if st.get("ok") else "", _status_text(st)])
            for k in st.get("known") or []:
                px = k.get("px") or [None, None]
                known.append([sess, st.get("pair"), k.get("id"), k.get("col_no"), px[0], px[1], k.get("s_mm"),
                              k.get("dy_mm"), k.get("dx_mm"), k.get("depth_mm")])
        s = r.get("summary") or {}
        sess_stat.append([sess, blk, s.get("n_compared"), s.get("max_cam_down_mm"), s.get("max_abs_diff_mm"),
                          s.get("rms_diff_mm"), s.get("max_rel_pct"), s.get("n_extrapolated"),
                          r.get("grid_spacing_mm"), r.get("extrinsic_kind") or "calib",
                          r.get("intrinsics_note") or ""])
    notes = [["项目", "内容"],
             ["数据来源", "图片数据整理.xlsx：每列一个会话（表头=会话名），按列内行序（加/卸）与现存照片先后顺序一一对应；照片编号跳号不影响"],
             ["内参来源", "左相机 20261216Tzuo、右相机 20261216Tyou（两次单目标定，各 28 张，RMS 0.12 px）"],
             ["外参来源", "标定来源 20261223T154356_R0L2 的双目基线/转角；它只和 23 号那 2 场对得上（复投影 0.58 px）。"
                          "24 号 11 场用它算会重投影 2.3~10 px、3 mm 靶重建格长 3.47 mm（偏大 16%），"
                          "故 24 号 4 场 3 mm 用当天照片各自重解的外参（基线 167~169 mm、转角 6.25~6.38°），"
                          "7 场 5 mm 太小借当天 154334 那套。"],
             ["算法", "测头=探杆灰度模板归一化互相关（抗亮度变化）取中线；待求点=中线与最下面一行网格线交点；"
                      "已知点=最下面一行角点 P1..Pn 的竖向位移；插值统一用 LOESS 局部二次（最近 4 点 tricube 权重，h=1.2×最远邻点）"],
             ["指标", "差值 = 相机挠度 − 表位移；相对误差 = |差值| ÷ |表位移| × 100%（表位移 < 0.05 mm 不显示）"],
             ["导出时间", time.strftime("%Y-%m-%d %H:%M:%S")]]
    data = xlsx_min.build_xlsx([
        {"name": "总览", "rows": over, "widths": [24, 18, 8, 8, 7, 10, 10, 11, 12, 10, 9, 10, 12, 6, 10]},
        {"name": "已知点", "rows": known, "widths": [24, 8, 8, 9, 10, 10, 11, 13, 13, 13]},
        {"name": "会话统计", "rows": sess_stat, "widths": [24, 18, 10, 12, 12, 10, 11, 8, 11, 12, 30]},
        {"name": "说明", "rows": notes, "widths": [20, 120]},
    ])
    return data, "挠度对比_全部会话.xlsx"
