# PROJECT_STATE · 迭代07-交接协议与视觉令牌

> 交接载体（升级描述 §3.2）。**接手轮先读这一份**，再去读本轮其余文件。
> 只写五件事 + 一张「已否决」表；一屏以内。不写流水账、不写过程、不写感想。

- 轮次：迭代07-交接协议与视觉令牌
- 角色：主持人（自任）+ 实现员 + 验证员同人分阶段
- 日期：2026-10-07
- 上一轮：`out/迭代06-老师角色`

## 1. 目标

按 `升级描述.md` §7 的顺序做**四块**：**3.2** 迭代交接变成有载体的动作（每轮一份 PROJECT_STATE.md）、**3.3** 视觉数值收敛到唯一来源（tokens.css）、**3.4** 多端容器（可折叠侧栏 / >1080px 分栏 / 实时卡墙）、**3.1** 教学闭环（名词卡复述区 + 完全离线的四项评分）。四块合起来对应验收 11–16。

## 2. 有效决定（仍然生效的，带理由）

| 决定 | 理由（为什么不是别的做法） |
|---|---|
| 视觉基准选 **Linear**，只取语言不取资产 | 它是「开发者工具/工程文档」的克制语言，正是 `设计描述.md` §2.5 口头约定（Vercel Geist / shadcn zinc）的数值化版本；IBM Carbon 方角过重、Stripe 偏营销、ClickHouse/Supabase 强调色与青柠撞车 |
| **强调色沿用青柠** `#C6FF3D` / 浅色 `#5B8C00` | §2.5 已规定「全局只放一个亮色，只出现在 5 个地方」；换强调色会连带推翻那 5 处授权，收益为零 |
| tokens.css 分 **6 层**（色阶→语义→字阶→尺寸→动效→断点登记） | 语义层只有 13 个名字，改一处要自己配新色值，配出来就在体系外；有灰阶梯子才能回答「下一个灰阶取多少」 |
| 语义层的**老名字全部保留**，只把值收进来 | 20 个名字被两个 CSS 文件引用 78 处；重命名会制造纯噪音的大 diff，收益只是名字更好看 |
| `1px solid` 描边**不**换成 `var(--bw-1)` | `--bw-1` 是「参与布局计算的线宽」，边框 `1px` 是渲染指令；替换会制造连带副作用（改线宽会动所有描边） |
| 4 个断点（1080/880/760/700）**只登记在注释里**，不进变量 | CSS 媒体查询读不了自定义属性；新增响应式行为一律并入既有档（1081/881 是同一档的另一侧），**不另开第 5 个数值** |
| 侧栏折叠状态放 `localStorage`，**不**写库 | 它是本机偏好，同一台机器上换个人用会互相打架；写库还违反「记录层只放课设记录」的边界 |
| 卡墙用**一个**只读聚合接口，前端不自己数 bootstrap 的原始行 | 前端重数一遍 `step_progress` 覆盖 / `lab.status` 取舍 / `conflict` 未决判断，口径必然漂移 |
| 复述评分**完全离线、只有标准库 `re`** | 升级描述 §2 硬锁「不做联网 AI 生成」+ §3.1「复述评分必须是离线规则，不许调模型」；承接 UX-06 决策①「引擎是规则的搬运」 |
| 准确性**分问判定**（`ELEM_BY_Q`），不是全要素一个池子 | 不分问的话「什么时候失败」只要泛泛提术语就能命中「四段搬运链条」，等于没考边界条件 |
| 术语按**四类**算（名/英文/符号/代码），每类中一个即过 | 一张卡带五六个符号，逐个计会逼学生堆符号凑命中率 —— 那正是要挡的「术语堆砌」 |
| 公式符号**只收多字符**（`f_x`/`k1`/`\theta`） | 单字母（x、u）在中文句子里会偶然命中，拿它打分会奖励「碰巧写了这个字」 |
| 四项全过 + 无硬闸才写 `mastered=1` | `aisland-teach` 明令：只有拿到**可复现的理解证据**才算掌握；「答对一次选择题」是它点名要挡的假信号 |
| 复述记录进 `dic.db` 的 `learn_recite` 表，**不**进 `data/*.json` | 复述是**记录**不是**资料**（§2.1 硬规矩）：不可再生、不进 Git |
| 不新开 `/learn` 页面 | 会把「读卡 → 复述」拆成两个页面；承接 UX-06 决策③「学生侧不加页面」 |
| PROJECT_STATE.md **只记五件事** + 必填「已否决的方案」表 | 多写的没人维护，第二周就变成过期文档；而「已否决的理由」是项目级约束，不写下来下一个人会重提并可能做进去 |
| 缺过程文档的三轮（02/03/04）**不补写**，只写「缺」 | 事后补写等于伪造历史；缺就明写缺 |

