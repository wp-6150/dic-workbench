# -*- coding: utf-8 -*-
"""标定档位判定（A / B / C / X）—— 纯函数，不读文件、不碰照片。

为什么单独一个文件：档位是**跨模块的冻结契约**（标定核心落盘、接口发卡片、页面显示都用它），
同一条规矩只许有一个出处。所以阈值只写在这里，别处一律 import，不再抄一遍。

口径（冻结契约）：
    value <= 0.10  -> A
    value <= 0.35  -> B
    value <= 0.50  -> C
    否则           -> X
其中 value 是重投影 RMS，单位 px。metric 取哪一条由会话形态决定：
    · 只有一侧的会话    -> 该侧的 mono["<side>"]["rms_px"]，metric = "mono-L" / "mono-R"
    · 双目会话（有 stereo）-> stereo["rms_px"]，metric = "stereo"

用：
    .venv/Scripts/python.exe 标定/grade.py            # 跑一遍边界自检（可复跑）
    from grade import grade_for_payload               # calib_cli 落盘时调用
"""
from __future__ import annotations

import math
import sys

#: A/B/C 三道门槛（px）。改这里等于改判档规矩——先确认下游（接口卡片、目录改名）跟着认。
THRESHOLDS = {"A": 0.10, "B": 0.35, "C": 0.50}
LEVELS = ("A", "B", "C", "X")


def level_for(value):
    """RMS（px）-> 档位字符。取不到数（None / NaN / 非数值）一律 X：不猜。"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "X"
    if math.isnan(v):
        return "X"
    for lv in ("A", "B", "C"):
        if v <= THRESHOLDS[lv]:
            return lv
    return "X"


def metric_of(payload):
    """从 calibration.json 的内容里挑出判档用的那一项。返回 (metric, value)；挑不出来返回 (None, None)。

    为什么不是"有 stereo 就一律用 stereo"：单侧会话根本没有 stereo，
    而两侧都有 mono、却没有 stereo 的中间态（外参没解出来）是没有唯一口径的——宁可返回 None 让上层写 null，
    也不要拿左目去冒充整批。
    """
    payload = payload or {}
    stereo = payload.get("stereo") or {}
    mono = payload.get("mono") or {}
    if isinstance(stereo, dict) and stereo.get("rms_px") is not None:
        return "stereo", float(stereo["rms_px"])
    if len(mono) == 1:
        side, block = next(iter(mono.items()))
        rms = (block or {}).get("rms_px")
        if rms is not None:
            return "mono-" + side, float(rms)
    return None, None


def grade_for_payload(payload):
    """calibration.json 顶层 grade 字段（契约形状）。判不出来返回 None（调用方写 null / 干脆不写）。"""
    metric, value = metric_of(payload)
    if metric is None:
        return None
    return {"level": level_for(value), "metric": metric, "value": value,
            "thresholds": dict(THRESHOLDS)}


def describe(grade):
    """一行中文说明，给命令行日志用。"""
    if not grade:
        return "档位：无（这一批没有可判的 RMS）"
    return ("档位 %s（metric=%s，value=%.4f px；阈值 A<=%.2f / B<=%.2f / C<=%.2f，超出判 X）"
            % (grade["level"], grade["metric"], grade["value"],
               THRESHOLDS["A"], THRESHOLDS["B"], THRESHOLDS["C"]))


# --------------------------------------------------------------- 自检
def _self_check():
    """边界 + 口径自检。返回 True 全过。可复跑：python 标定/grade.py"""
    bad = []
    cases = [(0.0, "A"), (0.10, "A"), (0.1001, "B"), (0.35, "B"),
             (0.3501, "C"), (0.50, "C"), (0.51, "X"), (3.2, "X"),
             (None, "X"), (float("nan"), "X"), ("0.2", "B")]
    for value, want in cases:
        got = level_for(value)
        mark = "ok  " if got == want else "FAIL"
        print("  %s level_for(%-8s) = %s（要 %s）" % (mark, repr(value), got, want))
        if got != want:
            bad.append(("level", value, want, got))

    # 口径：门限两端必须沾边（0.10 判 A、0.50 判 C），并且阈值表就是契约那张
    if THRESHOLDS != {"A": 0.10, "B": 0.35, "C": 0.50}:
        bad.append(("thresholds", THRESHOLDS, "契约表", THRESHOLDS))

    p_stereo = {"mono": {"L": {"rms_px": 0.4259}, "R": {"rms_px": 0.4717}},
                "stereo": {"rms_px": 0.6325}}
    g = grade_for_payload(p_stereo)
    print("  stereo 会话 -> %s" % describe(g))
    if not g or g["metric"] != "stereo" or g["level"] != "X" or abs(g["value"] - 0.6325) > 1e-9:
        bad.append(("stereo", g))

    p_l = {"mono": {"L": {"rms_px": 0.4259}}, "stereo": None}
    g = grade_for_payload(p_l)
    print("  单侧 L     -> %s" % describe(g))
    # 0.4259 落在 (0.35, 0.50]，是 C —— 实测这批混用批次的左目就是这个数
    if not g or g["metric"] != "mono-L" or g["level"] != "C":
        bad.append(("mono-L", g))

    p_r = {"mono": {"R": {"rms_px": 0.30}}, "stereo": None}
    g = grade_for_payload(p_r)
    print("  单侧 R     -> %s" % describe(g))
    if not g or g["metric"] != "mono-R" or g["level"] != "B":
        bad.append(("mono-R", g))

    g = grade_for_payload({"mono": {"L": {"rms_px": 0.1}, "R": {"rms_px": 0.2}}, "stereo": None})
    print("  双侧无外参 -> %s" % describe(g))
    if g is not None:
        bad.append(("no-stereo-both", g))

    if grade_for_payload({}) is not None:
        bad.append(("empty", None))
    if grade_for_payload(None) is not None:
        bad.append(("none-payload", None))

    if bad:
        print("[自检] 失败 %d 项：%s" % (len(bad), bad))
        return False
    print("[自检] 全过：0.10->A / 0.35->B / 0.50->C / 0.51->X；stereo 会话取 stereo.rms_px，"
          "单侧会话取该侧 mono.rms_px，双侧无 stereo 判不出。")
    return True


if __name__ == "__main__":
    sys.exit(0 if _self_check() else 1)
