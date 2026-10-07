# DIC 课设工作台 · 迭代报告（迭代01 → 18）

> 汇总 01–17 各轮 `PROJECT_STATE + verify + metrics`。数字全部取自仓库文件，来源逐条标注；查不到的写「未见记录」。
> 命令以仓库实际脚本为准（`scripts/` 实测列表，无 `check_formulas.py`，实为 `check_formulas.js`）。

## 1. 总览表

| 轮次 | 主题 | 一句话结论 | 证据位置（相对路径） |
|---|---|---|---|
| 01 | 首轮体验与三个死接口 | 3 个死接口接上前端；上传卡点 1→0、`#pipeline` 动作 0→20、newbie 卡住 6→3 | `out/迭代01-首轮体验与三个死接口/verify.md`、`metrics.md` |
| 02 | 三部分信息架构重构 | `pipeline.json` 拆成 a/b/c+course.json，架构=总览+三部分×三视图 | `out/迭代02-三部分信息架构重构/PROJECT_STATE.md`（本目录仅截图，结论为追认） |
| 03 | 公式渲染 | 自研 `latex.js`，`check_formulas.js` 23 条全过 | `out/迭代03-公式渲染/PROJECT_STATE.md`（过程文档缺，追认） |
| 04 | 费曼卡基础层 | 名词卡五段费曼结构，卡量 14→23 | `out/迭代04-费曼卡基础层/PROJECT_STATE.md`（过程文档缺，追认） |
| 05 | 扩员与精简 | 6 画像跑全环，删「采集登记」死链路等 R1–R8，修 3 处内容硬伤 | `out/迭代05-扩员与精简/PROJECT_STATE.md`（无 verify/metrics） |
| 06 | 老师角色 | 加老师五区；接口断言 27/27；`#teacher` 15+ 动作 | `out/迭代06-老师角色/verify.md`、`metrics.md` |
| 07 | 交接协议与视觉令牌 | 数值收敛到 `tokens.css`；离线复述评分引擎 542 行。**首跑不绿**（smoke FAIL 4 / learn 失败 14） | `out/迭代07-交接协议与视觉令牌/metrics.md` |
| 08 | 自检失败项修复 | 三条自检真跑通过：smoke 58/0、learn 106/0、formulas 23/0 | `out/迭代08-自检失败项修复/PROJECT_STATE.md` |
| 09 | 多端入口与下一步口径 | 端口报真值、`next_step` 按声明顺序、≤700 热区 44px；760/880 残留 | `out/迭代09-多端入口与下一步口径/verify.md` |
| 10 | 资料入口与教学动画 | 新增 `#docs` 只读页 + 2 个离线 Canvas 动画；6 档 `docOver` 全 0 | `out/迭代10-资料入口与教学动画/verify.md`、`metrics.md` |
| 11 | 讲义配图 | 抽 29 张配图 + `#figures` 放大层 + 名词卡挂 17 张 | `out/迭代11-讲义配图/verify.md` |
| 12 | 公式排版 | 分式错位 25.3→1.4px；docx 346 公式全转出 | `out/迭代12-公式排版/verify.md` |
| 13 | 校园网分享 | 推荐地址排第一 + 虚拟网卡标记；多网卡仅逻辑断言 | `out/迭代13-校园网分享/verify.md` |
| 14 | 侧栏滚动 | 侧栏 `overflow-y:auto`；sync/teacher 命中测试通过 | `out/迭代14-侧栏滚动/verify.md` |
| 15 | 反馈闭环（P1） | 新增本机反馈渠道（接口 46、表 13、schema 5）；**真人反馈仍缺** | `out/迭代15-反馈闭环/verify.md` |
| 16 | 布局几何回归（P2） | 高度断点+命中+公式几何成机器闸；改后 10/10 | `out/迭代16-布局几何回归/verify.md` |
| 17 | 质量可量化（P3 · 只测） | 失败提示两段式 smoke **72/0**、首屏预算 DCL 213ms、真实讲义召回 **10/10**（噪声 **81%**） | `out/迭代17-质量可量化/PROJECT_STATE.md`、`evidence/召回率-真实讲义.txt` |
| 18 | 迭代报告（P4） | 本页：汇总 01→17，出「3 条事件消除率 / 有无回归 / 真人输入占比」 | `out/迭代18-迭代报告/REPORT.md` |
| 19 | 抽取降噪（P3 · 收口） | 噪声 **81% → 44%**、句子碎片 **0**；召回 **14/14**（4 个误杀标题修回）；无真术语误伤 | `out/迭代19-抽取降噪/PROJECT_STATE.md`、`evidence/对照-降噪前后.md` |