## 3. 关键文件（接手要改的入口）

| 文件 | 本轮动了什么 |
|---|---|
| `app/static/css/tokens.css` | **新增**：唯一数值来源，6 层结构；语义层加 `--nav-w-fold: 60px`、`--dock-w: 300px` |
| `app/static/css/theme.css` | 删两套色值块与令牌定义，只留重置/骨架/响应式且全部改引用；新增 `min-width:881px` 折叠态与 `max-width:700px` 抽屉态。**真跑后补**：`≤880px` 里 `.nav-group-t` 由 `display:none`（会导致 A/B/C 三组看着一模一样）改成带省略号的窄标签，`≤700px` 抽屉里显示全名 |
| `app/static/css/components.css` | 全文件换变量；遮罩 → `var(--scrim)`；新增 `.split/.dock`（`min-width:1081px` 分栏）与整套复述区样式；补 `.empty.sm`。**真跑后补**：`.feyn`(`:248`) 与 `.recite-q`(`:398`) 的列定义 `var(--w-lab) 1fr` → `minmax(var(--w-lab), max-content) 1fr`（修 4 字标签换行） |
| `app/static/js/{data,app}.js` | `API.learn`/`API.overview`；`renderDock`/`renderOverviewStatus`/`renderRecite*`/侧栏开合。**真跑后补**：`app.js` 的 `renderDock()` 里补 `const mine = (OV.reviews || []).filter(r => (r.part || '') === part);` —— 原来那个位置用了**未声明的 `mine`**，每次启动必抛并憋死三条接口请求 |
| `app/static/index.html` | 第 8 行插入 tokens.css（排在 theme.css 之前）；`#nav-btn`/`#nav-scrim`/`#ov-status`/`.terms-bar`/`.split`/`#rc-list` |
| `app/learn.py` | **新增**（542 行）：离线评分引擎（准确性/结构/术语/迁移 + 三道硬闸）；**后修**：`ELEM_BY_Q["t18"]["q4"]` 去掉一条不可达要素（`[2,3]` → `[3]`）并在表前立「进池子两条规矩」 |
| `app/db.py` | 新增 `learn_recite` 表，`schema_version` 3 → 4 |
| `app/server.py` | 新增 `POST /api/learn/recite`、`GET /api/learn/records`（`/api/overview` 是复用基线里的）；**后修**：`api_overview` 的 `steps_done` 原写成「资料里 done 的 + 库里 done 的」＝**同一批步骤数两遍**，改成与 `/api/bootstrap` 一样的「`step_progress` 覆盖快照」口径。**真跑后补**：`GET /favicon.ico` 原来返回 `JSONResponse({}, status_code=204)` —— 204 不许带 body → 每次开页面留一条假 500 栈；改成 `Response(status_code=204)`，并把 `Response` 加进顶层 `from fastapi.responses import …`（dossier 路由里原本是函数内局部 import） |
| `scripts/test_learn.py` | **新增**（约 300 行）评分单测；**2026-10-07 真跑：106 通过 / 0 失败（exit 0）**（首跑 91/14）。共修四处用例缺陷 + 一处判据：好答案必须分点、好/作弊答案撞 `copied` 阈值、原「不提自己的任务」用例其实撞的是 `all_same`（现拆成 `CASE_NO_TRANSFER_T18`）、`作弊-堆术语` 用例自己写了分点导致结构分不为 0.5（现改成四问单行无分点）、池子断言 `≥2` → `≥1` + 打印零容错问次 |
| `scripts/smoke_api.py` | **新增**（约 520 行）端到端自检（起真服务打真请求）；**2026-10-07 真跑：PASS 58 / FAIL 0（exit 0）**（首跑 FAIL 4）。加 `_learn_element_pools_from_src()`（把 `learn.py` 的 `CORE`/`ELEM_BY_Q` 当数据读，查下标、每问 ≥1 条、所属问正确）、`/api/overview` 的契约与行为断言（含「`POST /api/steps/a1` 改 done 后 done+1 且 doing−1」）与一条「复述记录行与 POST 返回同形」断言（`verify.md` §4.2）；真跑后又补 `/favicon.ico` 应 204 且不带 body、`/api/export/dossier` 应返回真 zip（PK 开头）两条，并把三处**误报**改准（`import re` 漏导入、黑名单子串匹配误伤 docstring、`CREATE TABLE` 用 `count` 把注释也数进去） |
| `scripts/shot_ui.py` | **新增**（约 190 行，纯标准库）：无头 Edge 截图。自探测 Edge（`C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`）、自检 8770 上有没有服务（没有就自己起、跑完关掉）、按宽度逐张截 PNG；`--pages/--widths/--out/--port/--no-start`。**注意**：`--screenshot=` 必须是纯 ASCII 路径 |
| `app/db.py`（`DB_PATH`） | 支持 `DIC_DB_PATH` 环境变量覆盖，好让自检不污染真 `dic.db` |
| `out/_模板/PROJECT_STATE.md` + `out/迭代00…07/PROJECT_STATE.md` | 模板 + 回填 8 份 |

