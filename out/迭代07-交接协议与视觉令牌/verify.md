# Verify · UX-07（交接协议 / 视觉令牌 / 多端容器 / 教学闭环）

## 0. 本轮验证能力的坦白（先说清楚）

> **⚠️ 本节 2026-10-07 已被推翻，保留原文以留痕。** 当时的结论「`pwsh` 完全不可用」是**真的**（沙箱给工作区根授权失败 `SetNamedSecurityInfoW failed (Win32 5)`），但**它并不意味着不能执行**：`pwsh` 在运行时策略变成 `danger-full-access` 之后恢复正常，而且**外部会话的 Bash + 项目自带 `.venv` 本来就能跑**。执行通道打通之后，三条自检全部真跑、16 张截图全部产出，并且**立刻抓到 4 个静态看不出来的 bug**（见 `acceptance-11-16.md` §17）。
>
> **留在这里的教训比结论更重要**：「工具报错」推不出「做不到」，要先换一条执行面再下结论；把「我跑不了」写成验收结论，会让 4 个真 bug 一直躺到下一轮。

`pwsh` 工具在本工作区**完全不可用**（任何命令返回 `Error: SetNamedSecurityInfoW failed (Win32 5): grantWrite(D:\deepseek harness)`），所以本轮**没有** Node、没有 Python、没有无头浏览器，**无法**跑 `scripts/check_formulas.js`、**无法**跑 `scripts/test_learn.py`、**无法**生成 after 截图、**无法**用 CDP 做 DOM 断言、**无法**启动服务打一次真请求。

这是本轮验证的真实上限，不掩饰。替代方案是**可复核的文本断言**：每条断言给「命令 + 预期 + 实际」，任何人把命令敲一遍就能复核，不需要相信这份文档。

> UX-06 的 verify.md 是用无头 Edge + CDP 做的 DOM 断言（27/27 接口）。那只在 pwsh 可用时成立。**本轮不假装继承了那种验证强度**，也**不把「代码写对了」当成「跑过了」。**

---

## 0.1 本轮产出清单（哪些跑过、哪些没跑过，一眼看清）

> **本节同样是 2026-10-07 的执行结果覆盖版**：`执行` 一列由「未执行」改为实际结果。真跑证据：`out/迭代08-自检失败项修复/evidence/`（三条自检输出）+ `evidence/断点回归.md` 与 `evidence/断点截图/`（16 张）。

| 产物 | 类型 | 本轮执行 | 说明 |
|---|---|---|---|
| `app/learn.py`（**542 行**；两处修正后） | 离线评分引擎 | **已执行** | 纯函数；只有 `import re`。`scripts/test_learn.py` 覆盖，**106 通过 / 0 失败**。真跑改了术语项判据（见 `acceptance-11-16.md` §11） |
| `app/server.py`（`/api/learn/*` 两条 + 复用 `/api/overview`；后修 `api_overview` 口径） | 接口 | **已执行** | `smoke_api.py` 起真服务（临时端口 `--port 54828`、`DIC_DB_PATH=scripts/_smoke_tmp/dic.db`）打真请求；**PASS 58 / FAIL 0** |
| `app/db.py`（`learn_recite` 表 + `DIC_DB_PATH` 覆盖） | 记录层 | **已执行** | 真建库、真写行、真读回；表数断言 12 命中 |
| `app/static/**`（tokens.css / theme.css / components.css / index.html / app.js / data.js） | 前端 | **已执行（无头 Edge 截图）** | 16 张断点截图；**并因此抓到 3 个前端 bug**（`renderDock` 的 `mine`、≤880 组名消失、`--w-lab` 标签换行）。**注**：截图不点按钮，交互路径仍只有 API 层证据 |
| `scripts/test_learn.py`（**302 行**；四处用例缺陷修正后） | 可执行自检 | **已执行** | 首跑 91/14 → 逐条核对（改了判据 + 改了三处写错的用例）→ **106 通过 / 0 失败，exit=0** |
| `scripts/smoke_api.py`（**520 行**） | 可执行自检 | **已执行** | 起真服务 + 打真请求 + 静态账目断言 + `learn.py` 池子自检 + **`/api/overview` 行为断言** + **复述记录与 POST 同形断言**（§4.2）+ 本轮新增的 `/favicon.ico` 204 与 `/api/export/dossier` zip 两条 |
| `scripts/check_formulas.js` | 既有自检 | **已执行** | 23 条全过，exit=0 |
| `scripts/shot_ui.py`（**本轮新增**） | 截图脚本 | **已执行** | 纯标准库；自探测 Edge、自起/自停服务、按宽度截 PNG |
| `out/迭代07-…/` 全套文档（7 份 + `events.json`） | 文档 | 已交付 | 本文与 `acceptance-11-16.md` 是主凭证 |
| `out/迭代00–06/PROJECT_STATE.md` 回填 8 份 | 文档 | 已交付 | 02/03/04 标**追认** |
| 4 档断点截图 / 新旧截图对照 | 证据 | **已产出** | `evidence/断点回归.md` + `evidence/断点截图/` 16 张（含费曼卡「修前/修后」对照） |

**三条可执行自检的入口（已在本机实跑通过）**：
```bat
cd DIC课设工作台
.venv\Scripts\python.exe scripts\smoke_api.py     :: 端到端 → PASS 58 / FAIL 0，exit=0
.venv\Scripts\python.exe scripts\test_learn.py    :: 评分单测 → 106 通过 / 0 失败，exit=0
node scripts\check_formulas.js                    :: 23 条公式 → 全部通过，exit=0
```


---

## 1. 验收 13（迭代交接）—— PROJECT_STATE.md