## 2. P1–P4 专项

| 阶段 | 做了什么 | 数是多少 | 证据在哪 |
|---|---|---|---|
| **P1** 反馈闭环（迭代15） | 侧栏 `✎`→本机 `dic.db`→一键导出 NDJSON，与事件格式逐字段对齐 | 接口 40→**46**、业务表 12→**13**、`schema_version` 4→**5**；3 条样例反馈；反例 400/400/404 都拦住 | `out/迭代15-反馈闭环/verify.md` §1–§3 |
| **P2** 布局几何回归（迭代16） | 断点回归补按高度 629/768/900 + `elementFromPoint` 命中 + 公式几何断言 + 改前/改后差异表 | 改后 **10/10**；负对照：侧栏不可达 **6/4/1 → 0/0/0**、分式最大偏移 **25.3→1.9px** | `out/迭代16-布局几何回归/verify.md` §1–§2 |
| **P3** 质量可量化（迭代17 测 → **迭代19 修**） | ①讲义抽取召回率与噪声 ②首屏耗时预算（影子库夹具）③失败提示两段式 | 失败提示 smoke **72/0**、`_err`≥30 处、裸 `raise HTTPException` **0** 处；`#docs` 346 公式夹具 **DCL 213ms / load 219ms**（上限 1500/3000）；`/api/health` 报 `latency_ms`<500ms；真实讲义（48414 字/15 段）**召回 14/14 = 100%**、噪声 **81% → 44%**、**句子碎片 0** | `out/迭代17-质量可量化/PROJECT_STATE.md`、`out/迭代19-抽取降噪/verify.md` |
| **P4** 迭代报告（迭代18） | 把各轮 `PROJECT_STATE+verify+metrics` 汇总成一页 | 本页 | `out/迭代18-迭代报告/REPORT.md` |

## 3. 三条事件消除率（迭代01「三个死接口」）

三条入选事件 = 用户早期提的 3 个体验/死接口问题（`events.json` `summary.selected_this_round=3`）：

| 事件 | 现象 | 判定 | 依据 |
|---|---|---|---|
| UX-S-02 / UX-N-03 | `#upload` 参数引用无来源、`/api/params-refs` 不存在 | ✅ 消除 | `verify.md` ①三条验收全过 |
| UX-S-05 / UX-N-06 | `#sync` 整页零按钮、`POST /api/sync` 是死接口 | ✅ 消除 | `verify.md` ②；`metrics.md` `#sync` 0→1 |
| UX-S-03 | `#pipeline` 步骤状态改不了、`POST /api/steps/{sid}` 是死接口 | ✅ 消除 | `verify.md` ③；`metrics.md` `#pipeline` 0→20 |

**消除 3 条 / 共 3 条 = 消除率 100%**。
判定依据：`out/迭代01-首轮体验与三个死接口/verify.md`「结论」段（3 条入选 + 1 条顺手修全部通过独立重跑与反例攻击）+ `metrics.md`「卡住点按 persona 分开看」表（三条均标「已消除」）。

## 4. 有无回归：**无回归**

| 检查项 | 数 | 来源 |
|---|---|---|
| 端到端自检 smoke | **72 / 0**（迭代17；09–16 轮为 58/0） | `out/迭代17-质量可量化/PROJECT_STATE.md` §4 |
| 复述评分单测 learn | **106 / 0**（退出码 0） | `out/迭代07-…/metrics.md`、`out/迭代08-…/PROJECT_STATE.md` §4.2 |
| 公式断言 formulas | **23 / 0**（退出码 0） | 同上 |
| 布局几何（迭代16） | 改后 **10/10**；负对照真复现历史缺陷 | `out/迭代16-布局几何回归/verify.md` §1–§2 |
| 断点横向溢出 `docOver` | 1440/1080/880/760/700/390 **全为 0**（迭代16 记 -10） | `out/迭代10-…/verify.md` §1③、`out/迭代16-…/verify.md` §1 |
| 外部请求（红线） | 各轮均 **非本机请求 0** | `out/迭代09/10/11/13/14-…/verify.md` |

**结论：无回归** —— 跨轮改动未把既有自检弄红（58→72 是新增失败路径断言所致，非既有项变红）；迭代16 用改前版本作负对照，脚本在旧代码上确实报红（6/4/1、25.3px），说明闸是活的。
**迭代18 独立复跑确认**（另起进程重跑一遍，非转抄）：smoke **72/0**、`test_learn.py` **106/0**、`check_formulas.js` **23/0**，均退出码 0。

