#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""DIC 课设工作台 · 端到端自检（升级描述 §4.2 验收 11–16 里**能自动化的那一部分**）

为什么有这个脚本
----------------
`out/迭代07-…/verify.md` §0 如实写了：本轮所有断言都是**读代码推出来的**，一行没跑过。
这个脚本是那份欠账的还款工具 —— 它**只依赖标准库**，不需要 pytest、不需要浏览器，
只需要一个能盖到依赖的 Python（项目的 `.venv` 就行）。

它做四件事
----------
1. **真启动服务**（`app/server.py`，临时端口，`DIC_DB_PATH` 指向临时库 —— 不污染真 `dic.db`）。
2. 打**一次真请求链**：`/api/bootstrap`（页面必备）→ `/api/overview`（卡墙）→
   `/api/learn/recite`（复述，好答案 + 作弊答案各一次）→ `/api/learn/records`（掌握进度）。
3. 断**验收 11/12/13/16 的机器可查部分**（无证据不写已掌握 / 离线不发外部请求 /
   接口总数 48 / 记录层表数 14 / `schema_version` 6 / 交接文档 6 小节 / 卡墙只用既有表）。
   这三个数是**人工维护的账**（不是从源码数出来的期望值 —— 那只会算出「现状==现状」），
   账本的构成写在 `static_checks()` 里各自断言的上方；加接口 / 加表 / 升 schema 就改那里。
4. 顺手跑 `scripts/test_learn.py`（纯函数评分单测），把它一起纳入退出码。

用法
----
    cd DIC课设工作台
    .venv/Scripts/python.exe scripts/smoke_api.py        （Windows）
    ./.venv/bin/python scripts/smoke_api.py              （macOS / Linux）
    python scripts/smoke_api.py                           （依赖已装在系统 Python 里时）

退出码：0 全过；1 有失败；2 环境不满足（依赖缺失 / 没找到解释器）。
它**不会**截图、不会开浏览器 —— 视觉回归与 4 档断点截图仍要 `scripts/shot_ui.py` 或手工做。
"""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

# 本机 stdout 默认是 gbk（Windows 中文区，被管道/重定向接住时），而断言名里只要有一个
# GBK 排不下的字符（U+2212 减号、≤、✎…），check() 的 print 就会抛 UnicodeEncodeError ——
# 它发生在**运行时中途**，整轮自检连同汇总行一起没了，用户只看到一段 traceback。
# 修法：把 stdout/stderr 显式重配成 UTF-8（errors='replace' 兜底），断言口径一个字不动。
# 与 scripts/test_learn.py 里既有的同一处理保持一致；真控制台（WriteConsoleW）本来就是
# UTF-8，这一步只影响「被管道/重定向接住」的那条路 —— 而那正是自检被跑的方式。
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:      # 老 Python / 特殊流：宁可显示降级，也不能让自检死在这
            pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
DATA = os.path.join(ROOT, "data")
TMP = os.path.join(ROOT, "scripts", "_smoke_tmp")
PY = sys.executable

PASS = FAIL = 0
FAILURES: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> bool:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}")
    else:
        FAIL += 1
        FAILURES.append(name)
        print(f"  [FAIL] {name}  {detail}")
    return bool(cond)


# ----------------------------------------------------------------- 服务
def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_server(port: int) -> subprocess.Popen:
    # 每次自检都从空库开始：临时库留在原地会让第二次跑出「attempt=2」，结论不可复现
    if os.path.isdir(TMP):
        import shutil
        shutil.rmtree(TMP, ignore_errors=True)
    os.makedirs(TMP, exist_ok=True)
    env = dict(os.environ)
    env["DIC_DB_PATH"] = os.path.join(TMP, "dic.db")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    log = open(os.path.join(TMP, "server.log"), "w", encoding="utf-8")
    proc = subprocess.Popen(
        [PY, os.path.join(APP, "server.py"), "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    return proc


def wait_up(port: int, timeout: float = 40.0) -> bool:
    url = f"http://127.0.0.1:{port}/api/health"
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """页面路由是 RedirectResponse（/pipeline → /#a-flow），自检要看状态码本身。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        return None