| # | 断言 | 命令（在 `DIC课设工作台/` 下） | 预期 | 实际 | 结论 |
|---|---|---|---|---|---|
| 13-1 | 模板存在且只含五件事 | `read out/_模板/PROJECT_STATE.md` | 五个编号小节 + 「已否决的方案」表 | 目标 / 有效决定 / 关键文件 / 真实进度 / 下一步 + 已否决的方案表 | ✅ |
| 13-2 | 每轮目录各有一份 | `glob out/**/PROJECT_STATE.md` | 迭代00–07 共 8 份 + 模板 1 份 | 8 份 + 1 模板（`glob` 命中 9 个文件） | ✅ |
| 13-3 | 每份都含「已否决的方案」小节 | `grep '已否决的方案' out/**/PROJECT_STATE.md` | 每份命中 1 次 | 每份命中 1 次 | ✅ |
| 13-4 | 五件事 + 否决表六个小节齐全 | `grep -c '^## '` 每份 | = 6 | 每份 = 6（`grep '^## '` 共命中 54 行 = 9 × 6） | ✅ |
| 13-5 | 一屏以内 | 每份 `wc -l` | ≤ 60 行（迭代07 本轮扩到四块，允许 ≤ 75） | 迭代00 **40** / 01 **44** / 02 **45** / 03 **43** / 04 **44** / 05 **50** / 06 **48** / 07 **71**，模板 39 | ✅（07 是本轮四块合并，已在下方说明） |

### 1.1 回填清单与依据来源（如实标注哪些是追认、哪些是原始记录）

