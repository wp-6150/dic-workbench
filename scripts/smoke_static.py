#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""端到端自检 · 静态断言（离线红线 / 接口账目 / 记录层表数 / 失败口径）。

三本账（接口 48、表 14、schema 6）是**人工维护的账**，不是从源码数出来的期望值：
从源码数出期望值只会算出「现状 == 现状」。加接口 / 加表 / 升 schema 就改这里，
断言里的合计与构成串都是从账目算出来的。
"""
from __future__ import annotations

import os
import re

from smoke_common import APP, ROOT, check, read
from smoke_src_scan import _learn_element_pools_from_src

# 路由在 app/ 里有两种登记写法（拆 server.py 之后出现的）：
#   装饰器 @app.get("/api/x") 与函数式 app.get("/api/x")(handler)。
# 只认其中一种就会漏数，所以两条都算。
_ROUTE_RE = re.compile(r'''\s*@?app\.(get|post|put|delete|patch)\(\s*["']/api/''')


# ============================ 验收16 的三本账（人工维护，不是从源码数出来的） ============================
# 为什么是「人工账 + 硬计数断言」而不是「从源码派生出期望值」：
#   从源码数出期望值只会算出「现状 == 现状」—— 账目漏一笔、接口被删一条，它照样绿，
#   等于把这道理财闸拆了。所以期望值只认**人工写下的数**，源码是**被数的对象**，
#   两者不一致就是红（这也正是本脚本存在的意义）。
#   为了不再出现「陈年旧账混在当轮改动里一起报红」（有一轮修的就是这个：三笔旧账
#   冒充成当轮的错，下一轮的实现者会以为是自己弄坏的），每本账都按
#   「基线 + 每轮增量」记，每一笔旁注明**出自哪一轮、加了什么**；红行会把整本账打出来，
#   于是看见红的人一眼分得清「哪笔旧账该认」和「我这轮加了一笔没记账」。
# 加接口 / 加表 / 升 schema 时的动作：在**那一本账**里追加一行（就在对应断言上面），
#   断言里的合计与构成串都是从账目算出来的，不用手改 —— 但账目与源码对不上时它一定红。
def _ledger_text(ledger) -> str:
    """账目 → 构成串（进断言名用）：`40 基线 + 2 learn + 1 docx …`。"""
    return " + ".join(f"{n} {label}" for label, n, _ in ledger)


def _ledger_detail(ledger) -> str:
    """账目 → 失败详情里那份完整清单：每一笔多少、是什么、出自哪一轮。"""
    return "；".join(f"+{n} {label}：{what}" for label, n, what in ledger)


def static_checks() -> None:
    print("\n[静态] 验收 12 离线红线 · 验收 16 接口账目 · 验收 13 交接载体")

    # ---- 验收 12：评分引擎没有任何出网通道
    # 只看**真正的 import 语句**（行首 import / from）。不能用 `b in src`：
    # learn.py 的模块 docstring 第 7 行就写着「不 import httpx/requests」，
    # 子串匹配会把这句自述判成违规 —— 第一次真跑就踩到了（见 verify.md §0.2）。
    learn_src = read(os.path.join(APP, "learn.py"))
    banned = ["requests", "urllib", "socket", "http", "httpx",
              "aiohttp", "openai", "anthropic", "dashscope", "zhipu"]
    imported = {m.split(".")[0] for m in
                re.findall(r"^\s*(?:import|from)\s+([A-Za-z_][\w.]*)", learn_src, re.M)}
    hits = sorted(imported & set(banned))
    check("验收12 · app/learn.py 无任何出网 import", not hits,
          f"命中 {hits}（实际 import：{sorted(imported)}）")
    check("验收12 · app/learn.py 源码里没有 http://", "http://" not in learn_src)

    # ---- 验收 16：接口总数 = 41。**加接口必须同步改这本账**，否则下面几条会红。
    # 这本账（33 基线 + 各轮增量）= 40 条，2026-12-02 实测核对过：FastAPI 真实路由表 41 条 =
    # 这 40 条 + `/`。原来那本账写的 48 是虚的：设计描述 §7 当年列了 40 条，其中 7 条只有处理
    # 函数、从来没有登记路由（见下面 KNOWN_UNWIRED），所以基线其实是 33 而不是 40。
    #   +2 = 迭代07 教学闭环：POST /api/learn/recite、GET /api/learn/records
    #   +3 = 迭代15 反馈闭环：POST /api/feedback、GET /api/feedback、POST /api/feedback/{fid}/status
    #   +2 = 毕业设计指导页（commit 8afddee，2026-10-12）：GET /api/guide（读目录）、
    #        POST /api/guide/read（记阅读进度）
    API_LEDGER: list[tuple[str, int, str]] = [
        # 2026-12-03：共享方式改成「发 exe + 发 zip」，/api/lan（校园网分享地址）随 net_lan.py 一起删除，
        # 基线从 33 变 32；同一轮新增 2 条照片导出接口（见最后一行），总数 40 → 41。
        ("基线", 32, "迭代10 初版（Git 起点）时真正挂上路由的那些；2026-12-03 删掉 /api/lan 后为 32 条"),
        ("learn", 2, "迭代07 教学闭环：POST /api/learn/recite、GET /api/learn/records"),
        ("反馈", 3, "迭代15 反馈闭环：POST /api/feedback、GET /api/feedback、POST /api/feedback/{fid}/status"),
        ("指导页", 2, "毕业设计指导页（commit 8afddee，2026-10-12）：GET /api/guide、POST /api/guide/read"),
        ("照片导出", 2, "2026-12-03 共享方式改为发 zip：GET /api/labs/captures/{cid}/export（一组）、"
                     "GET /api/labs/{lid}/captures/export（整条实验）"),
    ]
    # 已知欠账：前端一直在调、后端从来没登记路由的那几族。
    # 2026-12-02 用 /openapi.json 与 app/static/js/** 里的调用点逐条比对得出，原 13 族。
    # 2026-12-03 删掉其中 5 族（conflicts / sync / uploads ×3）——共享方式只剩「发 exe + 发 zip」，
    # 前端调用点与后端处理函数一并删了，欠账变成 8 族（全是讲课台 teacher/*）。
    # 它不红（事实如此），但也不会自己好：谁把其中一条接上线，下面的断言就要你把这行挪进 API_LEDGER。
    KNOWN_UNWIRED = (
        "/api/teacher/analyze", "/api/teacher/audit",
        "/api/teacher/drafts", "/api/teacher/drafts/publish-batch",
        "/api/teacher/handouts", "/api/teacher/handouts/docx",
        "/api/teacher/handouts/file", "/api/teacher/tasks",
    )
    api_total = sum(n for _, n, _ in API_LEDGER)      # 40+2+1+3+2 = 48
    # server.py 已拆成 app/ 下多个模块（api_*.py / lab_extra.py / net_lan.py / server.py），
    # 只读 server.py 会数出 0 条 —— 所以扫整个 app/ 目录，两种登记写法都算（见 _ROUTE_RE）。
    api_lines = []
    for _name in sorted(os.listdir(APP)):
        if not _name.endswith(".py"):
            continue
        api_lines += [l for l in read(os.path.join(APP, _name)).splitlines()
                      if _ROUTE_RE.match(l)]
    check(f"验收16 · 接口总数 = {api_total}（{_ledger_text(API_LEDGER)}）",
          len(api_lines) == api_total,
          f"实测 {len(api_lines)}；账目：{_ledger_detail(API_LEDGER)}")
    check("验收16 · 三组新增接口都在（账目里那 7 条一条不少）",
          any("/api/learn/recite" in l for l in api_lines)
          and any("/api/learn/records" in l for l in api_lines)
          and any('"/api/feedback"' in l for l in api_lines)
          and any("/api/feedback/{fid}/status" in l for l in api_lines)
          and any('"/api/guide"' in l for l in api_lines)
          and any('"/api/guide/read"' in l for l in api_lines))
    newly = [p for p in KNOWN_UNWIRED if any(('"' + p + '"') in l for l in api_lines)]
    check("验收16 · 未接线清单仍然没接线（前端仍在调这 8 族；接上了就把它挪进 API_LEDGER）",
          not newly, f"这几条已经接线了，请挪账：{newly}")
    learn_api = [l for l in api_lines if "/api/learn/" in l]
    check("验收16 · /api/learn/* 恰好 2 条（不许顺手多开）", len(learn_api) == 2,
          f"实测 {len(learn_api)}：{learn_api}")

    # ---- 验收 16：卡墙数据只用既有表 —— 记录层表数 = 14。**加表必须同步改这本账**。
    # 这本账（12 基线 + 各轮增量）就是「这 14 由什么构成」的答案：
    #   12 = 迭代10 初版（commit 8622030）时既有：lab / sample_log / upload_log / sync_log /
    #        conflict / step_progress / app_meta / handout / term_draft / task / content_audit /
    #        learn_recite（迭代07 教学闭环那张）
    #   +1 = 迭代15 反馈闭环（commit 98cd346）：feedback（真人意见输入口，schema 4 → 5）
    #   +1 = 名词卡模型换代（commit bce05b1，2026-10-12）：section_read（讲义小节阅读进度，
    #        schema 5 → 6）
    #   +3 = 迭代27 相机标定页重构（2026-12-02）：lab_capture（照片分组 + 棋盘格规格）、
    #        lab_file（每组上传的方案文件）、calib_stage（三步标定状态与失效判定），schema 6 → 7。
    TABLE_LEDGER: list[tuple[str, int, str]] = [
        ("基线", 12, "迭代10 初版（commit 8622030）时既有：lab / sample_log / upload_log / sync_log / "
                    "conflict / step_progress / app_meta / handout / term_draft / task / content_audit / "
                    "learn_recite（迭代07 教学闭环那张）"),
        ("反馈", 1, "迭代15 反馈闭环（commit 98cd346）：feedback（真人意见输入口，schema 4 → 5）"),
        ("名词卡模型换代", 1, "名词卡模型换代（commit bce05b1，2026-10-12）：section_read（讲义小节阅读进度，"
                            "schema 5 → 6）"),
        ("相机标定页重构", 3, "迭代27（2026-12-02）：lab_capture / lab_file / calib_stage（照片分组与棋盘格规格、"
                          "方案文件、三步标定状态），schema 6 → 7"),
    ]
    table_total = sum(n for _, n, _ in TABLE_LEDGER)      # 12+1+1 = 14
    db_src = read(os.path.join(APP, "db.py"))
    tables = [l.strip() for l in db_src.splitlines()
              if l.strip().startswith("CREATE TABLE IF NOT EXISTS")]
    # 不能用 `src.count("CREATE TABLE IF NOT EXISTS")`：db.py 里另有两句注释也含这几个词，
    # 会把表数虚报成 16（第一次真跑时就因为同一类问题把 12 虚报成 13）。
    check(f"验收16 · 记录层表数 = {table_total}（{_ledger_text(TABLE_LEDGER)}）",
          len(tables) == table_total,
          f"实测 {len(tables)} 张：{[t.split()[5] for t in tables]}；账目：{_ledger_detail(TABLE_LEDGER)}")
    check("验收16 · 迭代07 的 learn_recite / 迭代15 的 feedback / 指导页的 section_read 三张表都在",
          all(any(name in l for l in tables) for name in ("learn_recite", "feedback", "section_read")))

    # ---- 验收 16：schema_version = '7'。**升 schema 必须同步改这本账**（两处一起改）。
    # 这本账就是「为什么是 7」：4（初版）→ 5（加 feedback）→ 6（加 section_read）→ 7（加三张标定表）。
    SCHEMA_LEDGER: list[tuple[str, str]] = [
        ("4", "迭代10 初版（Git 起点）时既有的；learn_recite 之后、feedback 之前"),
        ("5", "迭代15 反馈闭环（commit 98cd346）：加 feedback 表"),
        ("6", "名词卡模型换代（commit bce05b1，2026-10-12）：加 section_read 表"),
        ("7", "迭代27 相机标定页重构（2026-12-02）：加 lab_capture / lab_file / calib_stage 三张表"),
    ]
    schema_want = SCHEMA_LEDGER[-1][0]                    # '6'
    schema_path = " → ".join(v for v, _ in SCHEMA_LEDGER)  # '4 → 5 → 6'
    schema_why = "；".join(f"{v}：{why}" for v, why in SCHEMA_LEDGER)
    # db.py 的 init_db 里**两处**都写同一个数：新建库走 INSERT，老库走 ON CONFLICT DO UPDATE。
    # 只改一处会让老库停在旧版本 —— 所以两条都要查（这也是「两处都写 '6'」的机器版）。
    ins = re.search(r"VALUES\(\s*'schema_version'\s*,\s*'(\w+)'\s*\)", db_src)
    upd = re.search(r"ON CONFLICT\(key\)\s*DO UPDATE SET value\s*=\s*'(\w+)'", db_src)
    check(f"验收16 · schema_version 已升到 {schema_want}（一路是 {schema_path}）",
          bool(ins) and bool(upd) and ins.group(1) == schema_want and upd.group(1) == schema_want,
          f"INSERT 写的是 {ins.group(1) if ins else '没找到'}、ON CONFLICT 写的是 "
          f"{upd.group(1) if upd else '没找到'}（两处都应为 '{schema_want}'）；账目：{schema_why}")

    # ---- 验收 13：每轮都要留下交接物（不限定文件名）
    # 早几轮写的是 PROJECT_STATE.md（六小节）；迭代21 起改成把证据铺在 evidence/ 下，
    # 迭代22 写的是「删除台账-20261128.md」。要求统一文件名会逼人补一堆回忆录，
    # 所以这里只验「这一轮留了可回溯的东西」：PROJECT_STATE.md / 顶层 md / evidence 里至少一份。
    out = os.path.join(ROOT, "out")
    dirs = sorted(d for d in os.listdir(out)
                  if d.startswith("迭代") and os.path.isdir(os.path.join(out, d)))
    missing = []
    wrong = []
    for d in dirs:
        base = os.path.join(out, d)
        p = os.path.join(base, "PROJECT_STATE.md")
        if os.path.exists(p):
            n = sum(1 for l in read(p).splitlines() if l.startswith("## "))
            if n != 6:
                wrong.append(f"{d}={n}")
            continue
        top_md = [n for n in os.listdir(base) if n.endswith(".md") and os.path.isfile(os.path.join(base, n))]
        ev = os.path.join(base, "evidence")
        ev_n = 0
        if os.path.isdir(ev):
            for _r, _ds, _fs in os.walk(ev):
                ev_n += len(_fs)
        if not top_md and ev_n == 0:
            missing.append(d)
    check("验收13 · 每个迭代目录都留了交接物（PROJECT_STATE.md / 顶层 md / evidence 下至少一份）",
          not missing, f"空手而回的轮次：{missing}")
    check("验收13 · 每份都是 6 个小节（五件事 + 已否决）", not wrong, f"异常 {wrong}")

    # ---- 验收 14：数值只在一处
    css = os.path.join(ROOT, "app", "static", "css")
    theme = read(os.path.join(css, "theme.css"))
    defs = [l for l in theme.splitlines() if l.startswith("  --") and l.rstrip().endswith((";",))]
    check("验收14 · theme.css 里没有令牌定义（都搬进 tokens.css）", not defs,
          f"仍定义 {len(defs)} 条")
    # components.css 已按 20 KB 上限拆成多片（2026-12-02）：规则必须扫全族，
    # 否则新片里的裸色值不会被发现。断言文案保持不变。
    shards = sorted(n for n in os.listdir(css)
                    if n.startswith("components") and n.endswith(".css"))
    comp = "".join(read(os.path.join(css, n)) for n in shards)
    naked = re.findall(r"(#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\()", comp)
    check("验收14 · components.css 无裸色值", not naked, f"命中 {naked[:5]}")
    check("验收14 · 无外部字体 / CDN",
          not any(k in (theme + comp) for k in ["@font-face", "fonts.googleapis", "cdn.", "@import"]))

    # ---- 迭代17 · P3-3：统一失败提示口径（「出了什么事 —— 下一步怎么办」）
    # 同上：_err 与裸 raise 的口径已经分散在 app/ 各模块里，扫整个目录才数得全。
    srv = "".join(read(os.path.join(APP, n)) for n in sorted(os.listdir(APP))
                  if n.endswith(".py"))
    direct = re.findall(r"raise\s+HTTPException\(", srv)
    check("P3-3 · server.py 里没有裸 raise HTTPException（一律走 _err）", not direct,
          f"仍有 {len(direct)} 处")
    check("P3-3 · _err() 助手在（三段式：状态码 + 出了什么事 + 下一步）", "def _err(" in srv)
    n_err = len(re.findall(r"\b_err\(", srv)) - 1     # 减掉 def 那一处
    check("P3-3 · 失败路径都改用了 _err（≥30 处）", n_err >= 30, f"实测 {n_err} 处")

    # ---- 验收 11：评分规则的内部一致性（见 _learn_element_pools_from_src 的说明）
    _learn_element_pools_from_src()
