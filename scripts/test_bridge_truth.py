# -*- coding: utf-8 -*-
"""实验五真值表解析自检（不起服务、不碰真数据）：

① 用 xlsx_min.build_xlsx 造一份同版式的合成表（两段、若干会话、9 行、含空行/空单元格/坏读数），
   核对 parse_truth_xlsx 的块数、cols/rows/square_mm、会话名、values 顺序与数值、phases、seq；
② 若 .scratch/deflection/input.xlsx 存在，解析真实表并打印每个会话的条数与首尾值（应为 9 条）；
③ 把 api_bridge.api_bridge_truth 当普通 async 函数 await 调一次，验证 base64 入口与 5 MB 上限。

用法：  .venv/Scripts/python.exe scripts/test_bridge_truth.py
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

import xlsx_min  # noqa: E402
from bridge_truth import parse_truth_xlsx  # noqa: E402
import api_bridge  # noqa: E402

SEQ9 = [0, 1, 2, 3, 4, 3, 2, 1, 0]
TYPES9 = ["加", "加", "加", "加", "加", "卸", "卸", "卸", "卸"]
PHASES9 = ["load"] * 5 + ["unload"] * 4

S1 = "20261224T155327_R0L2"
S2 = "20261224T155722_R0L2"
S3 = "20261224T160107_R0L2"
T1 = "20261223T155657_R0L2"
T2 = "20261223T160133_R0L2"

V1 = [6.99, 7.23, 7.47, 7.72, 7.96, 7.72, 7.47, 7.23, 6.99]
V2 = [6.98, 7.22, 7.46, 7.71, 7.95, 7.71, 7.46, 7.22, 6.98]
V3 = [7, 7.24, 7.47, 7.72, 7.96, 7.72, 7.47, 7.24, 7]
W1 = [7.01, 7.24, 7.47, 7.72, 7.96, 7.73, 7.48, 7.24, 7.0]
W2 = [7.0, 7.24, 7.47, 7.72, 7.96, 7.72, 7.47, 7.24, 7.0]


def make_synth_xlsx():
    """合成两段真值表：行号与真实表一致（标题行 → 表头行 → 9 行读数），中间夹空行和坏读数行。"""
    rows = [
        ["标靶尺寸5*5 5mm", None, "采集对话"],            # 第 1 行
        ["类型", "序号", S1, S2, S3],                       # 第 2 行
    ]
    for i in range(9):
        rows.append([TYPES9[i], SEQ9[i], V1[i], V2[i], V3[i]])   # 第 3..11 行
    rows.append([])                                         # 第 12 行：空行
    rows.append([None, None, None])                         # 第 13 行：全空单元格
    rows.append(["标靶尺寸12*9 3mm", None, "采集对话"])     # 第 14 行
    rows.append(["类型", "序号", T1, T2, None])              # 第 15 行：含空单元格
    for i in range(9):
        rows.append([TYPES9[i], SEQ9[i], W1[i], W2[i]])     # 第 16..24 行
    rows.append(["加", 9, 7.5, "坏读数", None])             # 第 25 行：T2 不是数字 → 整行跳过
    rows.append([])                                         # 第 26 行：空行
    return xlsx_min.build_xlsx([{"name": "图片数据整理", "rows": rows}])


def main():
    fails = []

    def chk(title, ok, detail=""):
        line = "%s %s" % ("[通过]" if ok else "[失败]", title)
        if detail != "":
            line += "  (%s)" % detail
        print(line)
        if not ok:
            fails.append(title)

    # ---------------- 一、合成表 ----------------
    data = make_synth_xlsx()
    res = parse_truth_xlsx(data)
    chk("合成表解析成功且顶层键固定",
        res.get("ok") is True and set(res.keys()) == {"ok", "name", "blocks", "warnings"}
        and res.get("name") == "" and isinstance(res.get("warnings"), list),
        "keys=%s" % sorted(res.keys()))
    chk("返回内容能无 NaN 序列化成 JSON", bool(json.dumps(res, allow_nan=False)))

    blocks = res.get("blocks") or []
    chk("合成表解析出 2 块", len(blocks) == 2, "块数=%d" % len(blocks))
    if len(blocks) == 2:
        b0, b1 = blocks
        chk("第一块标题/尺寸",
            b0["label"] == "标靶尺寸5*5 5mm" and b0["cols"] == 4 and b0["rows"] == 4
            and b0["square_mm"] == 5.0,
            "%s cols=%s rows=%s square_mm=%r" % (b0["label"], b0["cols"], b0["rows"], b0["square_mm"]))
        chk("第一块会话名列表（按列序）", list(b0["sessions"].keys()) == [S1, S2, S3],
            str(list(b0["sessions"].keys())))
        for sid, want in ((S1, V1), (S2, V2), (S3, [float(x) for x in V3])):
            s = b0["sessions"].get(sid) or {}
            chk("第一块会话 %s 的 values 顺序与数值" % sid,
                s.get("values") == [float(x) for x in want], str(s.get("values")))
            chk("第一块会话 %s 的 phases/seq/types" % sid,
                s.get("phases") == PHASES9 and s.get("seq") == SEQ9 and s.get("types") == TYPES9,
                "phases=%s seq=%s" % (s.get("phases"), s.get("seq")))

        chk("第二块标题/尺寸",
            b1["label"] == "标靶尺寸12*9 3mm" and b1["cols"] == 11 and b1["rows"] == 8
            and b1["square_mm"] == 3.0,
            "%s cols=%s rows=%s square_mm=%r" % (b1["label"], b1["cols"], b1["rows"], b1["square_mm"]))
        chk("第二块会话名列表（空单元格不算会话）", list(b1["sessions"].keys()) == [T1, T2],
            str(list(b1["sessions"].keys())))
        for sid, want in ((T1, W1), (T2, W2)):
            s = b1["sessions"].get(sid) or {}
            chk("第二块会话 %s 的 values 顺序与数值（坏读数整行已跳过）" % sid,
                s.get("values") == want, str(s.get("values")))
            chk("第二块会话 %s 的 phases/seq/types" % sid,
                s.get("phases") == PHASES9 and s.get("seq") == SEQ9 and s.get("types") == TYPES9,
                "条数=%d" % len(s.get("values") or []))

        w = res.get("warnings") or []
        chk("坏读数行在 warnings 里留了一句（点名会话 T2）",
            len(w) == 1 and T2 in w[0] and "坏读数" in w[0] and "第 25 行" in w[0], str(w))

    # 错误输入要抛中文 ValueError
    for label, bad in (("空字节", b""), ("不是 zip 的垃圾", b"not a zip"),
                       ("没有标靶标题的 xlsx", xlsx_min.build_xlsx([{"name": "x", "rows": [["a", "b"]]}]))):
        try:
            parse_truth_xlsx(bad)
            chk("%s 会抛 ValueError" % label, False, "居然没抛")
        except ValueError as exc:
            chk("%s 会抛中文 ValueError" % label, any("\u4e00" <= c <= "\u9fff" for c in str(exc)), str(exc)[:50])

    # ---------------- 二、真实真值表 ----------------
    real_path = os.path.join(ROOT, ".scratch", "deflection", "input.xlsx")
    if os.path.exists(real_path):
        with open(real_path, "rb") as f:
            real = parse_truth_xlsx(f.read())
        rb = real.get("blocks") or []
        chk("真实表 input.xlsx 解析出 2 块", len(rb) == 2, "块数=%d" % len(rb))
        if len(rb) == 2:
            chk("真实表第一块 5*5 5mm → cols=4 rows=4 square=5.0，7 个会话",
                rb[0]["label"] == "标靶尺寸5*5 5mm" and rb[0]["cols"] == 4 and rb[0]["rows"] == 4
                and rb[0]["square_mm"] == 5.0 and len(rb[0]["sessions"]) == 7,
                "%s 会话=%d" % (rb[0]["label"], len(rb[0]["sessions"])))
            chk("真实表第二块 12*9 3mm → cols=11 rows=8 square=3.0，6 个会话",
                rb[1]["label"] == "标靶尺寸12*9 3mm" and rb[1]["cols"] == 11 and rb[1]["rows"] == 8
                and rb[1]["square_mm"] == 3.0 and len(rb[1]["sessions"]) == 6,
                "%s 会话=%d" % (rb[1]["label"], len(rb[1]["sessions"])))
            chk("真实表 13 个会话每个都是 9 条读数",
                all(len(s["values"]) == 9 for blk in rb for s in blk["sessions"].values()),
                ", ".join("%s=%d" % (sid, len(s["values"])) for blk in rb for sid, s in blk["sessions"].items()))
            chk("真实表 phases/seq 正确且无警告",
                not real.get("warnings") and all(
                    s["phases"] == PHASES9 and s["seq"] == SEQ9 and s["types"] == TYPES9
                    for blk in rb for s in blk["sessions"].values()), str(real.get("warnings")))
            first_sid = next(iter(rb[0]["sessions"]))
            first_s = rb[0]["sessions"][first_sid]
            chk("真实表首会话首尾读数对得上原表（6.99 → 6.99）",
                first_s["values"][0] == 6.99 and first_s["values"][-1] == 6.99,
                "%s 首=%s 尾=%s" % (first_sid, first_s["values"][0], first_s["values"][-1]))
            for bi, blk in enumerate(rb, 1):
                print("  真实表第 %d 块 %s（cols=%d rows=%d square_mm=%s）："
                      % (bi, blk["label"], blk["cols"], blk["rows"], blk["square_mm"]))
                for sid, s in blk["sessions"].items():
                    print("    %s  values=%d  首=%s  尾=%s"
                          % (sid, len(s["values"]), s["values"][0], s["values"][-1]))
    else:
        print("[跳过] 没找到 %s，真实真值表这一段不解析" % real_path)

    # ---------------- 三、/api/bridge/truth 的 async 入口 ----------------
    b64 = base64.b64encode(data).decode("ascii")
    prefix = "data:application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;base64,"
    try:
        api_res = asyncio.run(api_bridge.api_bridge_truth({"name": "合成真值表.xlsx", "data_base64": prefix + b64}))
        chk("api_bridge_truth 带 data: 前缀能解出 2 块并写入 name",
            api_res.get("ok") is True and api_res.get("name") == "合成真值表.xlsx"
            and len(api_res.get("blocks") or []) == 2 and bool(json.dumps(api_res, allow_nan=False)),
            "name=%r 块数=%d" % (api_res.get("name"), len(api_res.get("blocks") or [])))
        api_res2 = asyncio.run(api_bridge.api_bridge_truth({"name": "纯base64", "data_base64": b64}))
        chk("api_bridge_truth 不带前缀的纯 base64 也能解析",
            api_res2.get("ok") is True and api_res2.get("name") == "纯base64"
            and api_res2["blocks"][0]["cols"] == 4, str(api_res2.get("name")))
    except Exception as exc:
        chk("api_bridge_truth 正常请求不该报错", False, "%s: %s" % (type(exc).__name__, exc))

    from fastapi import HTTPException
    big = base64.b64encode(b"0" * (api_bridge.TRUTH_MAX_BYTES + 1)).decode("ascii")
    try:
        asyncio.run(api_bridge.api_bridge_truth({"name": "太大", "data_base64": big}))
        chk("超过 5 MB 的真值表被挡回 400", False, "居然放行了")
    except HTTPException as exc:
        chk("超过 5 MB 的真值表被挡回 400", exc.status_code == 400 and "5 MB" in str(exc.detail),
            "%s %s" % (exc.status_code, str(exc.detail)[:48]))
    try:
        asyncio.run(api_bridge.api_bridge_truth({"name": "坏的", "data_base64": "@@@"}))
        chk("乱填的 base64 被挡回 400", False, "居然放行了")
    except HTTPException as exc:
        chk("乱填的 base64 被挡回 400", exc.status_code == 400, "%s %s" % (exc.status_code, str(exc.detail)[:48]))

    print("")
    if fails:
        print("[结果] %d 项没通过：%s" % (len(fails), "；".join(fails)))
        return 1
    print("[结果] 实验五真值表解析自检全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
