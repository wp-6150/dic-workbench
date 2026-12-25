# -*- coding: utf-8 -*-
"""实验五 · 真值与照片「固定配对」的自检（不起服务、不碰真数据）：
造一个临时照片库（有一次会话删过重复照片：P0001~P0004、P0006~P0010，缺 P0005），
验 build_binding 把 Excel 列读数按现存照片先后顺序钉到具体 pair 名上（第 5 级 → P0006），
缺号被记下来、张数/条数对不上时 count_ok=False；save_binding / load_binding 往返一致、没有文件时返回空表。
用法：  .venv/Scripts/python.exe scripts/test_bridge_binding.py"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
import bridge_binding  # noqa: E402
import paths  # noqa: E402


def main():
    fails = []

    def chk(name, cond, detail=""):
        print(("[通过] " if cond else "[失败] ") + name + ("  " + detail if detail else ""))
        if not cond:
            fails.append(name)

    tmp = tempfile.mkdtemp(prefix="bridge_bind_")
    old_runs = os.environ.get("DIC_RUNS_ROOT")
    old_data = paths.DATA
    try:
        runs = os.path.join(tmp, "runs")
        sid = "20261224T160107_R0L2"
        nums = [1, 2, 3, 4, 6, 7, 8, 9, 10]          # 删过第 5 张（P0005），编号没改
        for side in ("left", "right"):
            d = os.path.join(runs, sid, "raw", side)
            os.makedirs(d)
            for k in nums:
                open(os.path.join(d, "P%04d_%s.png" % (k, "L" if side == "left" else "R")), "wb").close()
        os.environ["DIC_RUNS_ROOT"] = runs
        vals = [6.99, 7.23, 7.47, 7.72, 7.96, 7.72, 7.47, 7.23, 6.99]
        phases = ["load"] * 5 + ["unload"] * 4
        blocks = [{"label": "标靶尺寸5*5 5mm", "cols": 4, "rows": 4, "square_mm": 5.0,
                   "sessions": {sid: {"values": vals, "phases": phases, "seq": [0, 1, 2, 3, 4, 3, 2, 1, 0],
                                      "types": ["加"] * 5 + ["卸"] * 4}}}]
        b = bridge_binding.build_binding(blocks, "图片数据整理.xlsx")
        e = b["blocks"][0]["sessions"][sid]
        chk("配对成功且 9 张照片 ↔ 9 条读数", e["count_ok"] is True and len(e["bindings"]) == 9, str(len(e["bindings"])))
        chk("照片编号跳号不影响：第 5 级钉到 P0006、第 9 级钉到 P0010，缺号记成 [5]",
            e["bindings"][4]["pair"] == "P0006" and e["bindings"][8]["pair"] == "P0010"
            and e["missing_numbers"] == [5] and e["pairs"] == ["P0001", "P0002", "P0003", "P0004", "P0006", "P0007", "P0008", "P0009", "P0010"],
            str(e["missing_numbers"]))
        chk("每级读数、阶段、类型按 Excel 行序钉在对应照片上",
            [x["dial"] for x in e["bindings"]] == vals and e["bindings"][4]["dial"] == 7.96
            and e["bindings"][4]["phase"] == "load" and e["bindings"][5]["phase"] == "unload"
            and e["bindings"][0]["type"] == "加" and e["bindings"][8]["type"] == "卸")
        chk("标靶规格一起带上（4×4 内角点、5 mm）",
            b["blocks"][0]["cols"] == 4 and b["blocks"][0]["rows"] == 4 and b["blocks"][0]["square_mm"] == 5.0)
        blocks_bad = json.loads(json.dumps(blocks))
        blocks_bad[0]["sessions"][sid]["values"] = vals + [6.5]
        bb = bridge_binding.build_binding(blocks_bad, "x.xlsx")
        eb = bb["blocks"][0]["sessions"][sid]
        chk("真值条数比照片多：count_ok=False，仍只绑前 9 条",
            eb["count_ok"] is False and eb["n_values"] == 10 and eb["n_pairs"] == 9 and len(eb["bindings"]) == 9)
        blocks_miss = json.loads(json.dumps(blocks))
        blocks_miss[0]["sessions"]["20991231T000000_none"] = {"values": vals, "phases": phases, "seq": [0] * 9, "types": ["加"] * 9}
        bm = bridge_binding.build_binding(blocks_miss, "x.xlsx")
        em = bm["blocks"][0]["sessions"]["20991231T000000_none"]
        chk("照片库里没有这次会话：n_pairs=0、count_ok=False、不硬绑",
            em["n_pairs"] == 0 and em["count_ok"] is False and em["bindings"] == [])

        paths.DATA = os.path.join(tmp, "data")
        chk("还没有存盘文件时 load_binding 返回空表（不报错）", bridge_binding.load_binding()["blocks"] == [])
        bridge_binding.save_binding(b)
        j = bridge_binding.load_binding()
        chk("save_binding / load_binding 往返一致，文件在数据目录的 data/bridge_truth_binding.json",
            j.get("ok") is True and os.path.isfile(bridge_binding.binding_path())
            and j["blocks"][0]["sessions"][sid]["bindings"][4]["pair"] == "P0006"
            and j.get("source") == "图片数据整理.xlsx", str(bridge_binding.binding_path()))
        hit = bridge_binding.find_binding(j, sid)
        chk("find_binding 按会话名找到块与固定绑定", hit is not None and hit["block"]["label"] == "标靶尺寸5*5 5mm"
            and hit["entry"]["bindings"][0]["dial"] == 6.99)
        try:
            bridge_binding.save_binding({"blocks": "oops"})
            chk("save_binding 收到格式不对的内容会报中文错", False)
        except ValueError as exc:
            chk("save_binding 收到格式不对的内容会报中文错", "blocks" in str(exc), str(exc))
        # 真实工作区里的固定配对（data/bridge_truth_binding.json）若存在，核一遍：13 场、都 count_ok
        paths.DATA = old_data
        real = bridge_binding.load_binding()
        sess = [(blk.get("label"), s, e) for blk in real.get("blocks") or [] for s, e in (blk.get("sessions") or {}).items()]
        if sess:
            chk("工作区固定配对覆盖 13 次会话、每场 9 级且张数条数一致",
                len(sess) == 13 and all(e.get("count_ok") and len(e.get("bindings") or []) == 9 for _l, _s, e in sess),
                "%d 场" % len(sess))
            print("  工作区固定配对：%d 场；缺号场次：%s" % (len(sess), [s for _l, s, e in sess if e.get("missing_numbers")] or "无"))
    finally:
        if old_runs is None:
            os.environ.pop("DIC_RUNS_ROOT", None)
        else:
            os.environ["DIC_RUNS_ROOT"] = old_runs
        paths.DATA = old_data
        shutil.rmtree(tmp, ignore_errors=True)
    print("")
    if fails:
        print("[结果] %d 项没通过：%s" % (len(fails), "、".join(fails)))
        return 1
    print("[结果] 实验五固定配对自检全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())