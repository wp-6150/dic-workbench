#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""端到端自检 · 运行时断言（真起服务、真打请求链，断响应形状与失败口径）。

这一段必须等「服务已经在跑」之后才调用；起服务与等健康检查在 smoke_common.py，
调度与退出码在主脚本 smoke_api.py。
"""
from __future__ import annotations

import json

from smoke_common import call, check

# ----------------------------------------------------------------- 运行时断言
def runtime_checks(port: int) -> None:
    print("\n[运行时] 真服务真请求")

    code, health = call(port, "/api/health")
    check("服务起来了（/api/health 200）", code == 200 and isinstance(health, dict), f"code={code}")
    if isinstance(health, dict):
        check("health 报出新表计数（recite / recite_mastered）",
              "recite" in health and "recite_mastered" in health,
              json.dumps(health, ensure_ascii=False)[:200])
        check("health 指向的是临时库（没污染真 dic.db）",
              "_smoke_tmp" in str(health.get("path") or ""), str(health.get("path")))
        lat = health.get("latency_ms")
        check("P3-2 · health 报出体检耗时 latency_ms 且 < 500ms",
              isinstance(lat, (int, float)) and 0 <= lat < 500, f"latency_ms={lat}")

    code, boot = call(port, "/api/bootstrap")
    ok = code == 200 and isinstance(boot, dict)
    check("验收11/16 · /api/bootstrap 200 且是对象", ok, f"code={code}")
    terms = (boot or {}).get("terms") or []
    check("bootstrap 带 23+ 张名词卡", len(terms) >= 23, f"实测 {len(terms)}")
    lab_hosts = [t.get("id") for t in terms if t.get("id") in ("t15", "t16", "t17", "t18")]
    check("四张核心卡都在（t15/t16/t17/t18）", len(lab_hosts) == 4, f"{lab_hosts}")

    code, ov = call(port, "/api/overview")
    check("验收16 · /api/overview 200（卡墙唯一数据源）", code == 200, f"code={code}")
    check("验收16 · overview 是只读聚合（返回对象）", isinstance(ov, dict), str(ov)[:200])
    if isinstance(ov, dict):
        parts = ov.get("parts") or {}
        caps = ov.get("capabilities") or {}
        check("验收16 · overview 带 parts A/B/C", set(parts) == {"A", "B", "C"}, f"{sorted(parts)}")
        bad_keys = [p for p, d in parts.items() if not {
            "steps_total", "steps_done", "steps_doing", "steps_blocked",
            "labs", "labs_done"}.issubset(d)]
        check("验收16 · overview 每部分都带总/已完成/进行中/受阻/实验数", not bad_keys, f"{bad_keys}")
        bad_sum = [p for p, d in parts.items()
                   if (d.get("steps_done", 0) + d.get("steps_doing", 0)
                       + d.get("steps_blocked", 0)) > d.get("steps_total", 0)]
        # steps_done 曾写成「资料里 done 的 + 库里 done 的」＝同一个步骤数两次，
        # 与 /api/bootstrap 的「库覆盖资料」口径不一致（记分卡和明细会互相打脸）。
        check("验收16 · 每部分三个计数之和不大于总步数（没有把 done 数两遍）",
              not bad_sum, f"{[(p, parts[p]) for p in bad_sum]}")
        check("验收16 · overview 的 capabilities 是 9 项计数",
              isinstance(caps, dict) and len(caps) == 9, f"{sorted(caps)}")
        check("验收16 · overview 带 next_step / reviews / activity / owners",
              all(k in ov for k in ("next_step", "reviews", "activity", "owners")),
              f"{sorted(ov)}")

    # ---- 验收 11/16：改了步骤状态之后，卡墙必须跟着变（证明它读的是库里那张表）
    code, before = call(port, "/api/overview")
    base_a = ((before or {}).get("parts") or {}).get("A") or {}
    code, _ = call(port, "/api/steps/a1", "POST", {"status": "done", "note": "smoke"})
    check("验收16 · POST /api/steps/a1 200", code == 200, f"code={code}")
    code, after = call(port, "/api/overview")
    now_a = ((after or {}).get("parts") or {}).get("A") or {}
    # a1 在 data/pipeline-a.json 里本来写的是 doing，改成 done 之后：
    # done 应当 +1、doing 应当 −1。旧写法只让 done 变多、doing 不动 —— 这条会把它抓住。
    check("验收16 · 步骤改为 done 后，卡墙的 done +1 且 doing −1（覆盖而非相加）",
          now_a.get("steps_done") == (base_a.get("steps_done") or 0) + 1
          and now_a.get("steps_doing") == (base_a.get("steps_doing") or 0) - 1,
          f"before={base_a} after={now_a}")
    check("验收16 · 改完仍然不超过总步数",
          (now_a.get("steps_done", 0) + now_a.get("steps_doing", 0)
           + now_a.get("steps_blocked", 0)) <= now_a.get("steps_total", 0),
          f"{now_a}")

    # ---- 验收 11：好答案 → 已掌握；但**绝不允许**靠堆术语通过
    # 与 scripts/test_learn.py 的 CASE_GOOD_T18 是同一份答案（**必须保持逐字一致**）：
    # 四问都要分点，否则结构门（每问 ≥2 个点）会把它拦下来 —— 这个坑踩过一次。
    good = {
        "q1": "1. 直接拿像素去算畸变不行，因为像素的疏密会跟着分辨率变。\n"
              "2. 先把尺度统一掉，畸变才有稳定的参照，这是归一化的意义。",
        "q2": "1. 把坐标的每个分量都除掉它的 z 值，尺度就落到了同一档。\n"
              "2. 结果是一组比例坐标 z=1；畸变系数 k1、k2 作用在这组坐标上，不是像素上。",
        "q3": "1. 它只跟点偏出光轴多少有关，跟物体放多远没关系。\n"
              "2. 换个镜头焦距就得把畸变系数重标一遍，否则边缘对不上。",
        "q4": "1. 我的实验里标定板只铺满画面中间，角落那点畸变根本没人管。\n"
              "2. 所以我专门补拍了几帧边角，把这些图像一起写进我的实验记录。",
    }
    code, r1 = call(port, "/api/learn/recite", "POST", {"term_id": "t18", "answers": good})
    check("验收11 · 好答案提交 200", code == 200, f"code={code} {str(r1)[:200]}")
    if code == 200 and isinstance(r1, dict):
        check("验收11 · 好答案判「已掌握」", r1.get("mastered") is True,
              json.dumps(r1, ensure_ascii=False)[:400])
        check("验收11 · 写了库（saved/attempt 有值）",
              r1.get("saved") is True and isinstance(r1.get("attempt"), int),
              str(r1.get("saved")) + "/" + str(r1.get("attempt")))
        check("验收11 · 反馈里没有空泛夸奖",
              not any(w in (r1.get("feedback") or "")
                      for w in ["很棒", "真棒", "非常好", "太厉害了", "答得真好", "完全正确", "优秀"]),
              r1.get("feedback") or "")

    # ---- 验收 11：作弊答案 → 不写已掌握
    cheat = {"q1": "归一化把点投到比例平面上。", "q2": "归一化把点投到比例平面上。",
             "q3": "归一化把点投到比例平面上。", "q4": "归一化把点投到比例平面上。"}
    code, r2 = call(port, "/api/learn/recite", "POST", {"term_id": "t18", "answers": cheat})
    check("验收11 · 作弊答案提交 200", code == 200, f"code={code} {str(r2)[:200]}")
    if code == 200 and isinstance(r2, dict):
        kinds = [s.get("kind") for s in (r2.get("shortcuts") or [])]
        check("验收11 · 四问复制同一段被闸（all_same）", "all_same" in kinds, f"{kinds}")
        check("验收11 · 作弊答案不许写「已掌握」", r2.get("mastered") is False,
              json.dumps(r2, ensure_ascii=False)[:300])

    # ---- 验收 11：老师侧看得到
    code, rec = call(port, "/api/learn/records")
    check("验收11 · /api/learn/records 200", code == 200, f"code={code}")
    if code == 200 and isinstance(rec, dict):
        check("验收11 · records 带 rows 与 mastery",
              isinstance(rec.get("rows"), list) and isinstance(rec.get("mastery"), list))
        check("验收11 · records 里能看到刚才那条 t18（有证据才可追溯）",
              any(r.get("term_id") == "t18" for r in rec.get("rows") or []),
              json.dumps(rec, ensure_ascii=False)[:300])
        # 同页两种样子是同一个 bug 的两副面孔：刚提交那次走 POST 的完整返回，
        # 刷新后走这里的记录行 —— 记录行的键必须和 POST 一致，否则得分格只剩空框、
        # 「最关键的一处缺口」与反馈不显示。所以两条路径的字段要一起断言。
        _row = next((r for r in rec.get("rows") or [] if r.get("term_id") == "t18"), {})
        check("验收11 · 历史记录行与 POST 返回同形（checks/shortcuts/criticalGap/feedback 都在顶层）",
              all(k in _row for k in ("checks", "shortcuts", "criticalGap", "feedback")),
              "缺：" + ",".join(k for k in ("checks", "shortcuts", "criticalGap", "feedback")
                                if k not in _row))

    # ---- 边界：错误输入要被挡住，不许 500
    code, _ = call(port, "/api/learn/recite", "POST", {"answers": good})
    check("验收11 · 缺 term_id → 400", code == 400, f"code={code}")
    code, _ = call(port, "/api/learn/recite", "POST", {"term_id": "t999", "answers": good})
    check("验收11 · 不存在的卡 → 404", code == 404, f"code={code}")
    code, _ = call(port, "/api/learn/recite", "POST", {"term_id": "t18", "answers": {}})
    check("验收11 · 四问全空 → 400", code == 400, f"code={code}")

    # ---- 迭代17 · P3-3：每条失败路径都得是「出了什么事 —— 下一步怎么办」
    #      光扫源码不够：这里**真打一遍**这些会失败的请求，看服务真的这么回。
    print("\n[运行时] P3-3 · 失败路径的提示口径")
    # 只探「后端真登记了路由」的接口。teacher/* / conflicts / sync / uploads 那几族前端一直在调，
    # 但后端从来没登记过路由（2026-12-02 比对 /openapi.json 得出），它们只会回 404 —— 让它们留在
    # 这张表里，测的就不是「失败提示口径」，而是「这个接口不存在」，红得没意义。
    probes = [
        ("POST", "/api/labs", {}, 400),
        ("POST", "/api/learn/recite", {}, 400),
        ("POST", "/api/learn/recite", {"term_id": "t999", "answers": good}, 404),
        ("POST", "/api/steps/a1", {"status": "zzz"}, 400),
        ("POST", "/api/feedback", {"observed": "短"}, 400),
        ("PUT", "/api/labs/nope", {"name": "x"}, 404),
    ]
    for method, path, body, want in probes:
        code, resp = call(port, path, method, body)
        detail = resp.get("detail") if isinstance(resp, dict) else resp
        ok = code == want and isinstance(detail, str) and " —— " in detail
        check(f"P3-3 · {method} {path} → {want} 且两段式", ok,
              f"code={code} detail={str(detail)[:80]!r}")

    # ---- 页面路由：/ 给 HTML，其余 6 条是真路由重定向到 hash（见 server.py 的 page_* 函数）
    code, body = call(port, "/")
    check("页面路由 / 200 + HTML", code == 200 and "<html" in str(body).lower(), f"code={code}")
    for path, want_hash in [("/pipeline", "#a-flow"), ("/labs", "#a-labs"),
                            ("/upload", "#upload"), ("/terms", "#a-terms")]:
        code, _ = call(port, path)
        check(f"页面路由 {path} 重定向（307 → {want_hash}）", code in (307, 308), f"code={code}")
    code, _ = call(port, "/learn")
    check("刻意不加 /learn 页面（404）", code == 404, f"code={code}")
    # 这两条页面路由与上面 13 族接口同一个来源：page_sync / page_teacher 写了函数但没登记，
    # 所以只能 404。记在这里是为了「前端还在链它」这件事不会悄悄消失。
    for path in ("/sync", "/teacher"):
        code, _ = call(port, path)
        check(f"已知欠账 {path} 仍未接线（404；接上了就补进页面路由断言）", code == 404, f"code={code}")

    # ---- 只读出口：这两个都用真跑才验证得了（favicon 曾是 204 带 body，
    #      h11 每次开页面抛一条 LocalProtocolError；dossier 曾在函数里局部 import）
    code, body = call(port, "/favicon.ico")
    check("页面路由 /favicon.ico 204 且不炸（204 不许带 body）", code == 204, f"code={code}")
    code, body = call(port, "/api/export/dossier")
    check("交付包 /api/export/dossier 200 且是真 zip（PK 开头）",
          code == 200 and str(body).startswith("PK"), f"code={code} head={str(body)[:12]!r}")