## 4. 真实进度（做到了哪一步，含没做完的）

**已完成（静态可核实）**：四块代码全部落盘；`grep '^  --[a-z0-9-]+:'` 只在 tokens.css 命中；components.css 裸色值 **0**；无 `@font-face`/CDN/`@import`；断点**数值**仍为 4 个；9 份 PROJECT_STATE.md 全部落盘；接口 **40 → 42**（+2，账目见 `design.md` 第四节与 `verify.md` §3.1 的更正记录 —— 本节初稿误记为「42 → 44」）。
**已修的五处真 bug（靠逐条演算 + 逐行读代码发现，不是跑出来的）**：① `ELEM_BY_Q["t18"]["q4"]` 里混进一条**不可达要素**（学生答「怎样迁移」时不会复述那条物理事实）→ 纠正为「这一问学生真会写出来的那一条」，并立下池子的两条进门规矩；② `/api/overview` 的 `steps_done` 把 done **数了两遍**，与 `/api/bootstrap` 口径不一致（总览卡墙和流程页会显示两个进度数，改掉资料里的 done 数字也不减）→ 改成与 bootstrap 同一口径的**覆盖**式合并；③ 接口账目算错（把 `升级描述.md` §1.3 自报的 42 当成开工前基线，写成了「42 → 44」）→ 真账 **40 → 42**；④ 总览卡墙的 `#ov-status2` 是运行时自造的，而清除代码 `$('#ov-status2').remove()` 只删第一个（`$` = `querySelector`），boot 时这段函数被调两次 → 会在 `#ov-status` 之后留下**两个同 id 的 div**，整排「下一步 / 待验收 / 最近动静」看两遍 → 改成 `document.querySelectorAll('#ov-status2').forEach(el => el.remove())`；⑤ 总览的兜底文案写的是 `class="empty sm"`，而 CSS 里只有**后代**选择器 `.empty .sm` → 匹配不上，一块四个字的大虚线框一直按 `.empty` 的全尺寸渲染 → 在 `components.css` 里补 `.empty.sm { font-size: var(--fs-13); padding: var(--sp-5) var(--sp-4); }`（两种写法并存，`empty big/box` 全库未用过，不串样式）。五处修法、静态一致性核对表（146 处 id / CSS 类 / 令牌字面色值 / `/api/overview` 字段同形）与「为什么机器断言只能挡住其中一部分」写在 `verify.md` §3.1 / §4.1 / §4.3 / §4.3b / §4.4 / §8。
**未闭环（不许算完成）—— 2026-10-07 更新：前两条已闭环，后两条仍在**：
1. ~~**一行代码都没真跑过**~~ → **已闭环**：`scripts/smoke_api.py` **PASS 58 / FAIL 0（exit 0）**、`scripts/test_learn.py` **106 通过 / 0 失败（exit 0）**、`scripts/check_formulas.js` **23/23（exit 0）**。首跑并不绿（FAIL 4 / 失败 14），逐条核对后既有代码错也有用例错，完整输出在 `out/迭代08-自检失败项修复/evidence/`。
2. ~~**真浏览器回归与新旧截图对照全缺**~~ → **大部分闭环**：新增 `scripts/shot_ui.py`（自探测 Edge、自起/自停服务），截 **16 张**，4 档断点 + 交界处 + 抽屉真点击 + 两档溢出测量 + 修前修后对照，结论见 `evidence/断点回归.md`。**仍缺**：真 390 CSS 像素宽（无头 Edge 把布局宽钳到 ~504px）、浅色主题实测、以及**点击类交互**（提交复述 / 改步骤状态）—— 无头截图点不了按钮，那些只有 API 层证据。
3. `theme.css` 删掉的旧色值块未进 `data/_backup/`、未写 `content_audit`（删的是样式不是资料）。
4. `启动.bat` GBK 乱码 / `启动.bat.bak-utf8-broken`：只登记，未处理。