## 5. 真人输入占比：**未达标**

| 项 | 数 | 来源 |
|---|---|---|
| P1 要求 | ≥10 条真人反馈（其中 ≥3 条未预见） | `out/迭代15-反馈闭环/verify.md` §4 |
| 真 `dic.db` 里的反馈 | **0 条** —— 老库停在 `schema_version=4`，**`feedback` 表还没建**（跑一次 `启动.bat` 才建） | 本轮实测：`sqlite3 dic.db` → `feedback in db: False`、`app_meta.schema_version=4` |
| 迭代15 验渠道时用的样例 | **4 条，且全是实现员写的样例**（活在当时的影子库里，**不在真库**） | `out/迭代15-…/verify.md` §1–§2、`PROJECT_STATE.md` §4 |
| 真人反馈 | **0 条** | 同上 |
| 占比 / 缺口 | **未达标，欠 ≥10 条**（渠道代码已就绪，但真库还没建表 → 需先跑 `启动.bat`，再让你和同学在真机提） | 本轮实测 + `out/迭代15/16/17-…/PROJECT_STATE.md` §4 |

## 6. 未完成项清单

- ~~P3-1 抽取噪声 81% 待收敛~~ → **迭代19 已收口**：噪声 **81% → 44%**、句子碎片 **0**、召回 **14/14**（4 个误杀标题修回），删掉的 33 条候选逐条核对全是碎片、**无误伤真术语**。**残留 44% 是"待审名词短语"**（景深 / 极点 / 视野 / 重投影误差…都是真术语，只是没写成节标题）—— 要不要连它们也压掉需你定，压掉就得放弃"从正文里捞真术语"。来源：`out/迭代19-抽取降噪/verify.md` §2、§6。
- **P3-1 的输入不在仓库**：讲义原件是 `d:\1119106656\文件\机器视觉-讲义01-重排版-加图注-代码对照版.docx`（仓库外），复跑需该文件；证据已落 `out/迭代19-抽取降噪/evidence/after-recall.json`。来源：`evidence/召回率-真实讲义.txt` 第 1 行。
- **P1 真人验收欠 ≥10 条真人反馈**（其中 ≥3 条未预见）。来源：`out/迭代15/16/17` PROJECT_STATE §4。
- **迭代12/13 欠的「拿老师下一份带公式讲义真走一遍」**（本轮只验过同一套排版的 1 份 docx）。来源：`out/迭代12-…/PROJECT_STATE.md` §5、`out/迭代13-…/PROJECT_STATE.md` §5。
- **迭代13 欠的「真·多网卡环境」**：只有逻辑断言，未在真有 VMware/热点的机器端到端跑；非 Windows 降级分支未实机验证。来源：`out/迭代13-…/verify.md` §5。
- **迭代16 未覆盖**：真机滚轮/触屏拖拽、浅色主题滚动条、≤880/≤700 侧栏命中口径。来源：`out/迭代16-…/verify.md` §4。
- **迭代09/10 遗留 760/880 触控热区（28px 高）**：`verify.md` 记为「残留待下轮」，**未见后续轮次闭环记录**。来源：`out/迭代09-…/verify.md` §4–§5、`out/迭代10-…/PROJECT_STATE.md` §4。

## 7. 复跑命令

```bat
cd "D:\deepseek harness\DIC课设工作台"
.\.venv\Scripts\python.exe scripts\smoke_api.py             :: 端到端（迭代17：72/0）
.\.venv\Scripts\python.exe scripts\test_learn.py            :: 评分单测（期望 106/0，退出码 0）
node scripts\check_formulas.js                              :: 23 条公式（期望全过）
.\.venv\Scripts\python.exe scripts\perf_check.py            :: 首屏耗时预算（迭代17 新增）
.\.venv\Scripts\python.exe scripts\check_teacher_recall.py  :: 讲义抽取召回率（需讲义，P3-1）
.\.venv\Scripts\python.exe scripts\layout_regression.py     :: 布局几何回归（迭代16 新增）
```
（脚本存在性核实：`scripts/smoke_api.py`、`test_learn.py`、`check_formulas.js`、`perf_check.py`、`check_teacher_recall.py`、`layout_regression.py`、`check_teacher.py`、`extract_figures.py`、`shot_ui.py`、`cdp.js` 均在仓库；**无** `check_formulas.py`。）