_OPENER = urllib.request.build_opener(NoRedirect)


def call(port: int, path: str, method: str = "GET", body=None):
    """返回 (状态码, 解析后的 body 或原文)。4xx/3xx 不抛异常，交给断言判。"""
    url = f"http://127.0.0.1:{port}{path}"
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with _OPENER.open(req, timeout=15) as r:
            raw = r.read().decode("utf-8", "replace")
            code = r.status
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        code = e.code
    except Exception as e:  # 连不上 = 服务没起来
        return 0, str(e)
    try:
        return code, json.loads(raw)
    except Exception:
        return code, raw


# ----------------------------------------------------------------- 静态断言
def read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def grep_count(path: str, needle: str) -> int:
    return sum(1 for line in read(path).splitlines() if needle in line)


def _learn_element_pools_from_src() -> None:
    """把 `app/learn.py` 的 CORE / ELEM_BY_Q 当数据读一遍，断它们的内部一致性。

    这四组断言是**手工演算踩出来的坑**的机器版：
    - 下标越界（改了 CORE 忘了改 ELEM_BY_Q）；
    - 池子里只剩一条要素（「每一问至少命中一条」就退化成「必须命中那一条」，没有容错）；
    - 某一问漏登记（会静默退回「全部要素」，于是「写错问次不算命中」对那一问失效）。
    """
    import re
    src = read(os.path.join(APP, "learn.py")).splitlines()

    core = {}
    cur = None
    in_core = False
    for line in src:
        if line.startswith("CORE = {"):
            in_core = True
            continue
        if not in_core:
            continue
        if line.startswith("}"):
            break
        m = re.match(r'\s{4}"(t\d+)": \[', line)
        if m:
            cur = m.group(1)
            core[cur] = []
            continue
        if cur and '("' in line:
            content = line.strip().rstrip(",")
            content = content[1:content.rfind(")")]          # 去掉最外层括号
            if content.startswith(("(", '"')):
                content = content[1:]
            name = content.split('"')[0]
            rules = re.findall(r'"([^"]+)"', content[len(name) + 1:])
            if rules:
                core[cur].append((name, rules))

    elem, in_elem = {}, False
    for line in src:
        if line.startswith("ELEM_BY_Q = {"):
            in_elem = True
            continue
        if not in_elem:
            continue
        if line.startswith("}"):
            break
        m = re.match(r'\s{4}"(t\d+)": \{(.+)\},?\s*$', line)
        if m:
            qs = {}
            for q, ids in re.findall(r'"(q\d)":\s*\[([0-9,\s]*)\]', m.group(2)):
                qs[q] = [int(x) for x in ids.split(",") if x.strip()]
            elem[m.group(1)] = qs

    check("ELEM_BY_Q 与 CORE 的卡号完全一致", set(elem) == set(core),
          f"CORE={sorted(core)} ELEM_BY_Q={sorted(elem)}")

    problems = []
    for tid, spec in elem.items():
        n = len(core.get(tid) or [])
        for q, idxs in spec.items():
            if any(i >= n or i < 0 for i in idxs):
                problems.append(f"{tid}.{q} 越界（只有 {n} 条）：{idxs}")
            if len(idxs) < 1:
                problems.append(f"{tid}.{q} 是空池子：{idxs}")
        if set(spec) != {"q1", "q2", "q3", "q4"}:
            problems.append(f"{tid} 四问不齐：{sorted(spec)}")
    # 只要求「非空」。曾经要求「每问 ≥2 条」，那条规则把「什么时候失败 / 怎样迁移」
    # 这两问逼去硬凑第二条要素（它们的卡上就只有一条正面回答），反而把这一问问松了。
    # 单条要素 = 零容错，这件事由 test_learn.py 打印出来看，不在这里判失败。
    check("ELEM_BY_Q 的下标都在范围内且没有空池子", not problems, "；".join(problems))

    # 别名规则是绑定在**卡片自己的池子**上的。只在「该池子里的要素」与「本卡 CORE 对应
    # 下标上的要素」之间比对 —— 跨卡共用别名（内参、像素…）是正常且必要的，不算问题。
    def _drop_dup(seq):
        out = []
        for item in seq:
            if item not in out:
                out.append(item)
        return out

    mismatch = []
    for tid, spec in elem.items():
        card_rules = core.get(tid) or []
        for q, idxs in spec.items():
            for i in idxs:
                if 0 <= i < len(card_rules):
                    got = _drop_dup(card_rules[i][1])
                    want = _drop_dup([al for j in idxs
                                      for al in (card_rules[j][1] if j < len(card_rules) else [])])
                    if not set(got) <= set(want):
                        mismatch.append(f"{tid}.{q} 的要素「{card_rules[i][0]}」不在该问池子里")
    check("ELEM_BY_Q 指向的每条要素都真的属于该问的池子", not mismatch, "；".join(mismatch))

    # 结构是门槛：好答案用例的每一问都必须带分点，否则它会挂结构门 ——
    # 这个坑真的踩过（好答案写成散文，structure_of 只给 0.5，于是「好答案必须判已掌握」恒假）。
    # 注意答案在源码里是 "1. ……\n" "2. ……" 这样的**相邻字符串字面量**，
    # 所以要在拼接后的整段里数 `\n数字.`，逐行正则匹配是匹配不到的。
    test_src = read(os.path.join(ROOT, "scripts", "test_learn.py"))
    block = ""
    if "CASE_GOOD_T18 = answ(" in test_src:
        block = test_src.split("CASE_GOOD_T18 = answ(")[1].split("\n)")[0]
    flat = block.replace('"', "").replace("\\n", "\n")
    per_q = [len(re.findall(r"(?:^|\n)[ \t]*\d+\s*[.、）)]", seg))
             for seg in re.split(r"q[1-4]\s*=", flat)[1:]]
    check("test_learn 的好答案每问都写成分点（否则会挂结构门）",
          len(per_q) == 4 and all(n >= 2 for n in per_q),
          f"四问各自的点数为 {per_q}（应为四个都 ≥2）")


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

    # ---- 验收 16：接口总数 = 48。**加接口必须同步改这本账**，否则下面三条会红。
    # 这本账（40 基线 + 各轮增量）就是「这 48 由什么构成」的答案：
    #   40 = 迭代10 初版（Git 起点，commit 8622030）时既有的真基线，清单见 `设计描述.md` §7；
    #        注意 `升级描述.md` §1.3 自报的「42」是复述代码写完之后才实测的，它已经把
    #        下面那两条 learn 数在内了，不能当成本轮开工前的基线用。
    #   +2 = 迭代07 教学闭环：POST /api/learn/recite、GET /api/learn/records
    #   +1 = 迭代12 讲义 Word 导入：POST /api/teacher/handouts/docx（公式转 $LaTeX$）
    #   +3 = 迭代15 反馈闭环：POST /api/feedback、GET /api/feedback、POST /api/feedback/{fid}/status
    #   +2 = 毕业设计指导页（commit 8afddee，2026-10-12）：GET /api/guide（读目录）、
    #        POST /api/guide/read（记阅读进度）—— 本票之前这两条没进账，断言停在 46。
    API_LEDGER: list[tuple[str, int, str]] = [
        ("基线", 40, "迭代10 初版（Git 起点，commit 8622030）时既有的真基线，40 条清单见 `设计描述.md` §7"),
        ("learn", 2, "迭代07 教学闭环：POST /api/learn/recite、GET /api/learn/records"),
        ("docx", 1, "迭代12 讲义 Word 导入：POST /api/teacher/handouts/docx（公式转 $LaTeX$）"),
        ("反馈", 3, "迭代15 反馈闭环：POST /api/feedback、GET /api/feedback、POST /api/feedback/{fid}/status"),
        ("指导页", 2, "毕业设计指导页（commit 8afddee，2026-10-12）：GET /api/guide（读目录）、"
                    "POST /api/guide/read（记阅读进度）——本票之前这两条没进账，断言停在 46"),
    ]
    api_total = sum(n for _, n, _ in API_LEDGER)      # 40+2+1+3+2 = 48
    server_path = os.path.join(APP, "server.py")
    api_lines = [l for l in read(server_path).splitlines()
                 if l.startswith("@app.") and '("/api/' in l]
    check(f"验收16 · 接口总数 = {api_total}（{_ledger_text(API_LEDGER)}）",
          len(api_lines) == api_total,
          f"实测 {len(api_lines)}；账目：{_ledger_detail(API_LEDGER)}")
    check("验收16 · 五组新增接口都在（账目里那 8 条一条不少）",
          any("/api/learn/recite" in l for l in api_lines)
          and any("/api/learn/records" in l for l in api_lines)
          and any("/api/teacher/handouts/docx" in l for l in api_lines)
          and any('"/api/feedback"' in l for l in api_lines)
          and any("/api/feedback/{fid}/status" in l for l in api_lines)
          and any('"/api/guide"' in l for l in api_lines)
          and any('"/api/guide/read"' in l for l in api_lines))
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
    #        schema 5 → 6）—— 本票之前这张没进账，断言停在 13。
    TABLE_LEDGER: list[tuple[str, int, str]] = [
        ("基线", 12, "迭代10 初版（commit 8622030）时既有：lab / sample_log / upload_log / sync_log / "
                    "conflict / step_progress / app_meta / handout / term_draft / task / content_audit / "
                    "learn_recite（迭代07 教学闭环那张）"),
        ("反馈", 1, "迭代15 反馈闭环（commit 98cd346）：feedback（真人意见输入口，schema 4 → 5）"),
        ("名词卡模型换代", 1, "名词卡模型换代（commit bce05b1，2026-10-12）：section_read（讲义小节阅读进度，"
                            "schema 5 → 6）——本票之前这张没进账，断言停在 13"),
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

    # ---- 验收 16：schema_version = '6'。**升 schema 必须同步改这本账**（两处一起改）。
    # 这本账就是「为什么是 6」：4（迭代10 初版）→ 5（迭代15 加 feedback）→ 6（bce05b1 加 section_read）。
    SCHEMA_LEDGER: list[tuple[str, str]] = [
        ("4", "迭代10 初版（Git 起点）时既有的；learn_recite 之后、feedback 之前"),
        ("5", "迭代15 反馈闭环（commit 98cd346）：加 feedback 表"),
        ("6", "名词卡模型换代（commit bce05b1，2026-10-12）：加 section_read 表"),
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

    # ---- 验收 13：每轮交接文档 6 个小节
    out = os.path.join(ROOT, "out")
    dirs = sorted(d for d in os.listdir(out)
                  if d.startswith("迭代") and os.path.isdir(os.path.join(out, d)))
    missing = []
    wrong = []
    for d in dirs:
        p = os.path.join(out, d, "PROJECT_STATE.md")
        if not os.path.exists(p):
            missing.append(d)
            continue
        n = sum(1 for l in read(p).splitlines() if l.startswith("## "))
        if n != 6:
            wrong.append(f"{d}={n}")
    check("验收13 · 每个迭代目录都有 PROJECT_STATE.md", not missing, f"缺 {missing}")
    check("验收13 · 每份都是 6 个小节（五件事 + 已否决）", not wrong, f"异常 {wrong}")

    # ---- 验收 14：数值只在一处
    css = os.path.join(ROOT, "app", "static", "css")
    theme = read(os.path.join(css, "theme.css"))
    defs = [l for l in theme.splitlines() if l.startswith("  --") and l.rstrip().endswith((";",))]
    check("验收14 · theme.css 里没有令牌定义（都搬进 tokens.css）", not defs,
          f"仍定义 {len(defs)} 条")
    comp = read(os.path.join(css, "components.css"))
    naked = re.findall(r"(#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\()", comp)
    check("验收14 · components.css 无裸色值", not naked, f"命中 {naked[:5]}")
    check("验收14 · 无外部字体 / CDN",
          not any(k in (theme + comp) for k in ["@font-face", "fonts.googleapis", "cdn.", "@import"]))

    # ---- 迭代17 · P3-3：统一失败提示口径（「出了什么事 —— 下一步怎么办」）
    srv = read(os.path.join(APP, "server.py"))
    direct = re.findall(r"raise\s+HTTPException\(", srv)
    check("P3-3 · server.py 里没有裸 raise HTTPException（一律走 _err）", not direct,
          f"仍有 {len(direct)} 处")
    check("P3-3 · _err() 助手在（三段式：状态码 + 出了什么事 + 下一步）", "def _err(" in srv)
    n_err = len(re.findall(r"\b_err\(", srv)) - 1     # 减掉 def 那一处
    check("P3-3 · 失败路径都改用了 _err（≥30 处）", n_err >= 30, f"实测 {n_err} 处")

    # ---- 验收 11：评分规则的内部一致性（见 _learn_element_pools_from_src 的说明）
    _learn_element_pools_from_src()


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
    probes = [
        ("POST", "/api/labs", {}, 400),
        ("POST", "/api/teacher/tasks", {}, 400),
        ("POST", "/api/learn/recite", {}, 400),
        ("POST", "/api/learn/recite", {"term_id": "t999", "answers": good}, 404),
        ("POST", "/api/steps/a1", {"status": "zzz"}, 400),
        ("POST", "/api/feedback", {"observed": "短"}, 400),
        ("POST", "/api/conflicts/1/resolve", {"resolution": "zzz"}, 400),
        ("POST", "/api/sync", {"channel": "ftp"}, 400),
        ("GET", "/api/teacher/handouts/nope", None, 404),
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
                            ("/upload", "#upload"), ("/sync", "#sync"),
                            ("/terms", "#a-terms"), ("/teacher", "#teacher")]:
        code, _ = call(port, path)
        check(f"页面路由 {path} 重定向（307 → {want_hash}）", code in (307, 308), f"code={code}")
    code, _ = call(port, "/learn")
    check("刻意不加 /learn 页面（404）", code == 404, f"code={code}")

    # ---- 只读出口：这两个都用真跑才验证得了（favicon 曾是 204 带 body，
    #      h11 每次开页面抛一条 LocalProtocolError；dossier 曾在函数里局部 import）
    code, body = call(port, "/favicon.ico")
    check("页面路由 /favicon.ico 204 且不炸（204 不许带 body）", code == 204, f"code={code}")
    code, body = call(port, "/api/export/dossier")
    check("交付包 /api/export/dossier 200 且是真 zip（PK 开头）",
          code == 200 and str(body).startswith("PK"), f"code={code} head={str(body)[:12]!r}")


def unit_tests() -> None:
    print("\n[单元] scripts/test_learn.py（纯函数评分）")
    p = os.path.join(ROOT, "scripts", "test_learn.py")
    if not os.path.exists(p):
        check("scripts/test_learn.py 存在", False)
        return
    r = subprocess.run([PY, p], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUTF8": "1"})
    tail = (r.stdout or "")[-1500:]
    print(tail)
    check("test_learn.py 全过（退出码 0）", r.returncode == 0,
          f"exit={r.returncode} stderr={(r.stderr or '')[-600:]}")


def main() -> int:
    if not os.path.exists(os.path.join(APP, "server.py")):
        print(f"找不到 app/server.py，ROOT 判定错了？ROOT={ROOT}")
        return 2
    try:
        import fastapi  # noqa: F401
    except Exception:
        print(f"当前解释器没有 fastapi：{PY}")
        print("用项目的虚拟环境跑：.venv/Scripts/python.exe scripts/smoke_api.py")
        return 2

    print("=" * 68)
    print("DIC 课设工作台 · 端到端自检")
    print(f"  python : {PY}")
    print(f"  项目根 : {ROOT}")
    print("=" * 68)

    static_checks()

    port = free_port()
    print(f"\n[启动] python app/server.py --port {port}  (DIC_DB_PATH=scripts/_smoke_tmp/dic.db)")
    proc = start_server(port)
    try:
        if wait_up(port):
            runtime_checks(port)
        else:
            log = os.path.join(TMP, "server.log")
            tail = read(log)[-1200:] if os.path.exists(log) else "(无日志)"
            check("服务在 40s 内起来", False, f"日志尾部：\n{tail}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()

    unit_tests()

    print("\n" + "=" * 68)
    print(f"PASS {PASS} / FAIL {FAIL}")
    if FAILURES:
        print("失败项：")
        for f in FAILURES:
            print(f"  · {f}")
    print("=" * 68)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