**真跑之后又抓出来的 4 个 bug（静态读代码永远看不出来，已修）**：⑥ `app/static/js/app.js` 的 `renderDock()` 用了**未声明的 `mine`** → 每次启动必抛，且它把 `loadOverview()`/`loadRecite()`/`loadParamRefs()` 三条请求**全憋死**（服务端日志实证：13 次页面加载里 `/api/overview` 只有 1 条，还是手工请求的；修后 13 次加载 = 三条接口各 13 条）；⑦ `GET /favicon.ico` 返回 `JSONResponse({}, status_code=204)` —— **204 不许带 body** → 每次开页面在服务端留一条假 500 栈；⑧ `theme.css` 在 `≤880px` 把导航分组名 `.nav-group-t` 设为 `display:none`，而 A/B/C 三组的项**同名** → 顶部三串一模一样的标签；⑨ `--w-lab: 92px` 定宽不够（92 − 内边距 32 − 序号 18 − 间隙 ≈ 36px < 4 字×12px ≈ 48px）→「代码落点」在 ≥701px 被拆两行（即 `设计描述.md` §5 #7，已用 `minmax(var(--w-lab), max-content) 1fr` 修掉，修前修后都有图）。**教训**：被 catch 吞掉的前端异常、协议层假错误、像素算术问题，只有「真起服务 + 真开浏览器 + 核对接口调用次数」才照得出来。

## 5. 下一步（接手轮的第一件事）

> **2026-10-07 更新：本节原来的「三步欠账」已经做完，原始命令保留以便复跑。**
> 补证据**不需要**「工作台终端窗」这条绕路：`pwsh` 在运行时策略变成 `danger-full-access` 后恢复正常，
> 外部会话的 Bash + 项目自带 `.venv` 也一直可用。三条命令在本机**全部跑通**（三个 exit 0）：