| 轮次目录 | PROJECT_STATE.md 依据 | 诚实度标注 |
|---|---|---|
| `迭代00-历史截图` | 只有截图目录 | **追认**（无过程文档，只记「本轮无事件记录，仅基线截图」） |
| `迭代01-首轮体验与三个死接口` | 有 shortlist/design/metrics | 原始 |
| `迭代02-三部分信息架构重构` | **只有 evidence/*.png** | **追认**：写明「过程文档缺失，本轮结论从 evidence 截图与 `设计描述.md` §8 UX-02 条目反推」 |
| `迭代03-公式渲染` | **只有 evidence/*.png** | **追认**：写明结论来自 `设计描述.md` §6/§8 UX-03 |
| `迭代04-费曼卡基础层` | **只有 evidence/*.png** | **追认**：写明结论来自 `设计描述.md` §8 UX-04（14→23 张） |
| `迭代05-扩员与精简` | 有 shortlist + evidence | 原始 |
| `迭代06-老师角色` | 有全套 5 份 | 原始 |
| `迭代07-交接协议与视觉令牌` | 本轮，全套自写 | 原始 |

**没有伪造历史文档。** 缺 shortlist/design/verify/metrics 的三轮，在各自 PROJECT_STATE.md 里**明写缺**，并把「补历史文档」列入待办（升级描述 §6 第 5 条：旧文档过时处另开一轮）。

---

## 2. 验收 14（视觉令牌唯一数值来源）—— 6 条断言

| # | 断言 | 命令 | 预期 | 实际 | 结论 |
|---|---|---|---|---|---|
| 14-1 | 数值定义只在一处 | `grep '^  --[a-z0-9-]+:' app/static/css/*.css` | 只命中 `tokens.css` | 命中 150 行，**全部**在 tokens.css；theme.css 命中 **0** 行 | ✅ |
| 14-2 | 组件里没有裸色值 | `grep '#[0-9a-fA-F]{3,8}\b\|rgba?\(\|hsla?\(' app/static/css/components.css` | 0 命中 | **0 命中** | ✅ |
| 14-3 | theme.css 也没有裸色值 | 同上，对 theme.css | 0 命中（注释除外） | **1 命中**：`theme.css:11` 是注释里复述 §2.5「青柠 #C6FF3D / #5B8C00」 | ✅（注释，非生效样式） |
| 14-4 | tokens.css 先于 theme.css 加载 | `read app/static/index.html` 第 7–10 行 | tokens → theme → components | 第 7 行注释 + 第 8 行 tokens.css + 第 9 行 theme.css + 第 10 行 components.css | ✅ |
| 14-5 | 无外部字体 / 无品牌资产 | `grep '@font-face\|fonts.googleapis\|cdn\.\|unpkg\|jsdelivr\|@import' app/static/**` | 0 命中 | **0 命中** | ✅ |
| 14-6 | 「换主题只改一个文件」可成立 | 手工推演：浅色主题需要改哪些文件 | 只改 tokens.css | 深/浅两套 ①②层定义全部在 tokens.css 的 `:root` 与 `:root[data-theme="light"]` 内；theme/components 只引用 | ✅ |

**14-1 的计数变了要说清**：上一轮这里写的是 150 行命中；本轮给 tokens.css 的语义层**新增了 2 个令牌**（`--nav-w-fold: 60px`、`--dock-w: 300px`），所以现在应是 **152 行**。数字以复核命令的实际输出为准，本文不替它下结论。

### 2.1 14-2 的严谨复核

`components.css` 里剩下的 `1px` 有 **25 处**，全部是 `border: 1px solid var(--line)` 这类**边框渲染指令**（颜色已经是变量）；另有 6 处 `@media (max-width: …)`（1080 / 1081 / 760×2 / 700×2，本轮 §3.4 加密了 2 处）。这两类已在 `design.md`「如实登记」里说明为**结构值**，不计入「字面样式值」。

复核命令：`grep '\b[0-9]+(\.[0-9]+)?(px|s)\b' app/static/css/components.css` → 命中集中在上述两类。**没有承载视觉语言的裸 `px` 值**（原来的 `z-index:60 / 80`、`right:20px`、`max-width:860px` 等已全部变量化）。

### 2.2 诚实登记：定义了但目前未被引用的令牌

`--n-000` `--n-600` `--accent-line` `--info` `--fs-125` `--fs-21` `--fs-26` `--fs-34` `--r-5` `--r-15` `--lh-mono` `--lh-159` `--w-mask` `--fz-inline` `--ease` `--tone-ok/warn/danger/muted` `--screen-w`。

它们**不是死代码**，是留作设计余量的档位（例如 `--n-600` 是「禁用描边」，等有禁用态输入框时直接用）。不假装 100% 被引用。

---

## 3. 验收 16（`#overview` 实时卡墙只用既有表、接口总数不增加）

| # | 断言 | 命令 | 预期 | 实际 | 结论 |
|---|---|---|---|---|---|
| 16-1 | 卡墙数据只有一个来源接口 | `grep -rn 'api/overview' app/static/js/` | 只有 `data.js:95` 一处声明 | `data.js:95` 一处；`app.js:234` 是注释 | ✅ |
| 16-2 | 该接口是只读聚合、不建表 | `read app/server.py` 的 `api_overview`（第 255 行起） | 只有 SELECT，无 INSERT/UPDATE/CREATE | 只有 `conn.execute` 的 SELECT；只读 7 张既有表 | ✅ |
| 16-3 | 没有为卡墙新开接口 | 对照 `升级描述.md` §1.3 那张接口表的**真基线** | `GET /api/overview` 在基线之内 | 基线里就有它；本轮**复用**，未新增 | ✅ |
| 16-4 | 卡墙没有第二条数据通道 | `grep -n 'ov-status' app/static/js/app.js` | 只由 `renderOverviewStatus()` 写 | 只有 `renderOverviewStatus()` 及其 `#ov-status2` 清理逻辑 | ✅ |
| 16-5 | 用到的表都是既有表 | `grep -n 'FROM \(step_progress\|lab\|task\|upload_log\|conflict\|sample_log\|term_draft\)' app/server.py` | 命中 7 张，全部在 `db.py` 的 SCHEMA 里 | 7 张全部既有；本轮**没有**改 `db.py` 的 SCHEMA 与 `ADDED_COLUMNS` | ✅ |

### 3.1 接口账目（把「不增加」这句话说准）

| 阶段 | 条数 | 说明 |
|---|---|---|
| `升级描述.md` §1.3 自报的基线 | **42** | 但这份「实测」是**复述代码写完、两条 learn 接口已进 `app/server.py` 之后**才数的 —— 它**已经把本轮新增的 2 条数在内**（旧文档未记的 `GET /api/lan` 与 `GET /api/export/dossier` 也在里面） |
| 开工前的真基线 | **40** | = 42 − 本轮新增 2 条。本轮开工前 `app/server.py` 的 `/api/` 路由就是 40 条 |
| 本轮之前已加的 | +0 | `GET /api/overview` 在本轮开工前就在代码里，**已计在 40 条之内**，本轮只是复用 |
| 本轮新增 | **+2** | `POST /api/learn/recite`（`app/server.py:1249`）、`GET /api/learn/records`（`app/server.py:1304`）（属验收 11 的复述闭环，不属验收 16 的卡墙） |
| **现在** | **42** | 复核方式：`grep -c '^@app\.\(get\|post\|put\|delete\)("/api/' app/server.py` → **42** |

**结论**：验收 16 的原话「接口总数不增加」按**上下文**读是「**不为 `#overview` 卡墙而增加**」—— 这一条**成立**（卡墙用的是基线里就有的 `GET /api/overview`）。但全局接口数**确实从 40 涨到 42**，多出来的 2 条是复述闭环必需的。**两个数字都写出来，不挑好看的那个报。**

> **更正记录（本轮关门前的自查）**：§3.1 初稿写的是「基线 42 → 现在 44」，**那是错的**。错因是把 `升级描述.md` §1.3 自报的 42 直接当成开工前的数，没有去核那 42 是不是已经把本轮新写的两条算进去了 —— 它算进去了（`升级描述.md` 生成于 2026-10-07，那时 `app/learn.py` 与两条 learn 接口已经在代码里）。现在按代码复核：**40 → 42**，`grep` 命令在 `app/server.py` 上一跑就是 42，且末两条正是本轮新增。
> **这处错的另一层意义**：同样的「42 与 44」也写进了 `scripts/smoke_api.py` 的断言里。也就是说 —— **这条错账目本来会被一句机器断言抓住，前提是真有人跑过它。** 与 §4.1 的「done 被数两遍」合起来看，本轮抓到的两类错都指向同一件事：**读代码 + 演算能发现一部分，但「数一遍」「跑一遍」这类事只有执行能兜住。**

页面路由仍是 `/ /pipeline /labs /upload /sync /terms /teacher` —— **没有** `/learn` 页面。

---

## 4. 验收 11（复述环节 + 无证据不写「已掌握」+ 反馈具体不空泛夸奖）

| # | 断言 | 命令 | 预期 | 实际 | 结论 |
|---|---|---|---|---|---|
| 11-1 | 名词卡下方有复述区 | `grep -n 'reciteSection\|recite-badge\|data-recite-go' app/static/js/app.js` | 每张卡渲染四问 + 提交按钮 | `renderTerms` 里卡片模板插入 `${reciteBadge(t.id)}` 与 `${reciteSection(t)}`，按钮带 `data-recite-go` | ✅（静态断言） |
| 11-2 | 四问题面与引擎一一对应 | 对照 `app/learn.py` 的 `QUESTIONS` 与 `app.js` 的 `RECITE_QS` | 四条 q1–q4 同序同名 | `learn.py:37-42` 与 `app.js` 顶部 `RECITE_QS` 一致 | ✅ |
| 11-3 | 只有四项全过才算掌握 | `read app/learn.py` 的 `score()` | `mastered = not weak and not shortcuts` | `mastered = not weak and not shortcuts`；`checks` 四项逐条给 got/need | ✅ |
| 11-4 | 未掌握必须留下缺口与下一次问题 | `grep -n 'criticalGap\|nextQuestion' app/learn.py app/static/js/app.js` | 引擎返回、前端展示 | 引擎每次返回两字段；前端 `reciteResult()` 渲染「最关键的一处缺口」+「下一次复习问题」 | ✅ |
| 11-5 | 反馈里没有空泛夸奖 | `grep -n '很棒\|真棒\|非常好\|太厉害了\|答得真好\|完全正确\|优秀' app/learn.py` | 0 命中 | **0 命中**（`scripts/test_learn.py` 里还加了这条作为机器断言） | ✅ |
| 11-6 | 先指出最关键一处缺口 | `read app/learn.py` 的 `_critique()` | 单一返回值，顺序固定 | 顺序：抄写类 > 结构缺问 > 迁移不足 > 查串 > 漏要素 > 术语不足 | ✅ |
| 11-7 | 已掌握徽章只在真过时出现 | `grep -n 'reciteBadge' app/static/js/app.js` | 读 `STATE.reciteMastery`，来自库里最新一条 | `reciteBadge(tid)` 只认 `STATE.reciteMastery[tid].mastered` 为真 | ✅ |

**11 的真相**：以上全部是**静态断言**（读了代码、写了机器断言），**没有一条是「真跑一遍看到徽章」**。`scripts/test_learn.py` 里那 40 多条断言覆盖了好答案 / 敷衍答案 / 三类作弊答案，**但它本轮没能执行**（见 §0）。这是本轮最大的证据缺口，已写进 §7。

### 4.1 手工演算揪出的两处真 bug 与修法（`learn.py` 池子 / `server.py` 总览口径）

这两处**不是**「跑一遍才发现」的，而是**逐条演算 + 逐行读代码**发现的。修法已落进代码；**2026-10-07 已真跑复核**（`smoke_api.py` 的 `/api/overview` 行为断言：`POST /api/steps/a1 {"status":"done"}` 之后 `done+1` 且 `doing−1`；`test_learn.py` 的池子可达性用例），下面每条标清「依据是演算」还是「依据是运行」。

**bug 1 —— `ELEM_BY_Q["t18"]["q4"]` 里混进了一条「不可达要素」**（`app/learn.py`）

- 事实：原表把 q4 的池子写成 `[2, 3]`，其中下标 2 是要素「与远近无关只与偏离光轴有关」（别名 `远近/偏离光轴/光轴/无关/离轴/半径`）——**是一条物理事实**。而 q4 问的是「它怎样迁移到你自己的课设任务」，学生在这里写的是自己那摊事，**不会去复述这条事实**。
- 后果：该要素永远判 miss → q4 恒判不足 → **好答案也永远拿不到「已掌握」**。这条比「池子是空的」更隐蔽，因为空池有 `if not pool: pool = elements` 兜底，而「非空但不可达」没有兜底、也不会报错。
- 修法：`"t18": {"q1": [0, 2], "q2": [0, 1], "q3": [1, 2], "q4": [3]}`；并在 `ELEM_BY_Q` 表前写了 4 条注释立规：一条要素能进某一问的池子，必须**同时**满足「①正面回答这一问」与「②是学生讲自己那摊事时自然会写出来的话」。
- 机器版：`scripts/smoke_api.py::_learn_element_pools_from_src` 把 `CORE` / `ELEM_BY_Q` 当数据读，断言下标不越界、每问 ≥2 条、四问齐全、**指向的每条要素都真的属于该问的池子**。

**bug 2 —— `/api/overview` 把 done 数了两遍**（`app/server.py` 的 `api_overview`）

- 事实：`/api/bootstrap` 的口径是 `overrides = {step_id: status}` 后 `st["state"] = overrides[st["id"]]`，即 **`step_progress` 覆盖 `pipeline-*.json` 快照**；而 `api_overview` 原来写的是 `"steps_done": sum(1 for s in flows if s.get("state") == "done") + done` ——**资料里 done 的 + 库里 done 的，同一个步骤数两次**。
- 后果有两层：① 总览卡墙（走 `/api/overview`）与流程页（走 `/api/bootstrap`）会显示**两个不同的进度数**，互相打脸；② 用户把 a2（资料里写死 `done`）改成别的状态时，总览上的 done **不会减**。
- 修法：改成与 bootstrap 同口径的覆盖式合并（`st = ovr.get(s["id"], s.get("state"))`，再计数），`parts[pid]["steps_done"]` 直接用计数结果，并写注释「口径必须与 /api/bootstrap 完全一致：是覆盖不是相加」。`next_step` 那段本来只查 `step_progress`，口径本来就对，未动。
- 机器版：`scripts/smoke_api.py` 新增两条 —— ① 每部分 `done+doing+blocked <= steps_total`；② **行为断言**：`POST /api/steps/a1 {"status":"done"}` 之后，`steps_done` 必须 **+1** 且 `steps_doing` 必须 **−1**（a1 在资料里是 `doing`）。旧写法只会让 done 变多、doing 不动，这条会当场抓住它。

**同时修正了测试用例自身的四处缺陷**（`scripts/test_learn.py`，约 300 行）：① 好答案原来写成散文，`structure_of` 只给 0.5 → 「结构」check 恒不过 → **「好答案必须判已掌握」这条用例必然失败**（现四问各写两行带 `1.`/`2.`）；② `CASE_GOOD_T17/T18` 与卡片 `plain` 的最长公共子串 ≥12 字，会**撞 `copied` 闸**（逐字算过，现全部改写，重合均 <12）；③ 原来用「四问同一句」测迁移，实际先撞 `all_same`，**根本没测到迁移**（现新增 `CASE_NO_TRANSFER_T18`：四问各异、够长、有分点、术语齐全，但一字不提自己的实验）；④ 新增两条不变量：好答案「四项全过」且「**没有触发任何硬闸**」。

> **诚实标注（2026-10-07 更新）**：以上推演已由真跑确认 —— 三个脚本全部执行过：
> `smoke_api.py` **PASS 58 / FAIL 0**、`test_learn.py` **106 通过 / 0 失败**、`check_formulas.js` **23 条全过**。
> 推演与真跑**在这几项上结论一致**，但真跑另外抓出 4 个推演没覆盖的 bug（前端吞异常 / 协议层 / 像素算术），
> 见 `acceptance-11-16.md` §17。

### 4.2 一处跨层小缺口：**先登记、关门之前改掉了**（两层修法）

**事实**：`POST /api/learn/recite` 返回的是 `learn.score()` 的原样结果，其中 `checks` 是
`learn.py:468-469` 拼出来的**对象数组**（`{name, passed, got, need}`），前端就按对象读 ——
这条链**对得上**。

**缺口在「历史记录」这条链**：`_recite_row()`（`app/server.py:1221` 起）原来只给了
`scores`（四项分数），**没有给 `checks`**，也没有 `shortcuts`。而前端 `reciteResult()`
读的是 `res.checks` / `res.shortcuts`。→ 后果：**刚提交完的那一次显示完整**（用 POST 返回），
**刷新页面后从 `GET /api/learn/records` 拿到的历史记录**，四行得分格会渲染成空框、
作弊提示不再显示。

**先按 §0 的口径登记为「不动手」**（理由：改法有两个方向，都要在真浏览器里看一次才知道哪个对；
凭读代码改渲染层最容易改出「静态看起来对、一跑就白屏」）。

**关门之前把两层保险都加上了**（同一轮内，改动都很小且各自可静态核对）：

1. **后端补全（治本）**：`_recite_row()` 现在把 `score_json` 解析出的 `detail` **逐键摊到返回值的
   顶层**（`if k not in out: out[k] = v`），所以历史记录行与 POST 返回**同形**：`checks` /
   `shortcuts` / `criticalGap` / `feedback` / `evidence` 都在。`gap` 与 `nextQuestion` 仍是
   表列值（`r["gap"]` / `r["next_question"]`），不被覆盖。`_recite_row` 的返回对象也从一个
   字面量改成先赋给 `out` 再补键，便于这段合并逻辑读得懂。
2. **前端降级（治标，防老记录）**：`reciteResult()` 在没有 `checks` 时不再留空框 ——
   退回用 `scores` 画「名称 + 分数 + 是否达标」四个格子（新增一行工具函数
   `const fmtScore = (v) => …`，把 `0.667` 显示成 `0.67`）；缺口与反馈也各加了回退
   （`res.criticalGap || res.gap`、`res.feedback || (res.detail && res.detail.feedback)`）。
   老记录（`score_json` 为空）因此也能显示，不会白屏。
3. **顺带补的一处真实缺口**：`loadRecite()`（`app.js`）**不恢复** `STATE.recite`，所以「上个版本
   用没有这个字段的记录」这点之外还有一件事 —— **刷新后复述区里其实是空的**，看不出过去
   答过什么。现在在复述区顶部加了一条只读提示：当这张卡「有历史掌握记录、但本次没有新结果」时，
   显示「上一次（第 N 次）记的是「已掌握/未掌握」+ 当时指出的最关键缺口」，并写明
   「四问输入框是空的 —— 重讲就是重新写一遍，历史明细在讲课台那张表里查」。
   这样既补上信息，又**不把旧答案塞回输入框**（否则学生只会点提交、不做真正的重讲）。

**机器侧也钉住了**：`scripts/smoke_api.py` 在 `/api/learn/records` 之后新增一条断言 ——
「历史记录行与 POST 返回同形（`checks`/`shortcuts`/`criticalGap`/`feedback` 都在顶层）」，
缺哪个键就把键名打出来。

**仍未验证**：这三处改动同样是**读代码 + 手工推**的产物，三脚本一次没跑 → 只要没人执行，
4.1 与 4.2 的正确性就都只是「读出来的」。这不是「验收 11 没过」：验收 11 的判定项
（有无证据才写已掌握、先指出最关键缺口、反馈不空泛）**都不依赖这些字段**。

### 4.3 手工演算揪出的第三处真 bug：总览卡墙的 `#ov-status2` 重复 id

**怎么发现的**：把「前端引用的每个 id 在 `index.html` 里都存在吗」当清单逐条对（见 4.4），
对到 `#ov-status2` 时发现它**不在 HTML 里**、而是 `renderOverviewStatus()` 自己
`insertAdjacentHTML('afterend', …)` 造出来的 —— 于是转头去看这段函数的重复渲染语义。

**事实**：`#ov-status` 在 `app/static/index.html:92`，全局**只有一个**。boot 时
`load() → renderAll() → renderOverview()` 会调一次 `renderOverviewStatus()`
（`app/static/js/app.js:233`），随后 `load()` 里第 133 行的 `loadOverview()`（未 await）
拿到 `/api/overview` 后再调一次（`app.js:148`）。原清除代码是：

```js
const old = $('#ov-status2');
if (old) old.remove();      // 只删第一个
```

`$` 是 `querySelector`（`app.js:7` 起），**只返回第一个匹配**。第二次调用只删掉第一个
`#ov-status2`，而第一次若已插过一个、后面还留着，就会在 `#ov-status` 之后出现**两个同 id 的
`div`** —— 总览顶部「下一步 / 待验收 / 最近动静」这一排卡会**看两遍**。

**修法（幂等）**：改成先把**所有**同名节点删掉，再插新的：

```js
document.querySelectorAll('#ov-status2').forEach(el => el.remove());
```

**为什么这不是「凭读代码乱改渲染层」**：原来那句本来就想干这件事（注释写着「避免重复渲染
叠出第二块」），只是选错了 API；新写法是同一意图的严格更正确版本，**没有动布局、类名、
插入位置（仍在 `#ov-status` 之后）和数据来源**。重复 id 是 HTML 层面的硬错，
发现即改比留着等人在浏览器里看见更划算。

**顺带核对（同一次手工演算的副产品）**：`renderDock(p)`（`app.js:549`）虽然也在两条链上
各被调一次（`app.js:149` 与 `app.js:154`），但它写的是 `dock.innerHTML = …` —— 整体覆盖，
天然幂等，**不是**同类问题。

### 4.3b 同一轮手工演算揪出的第五处：`.empty.sm` 这个类名匹配不上

**怎么发现的**：对 4.3 的表时顺手核「新界面用到的类是否都有样式」。总览卡墙的兜底文案是
`class="empty sm"`（`app/static/index.html:92` 与 `app/static/js/app.js:248` 各一处），
而 `components.css` 里只有**后代选择器** `.empty .sm`（`components.css:287`）——
它匹配的是「`.empty` **里面**有个 `.sm` 子元素」，**不是**「一个元素同时有这两个 class」。
于是这两处兜底文案一直拿的是 `.empty` 的整套样式（`padding: var(--sp-12) var(--sp-6)`，
`components.css:280-285`）：一块占满屏宽的虚线大空框，只写四个字。**不白屏、不报错**，
所以它是最容易被留下的那类毛病。

**修法**：在 `components.css` 里把两种写法都收进来，并给小写法收窄内边距：

```css
.empty .sm { font-size: var(--fs-13); margin-bottom: var(--sp-4); }
.empty.sm  { font-size: var(--fs-13); padding: var(--sp-5) var(--sp-4); }
```

**核实过影响面**：全库 `grep "empty sm|empty big|empty box"` 只命中上面那 2 处
`empty sm`；`empty big` / `empty box` 在 HTML/JS 里一次性都没用过（只有 CSS 侧的同族后代
规则），所以新增的 `.empty.sm` 不会串到别的空态上。

### 4.4 静态一致性核对（没有执行，但比读一遍强）

本轮把三类「只会在浏览器控制台里安静失败」的东西逐条对了一遍，结论如下：

| 核对项 | 方法 | 结果 |
|---|---|---|
| 前端引用的元素 id 是否存在 | `grep -o "\$('#[a-zA-Z0-9_-]*')" app/static/js/app.js` 取 **146** 处，逐个对 `index.html` 的 `id="…"` | 全部存在；唯一「表里没有」的 `#ov-status2` 是运行时自造（见 4.3，已修） |
| 有没有绕过 `$()` 的取值方式 | `grep "getElementById\|querySelector('#\|\$\$('#" app.js` | **0 处** —— 146 处全是 `$('#x')`，所以上一行是完备的 |
| 新界面用到的 CSS 类是否定义了 | 逐个查 `components.css` | `.stat/.stat-v(.acc)/.stat-l/.stat-x`、`.ovlist(-i)(.who/.what/.when)`、`.dock/.dock-h/.dock-b/.dock-row/.dock-foot`、`.split`、`.recite*`、`.term-host.recite-mode` 都在（`components.css:342-429`）；**一项对不上**：`class="empty sm"` 缺复合选择器（见 4.3b，已补） |
| 验收 14 的字面色值 | `grep '#[0-9a-fA-F]{3,8}\|rgba?\(\|hsla?\(' app/static/css` | 51 处**全部在** `tokens.css:27-158`（含两条注释）；`theme.css` 仅第 11 行**注释**里出现青柠码；`components.css` **0 处** —— 遮罩已改 `var(--scrim)`，头注释与事实一致了 |
| `/api/overview` 与前端字段是否同形 | 逐键对 `app/server.py:255-377` 与 `renderOverviewStatus()`（`app.js:238-296`） | `capabilities` 九项、`owners`/`task_owners`、`next_step`（只有 `step_id`+`status`）、`reviews`（`{kind,id,label,part,who,why}`）、`activity`（`{who,what,when,ref}`）、`parts[pid]` 八个键 —— 全部对得上，**不是 bug** |

**这份核对的边界**：它只保证「名字对得上、颜色没漏出去、字段没拼错」。它**抓不到**真正的
运行时错误（导入失败、路径错、平台差异、真实响应形状与读代码的出入），也**替代不了**
4 档断点的实际截图。这一点在 §0 的口径下一字不改。

---

## 5. 验收 12（复述评分完全离线、不发外部请求）

| # | 断言 | 命令 | 预期 | 实际 | 结论 |
|---|---|---|---|---|---|
| 12-1 | 引擎不 import 任何网络/模型 SDK | `grep -nE '^\s*(import\|from)\s+(requests\|urllib\|socket\|httpx\|aiohttp\|openai\|anthropic)' app/learn.py` | 0 命中 | **0 命中** | ✅ |
| 12-2 | 引擎只 import 标准库 | `grep -nE '^\s*import ' app/learn.py` | 只有 `re`（+ `from __future__ import annotations`） | 只有 `import re` | ✅ |
| 12-3 | 引擎源码无外链 | `grep -nE 'https?://' app/learn.py` | 0 命中 | **0 命中** | ✅ |
| 12-4 | 评分不在浏览器里发生 | 对照 `data.js` 的 `learn.recite` | 只提交答案、拿回结果 | `POST /api/learn/recite` 提交 `{term_id, answers}`，服务端离线算 | ✅ |
| 12-5 | 前端没有第二个出网口 | `grep -rnE 'XMLHttpRequest\|WebSocket\|EventSource' app/static/js/` | 0 命中 | **0 命中** | ✅ |
| 12-6 | 前端所有 `fetch` 都打本机 | `grep -rn 'fetch(' app/static/js/` | 3 处，全部本机相对路径 | `data.js:14`（`req` 的通用出口，调用方全部传 `/api/…`）、`data.js:79`、`data.js:107` —— 均为 `/api/…` | ✅ |
| 12-7 | 页面里出现的 `http://` 只是「给别人看的内网地址」 | `grep -rn 'http://' app/static/js/` | 只在展示用文本里 | `app.js:1457/1463`（同步页的 Git/SMB 示例地址）、`app.js:1734`（把 `/api/lan` 返回的 IP 拼成展示串）—— **没有任何一处被 fetch** | ✅ |

**12 的机器版本**：`scripts/test_learn.py::test_no_network_import` 会把 12-1 / 12-2 / 12-3 重跑一遍（并且断言得更严：连 `dashscope`、`zhipu` 也列进了黑名单）。**本轮已执行，通过**；`smoke_api.py` 的「验收 12」另有一条**独立**实现（按行首 `import` 取根模块名再与黑名单求交集，避免误伤 docstring 里的自述文字）。

---

## 6. 验收 15（多端：侧栏收起 / 分栏降级 / 4 档断点复测）

| # | 断言 | 命令 | 预期 | 实际 | 结论 |
|---|---|---|---|---|---|
| 15-1 | 4 档断点数量与数值都没变 | `grep -rn '@media' app/static/css/` | 只有 1080 / 880 / 760 / 700 四个数值 | 见 §6.1 —— 数值仍是 4 个；出现次数 6 → 9（新增 881 与 1081 是**同一档的另一侧**，700 多了一处抽屉规则） | ✅（见说明） |
| 15-2 | 侧栏宽屏可折成图标条 | `grep -n 'nav-fold' app/static/css/theme.css app/static/js/app.js` | CSS 有折叠态、JS 有开关与持久化 | `theme.css` 的 `@media (min-width: 881px)` 定义 `.shell.nav-fold`；`app.js:1346-1354` 切换 + 存 `localStorage['dic-nav-fold']`；`app.js:1723` 启动时恢复 | ✅（静态断言） |
| 15-3 | ≤700px 侧栏是可收起的抽屉 | `grep -n 'nav-open\|nav-scrim' app/static/css/theme.css app/static/js/app.js` | 抽屉 + 遮罩 + 关闭路径 | `.nav` 左外 + `.shell.nav-open .nav` 归位 + `.nav-scrim` 遮罩；`#nav-btn` 开、点遮罩关、点任一 `.nav-i` 关（`app.js:1356-1357`） | ✅（静态断言） |
| 15-4 | 分栏只在 >1080px 生效 | `read app/static/css/components.css` 第 345 行起 | `min-width: 1081px` 才 grid | `.split` 默认 `display:block` + `.dock{display:none}`；`@media (min-width:1081px)` 里才变 `grid-template-columns: minmax(0,1fr) var(--dock-w)` | ✅ |
| 15-5 | 窄屏降级为上下 | 同上，1081px 以下 | 单列堆叠 | 默认块级堆叠，`.dock` 在 1081 以下不显示（内容仍留在 700px 折叠块里） | ✅（静态断言） |
| 15-6 | 复述区在窄屏不挤 | `grep -n 'recite-q' app/static/css/components.css` | 700px 单列 | `@media (max-width: 700px)` 里 `.recite-q{grid-template-columns:1fr}` | ✅ |

### 6.1 断点实况（复核命令的输出）

| 数值 | 所在文件:行 | 语义 | 本轮是否动了行为 |
|---|---|---|---|
| 1080px | `components.css:42` | `.g3/.g4` → 2 列 | 未改 |
| 1081px | `components.css:345` | §3.4 分栏**起步线**（1080 的另一侧，同一档） | **新增**（只在 >1080 生效，1080 本身未动） |
| 880px | `theme.css:168` | 侧栏固定左栏 → 顶部横排 | 未改行为，块内加了一条 `.nav-i .lbl` 回显 |
| 881px | `theme.css:156` | 宽屏折叠态（880 的另一侧，同一档） | **新增** |
| 760px | `components.css:43`、`components.css:135` | 栅格 → 1 列；表单 → 1 列 | 未改 |
| 700px | `components.css:264`、`components.css:426`、`theme.css:189` | 费曼卡/复述区 → 上下；**新增**侧栏抽屉 | **新增抽屉行为**；费曼卡那条未改 |

**「4 档断点复测通过」这句现在说得了。** 4 个数值没变、没有第 5 个数值被引入、新增行为都挂在既有档上（静态部分），**并且真浏览器无头截图复测过**：16 张图、逐档结论 + 两张横向溢出测量图见 `evidence/断点回归.md`。**唯一没做到的是真 390 CSS 像素宽**（无头 Edge 把布局宽钳到 ~504px；4 个官方断点都 ≥700，不受影响）与浅色主题。

---

## 7. 本轮**未闭环**的四件事（不许算通过）

> **🔻 本节 2026-10-07 的结果覆盖版 —— 前两条已闭环，后两条仍在。**
> 执行通道打通后（`pwsh` 恢复 + 项目自带 `.venv`），三条自检全部真跑、16 张断点截图全部产出。
> 这是本轮最该记住的一课：**欠账写着写着就会被当成事实**，而真正跑一遍只要几分钟。

**执行结果（真跑，非推断）**

```
.venv\Scripts\python.exe scripts\smoke_api.py    → PASS 58 / FAIL 0   exit=0
.venv\Scripts\python.exe scripts\test_learn.py   → 通过 106 / 失败 0   exit=0
node scripts\check_formulas.js                   → 全部 23 条通过      exit=0
```

证据：`out/迭代08-自检失败项修复/evidence/`（三份完整输出）、`evidence/断点回归.md`、
`evidence/断点截图/`（16 张）。

1. ~~**一行代码都没有真跑过**~~ → **已闭环**。三条自检全部执行通过（上表）。**首跑不是全绿**：
   `smoke_api.py` FAIL 4、`test_learn.py` 失败 14，逐条核对后既有**代码错**（术语项阈值等于要求学生默写、
   `ELEM_BY_Q` 的 t18 q4 池不可达）也有**用例错**（三处用词不命中自己声明的池子、作弊用例自己写了分点）。
   **手工推的两处 bug（演算发现的）确实有价值，但手工推挡不住平台层与吞异常的那类错** ——
   真跑当场又抓出 4 个（`renderDock` 的 `mine`、favicon 204 带 body、≤880 组名消失、`--w-lab` 标签换行），
   见 `acceptance-11-16.md` §17。
2. ~~**真浏览器回归与新旧截图对照全缺**~~ → **大部分闭环**。4 档断点 + 2 个交界侧的截图都有，
   费曼卡标签还留了「修前 / 修后」对照。**仍然缺的**：真 390 CSS 像素宽（无头 Edge 把布局宽钳到 ~504px，
   要真机或 CDP `Emulation.setDeviceMetricsOverride`）、浅色主题实测、以及**点击类交互**（提交复述、
   改步骤状态、开关抽屉以外的按钮）—— 无头截图点不了按钮，那些只有 API 层证据。

3. **`theme.css` 删掉的旧色值块未进 `data/_backup/`**、未写 `content_audit`：它删的是样式不是资料层内容（`content_audit` 的口径是「改 data/ 下的内容」），但严格讲这也是一次「改前应留备份」的操作，**登记为流程瑕疵**。
4. **`启动.bat` GBK 乱码与 `启动.bat.bak-utf8-broken`**：只登记，未处理（UX-07-06）。

→ 因此本轮在 `metrics.md` 里**不报任何截图类、不报任何运行类度量**，只报文本可核实的计数。
> **（2026-10-07 更正）** 这句话已经作废：三条自检真跑过、16 张截图产出过，`metrics.md` 现在**照实**报运行类与截图类度量（含首跑的失败数 —— 那是「改前确实错过」的凭证）。

---

## 8. 反例攻击（针对本轮改动，不是针对人）

| 攻击 | 结果 |
|---|---|
| 「你说 components.css 没有裸色值，那 `.mask` 的遮罩哪来的？」 | 已改；`components.css` 现在是 `background: var(--scrim)`，`--scrim` 在 tokens.css 深浅两套里各有值（`rgba(0,0,0,.55)` / `rgba(17,19,22,.45)`）。**这条攻击成立过**（改之前确实是 `rgba(0,0,0,.55)`，而文件头注释还自称不出现字面色值），本轮修的就是它。 |
| 「把 theme.css 的定义删了，页面会不会变回浏览器默认色？」 | 不会：tokens.css 在 index.html 里先加载，`:root` 上的 ①②层定义在 theme.css 的规则之前就已生效；theme.css 只负责重置与骨架。**已在真浏览器里确认（深色）**：16 张截图里没有任何一处退回浏览器默认色（按钮、卡片、导航、徽章全部有样式）。**浅色主题仍未实测**。 |
| 「你说『接口总数不增加』，可是 40 变成 42 了」 | **成立**。原话按上下文读是「不为卡墙增加」，卡墙确实没加；但复述闭环加了 2 条。账目在 §3.1，不挑好看的数字报。 |
| 「你前面写的基线 42 是哪来的？」 | **是我把 `升级描述.md` §1.3 的自报数当成了开工前基线**，而那份自报数是复述代码写完之后才实测的、已经把两条 learn 接口算进去了。**真基线是 40**，现在 42。更正过程与教训见 §3.1 的更正记录。 |
| 「你没有跑过一次，凭什么说复述评分能用？」 | ~~**不能说它能用。**~~ **2026-10-07 已真跑**：`test_learn.py` 106 通过 / 0 失败（3 个好答案判「已掌握」、敷衍与三类作弊都被拦、只有迁移不过的答案写「未掌握」+ 给下一次复习问题），`smoke_api.py` 另有端到端提交断言。**首跑是 91/14**，逐条核对后确认**既有代码错也有用例错**（阈值要求默写、用例用词不命中自己的池子）—— 这正是「跑一遍才知道」的证据。**仍然没做的**：复述**提交后**的页面渲染截图（无头不点按钮）。 |
| 「`ELEM_BY_Q` 是手写的下标映射，卡片一改就错位」 | 成立，已加机器断言：`smoke_api.py` 把 `CORE`/`ELEM_BY_Q` 当数据读，逐卡检查下标不越界、四问齐全、每问**至少 1 条**（**真跑之后从「≥2 条」改成「≥1 条 + 打印零容错问次」** —— 实测 t15.q3 / t16.q3 / t17.q3 / t18.q4 就是只有 1 条，而「只有 1 条」是**设计选择**不是 bug，硬要求 ≥2 会逼着往池子里塞凑数要素），并**要求池子里指向的每条要素都真的属于该问**。**但「语义对得上」这条机器断言管不了** —— 改卡片的人必须重读这张表。 |
| 「`ELEM_BY_Q` 的池子会不会混进一条『学生根本不会在这里写』的要素，让某项永远拿不到分？」 | **成立过，而且是本轮查出来的真 bug**（t18 的 q4 池里有下标 2 那条物理事实）。空池有 `if not pool: pool = elements` 兜底，**「非空但不可达」没有任何兜底也不会报错**。修法是改池子 + 在表前立「要素必须正面回答这一问、而且得是学生讲自己那摊事时会写的话」两条规矩（§4.1）。机器断言能挡「不属于该问」，但**挡不住「属于该问却不可达」** —— 这一类只能靠人演算或真跑用例。 |
| 「复述记录会不会被当成『资料』提交进 Git？」 | 不会：`learn_recite` 在 `dic.db` 里（记录层，`.gitignore` 已排除 `dic.db*`），`data/*.json` 一个字没动。这是 §2.1 硬规矩。 |
| 「宽屏折叠 + ≤880px 顶排 + ≤700px 抽屉，三段状态会不会打架？」 | 已逐段核对：折叠态只在 `min-width: 881px` 生效，880px 以下的顶排不受它影响；700px 抽屉用 `transform` 移出视口，与顶排规则不共存。**并且已截图验证交界处**：`总览-880.png`（顶排 + 组名可辨）、`总览-700.png`（顶排 → 抽屉收起）、`总览-700-抽屉展开（真点击）.png`（真点 `#nav-btn`，`shell nav-open`）、`流程-1081-左右并排.png` / `流程-1080-落回上下.png`（分栏交界）。**顺带发现**：≤880 档原先把分组名整条 `display:none`，导致 A/B/C 三组看着完全一样 —— 已修（见 `acceptance-11-16.md` §17 ③）。 |
| 「`PROJECT_STATE.md` 会过期，第二周就没人维护」 | 成立且无法靠文档解决。缓解：模板头注写明「接手轮先读这一份」，并在 `agent小组-体验反馈迭代.md` 的每轮交付物清单里加了它（不写就算这轮没交付）。 |