```bat
cd "D:\deepseek harness\DIC课设工作台"
.\.venv\Scripts\python.exe scripts\smoke_api.py     :: 端到端：起临时服务 + 全断言（期望 PASS 全过 / FAIL 0）
.\.venv\Scripts\python.exe scripts\test_learn.py    :: 评分纯函数单测（期望退出码 0）
node scripts\check_formulas.js                      :: 23 条公式（期望全过）
```
（`node` 走 `& "C:\Users\admin\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe" scripts\check_formulas.js`；
**不要**把 node.exe 当脚本喂给 `python.exe`，会报 `SyntaxError: source code cannot contain null bytes`。
输出用 `2>&1 | Out-File -Encoding utf8 <文件>` 落盘再读 —— 控制台会乱码，文件不会。
`evidence\跑自检.bat` 在本机跑不起来（`The syntax of the command is incorrect.`），**直接敲上面三条**。
截图：`& ".\.venv\Scripts\python.exe" scripts\shot_ui.py --out D:\Temp\dic_shots`（自探测 Edge、自起/自停 8770；
`--screenshot=` 必须是纯 ASCII 路径。）
可视化入口见 `DIC课设工作台\工作台-自检与执行中心.html`：三条命令可一键复制，第二个板块的「本页实时自检」会真打 8770。）
**这一轮真正剩下的（按优先级）**：
1. **浅色主题实测**与**点击类交互**（提交复述 / 改步骤状态 / 下载导出包）—— 无头截图点不了按钮，要手动或走 CDP。
2. **真 390 CSS 像素宽**：无头 Edge 把布局宽钳到 ~504px（`--window-size=390` 实际是「504 宽布局裁成 390 的图」，右边看着被切是裁剪伪影）；`--force-device-scale-factor=2` 实测 `clientW=750`，只缩放不改布局。要真机或 CDP `Emulation.setDeviceMetricsOverride`。4 个官方断点都 ≥700，不受影响。
3. `设计描述.md` §5 #7 **已修**（`minmax(var(--w-lab), max-content) 1fr`），但**只在 1080 档截了修前修后**，可补 880/760 两档复核。
4. 旧文档过时处另开一轮（`升级描述.md` §6 第 5 条）。
5. 两处流程瑕疵：`theme.css` 旧色值块未进 `data/_backup/` + 未写 `content_audit`；`启动.bat` 是 GBK 编码（UX-07-06）。
6. §4.2 那处历史渲染缺口**已修**（后端把 `score_json` 的 `detail` 摊到顶层 + 前端 `scores` 退路 + 复述区顶部显示上一次结论），**但只在 API 层验证过** —— 打开一张「上次答过」的名词卡，确认得分格、最关键缺口、作弊提示三样都在（而不是空框）。

## 已否决的方案（不要再提）

| 方案 | 否决理由 |
|---|---|
| 每轮写一份全局 `PROGRESS.md` 覆盖更新 | 会丢掉「哪一轮做了什么」的归因，历史轮次的 verify 结论失去上下文 |
| 把 PROJECT_STATE 的 5 件事扩成 10 件 | 升级描述 §3.2 明确「只记五件事」；多写的没人维护 |
| 用 `events.json` 兼任交接载体 | 事件是「观察到的摩擦」，不是「有效决定」；混在一起会污染体验环的数据口径 |
| 引 Open Props / Pico 等现成令牌库 | 引入外部依赖，且 `设计描述.md` §1 已否掉构建链与 CDN |
| 直接抄 Linear 的色值 | 违反「只取语言不取资产」；且会同时出现青柠与薰衣草紫两个强调色 |
| 用 `prefers-color-scheme` 替掉 `data-theme` | 会删掉 `#theme-btn`；老师上课要在浅色投影与深色屏幕间手动切 |
| `1px solid` 全换 `var(--bw-1)` | 把渲染指令当布局令牌用，制造连带副作用 |
| 把 4 个断点收成 1 个 | 会改变现有 4 档行为，而验收 15 要求这 4 档**复测通过** |
| 事后补写 迭代02/03/04 的过程文档 | 伪造历史记录 |
| 卡墙每张卡各开一个接口 | 会把接口数从 40 抬到 50+，正面违反验收 16 |
| 把 `升级描述.md` §1.3 自报的「42」当成开工前基线 | 那份自报数是**复述代码写完、两条 learn 接口已在 `app/server.py` 里之后**才实测的，它已经把本轮新增算在内；照抄它就得到「42 → 44」这个错账目。正确读法是先去代码里数一遍：**40 → 42**（`verify.md` §3.1 有完整更正记录，`smoke_api.py` 的断言也一并改正） |
| 前端自己把 `/api/bootstrap` 的原始行数一遍 | 状态口径（覆盖/取舍/未决）会在前端重写一遍并必然漂移 |
| 用容器查询替掉媒体查询做分栏 | 学校机房旧浏览器不可靠；4 档断点是既有约束，换机制等于偷换地基 |
| 复述交给模型评分 | 升级描述 §2 硬锁 + §3.1 明令「必须离线规则，不许调模型」 |
| 用选择题答对当掌握证据 | `aisland-teach` 点名「不把选择题答对一次当长期掌握」 |
| 先夸再指出问题 / 空泛夸奖 | 教学原则要求「先指出最关键一处缺口」；`learn.py` 里连夸奖词都做了断言禁止 |
| 把评分规则藏进正则权重、不写 `ELEM_BY_Q` | 判据不可复查等于不可维护，下轮改卡片没人知道动哪条 |
| 复述记录写进 `data/terms.json` 或独立 JSON | 复述是记录不是资料：不可再生、不进 Git、必须进 `dic.db` |
| 四问全设 `required`、不填不让提交 | 会把「讲不清楚」变成「干脆不交」；缺问本身就是要被指出来的证据 |
| 总览的进度用「资料里 done 的 + 库里 done 的」相加 | 同一个步骤会被数两遍，且与 `/api/bootstrap` 的口径不一致；`step_progress` 是**覆盖**快照不是叠加，已有行为断言锁住（`verify.md` §4.1 bug 2） |
| 把「要素可达性」交给机器断言 | 机器能查「下标是否越界」「要素是否属于该问」，**查不了「学生在这一问里会不会写出这句话」**；t18 的 q4 就是这么错过的，只能靠人演算或真跑用例（`verify.md` §8） |
| 凭读代码去修 `_recite_row` 缺 `checks` 那处渲染缺口 | 一度被否（两个方向都要在真浏览器里看一次才知道哪个对）；**关门之前改判**：先只做「把 `detail` 摊到顶层」这种纯数据补全（不碰渲染结构、老记录也不会崩），前端再加 `scores` 退路 —— 两层都是可静态核对的，且 `smoke_api.py` 有条断言钉住「两种路径同形」。见 `verify.md` §4.2 |
| 顺手把 `--w-lab` 92px 改成 104px 修「代码落点」换行 | ~~无截图就改宽度等于盲改~~ → **2026-10-07 已改，但不是改成 104px**：104 也是**估**的数（可用宽 = 92 − 内边距 32 − 序号 18 − 间隙 ≈ 36px < 4 字×12px ≈ 48px，估法本身偏小，104px 也悬）。改成 `minmax(var(--w-lab), max-content) 1fr` —— 列宽跟着最长标签走，不用再猜数字，`.recite-q` 的长问句一并受益；修前修后都有截图（`evidence/断点截图/名词-1080-*.png`） |
| 把 `#ov-status2` 重复 id 也登记成「下轮再修」 | 重复 id 是 HTML 层面的硬错（总览整排卡看两遍），且修法就是把原来那句注释想干的事写对（`querySelectorAll` 逐个 remove），不动布局/类名/插入位置/数据来源，可静态核对 —— 发现即改比留着等下轮便宜（`verify.md` §4.3） |
