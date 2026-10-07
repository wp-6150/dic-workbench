# Metrics · UX-07

度量口径照 §6（`agent小组-体验反馈迭代.md`），UX-01 基线可比。

**本轮度量口径（2026-10-07 更新）**：`verify.md` §0 原来声明「无浏览器可用，不报截图类度量」—— 该声明已被推翻（执行通道打通），所以**运行类与截图类度量照实报**。为了不把「改前确实错过」这件事抹掉，首跑失败数一并列出。

| 指标 | 变更前 | 变更后（本轮） | 核实命令 |
|---|---|---|---|
| 三条自检的执行结果 | **一次都没跑过** | `smoke_api.py` **PASS 58 / FAIL 0**（exit 0）、`test_learn.py` **106 通过 / 0 失败**（exit 0）、`check_formulas.js` **23 / 23**（exit 0） | `out/迭代08-自检失败项修复/evidence/*.txt` |
| 三条自检的**首跑**结果（留痕） | — | `smoke_api.py` **FAIL 4**、`test_learn.py` **失败 14**、`check_formulas.js` 23/23 | `out/迭代08-自检失败项修复/evidence/自检输出.txt` |
| 断点截图张数 | 0（只有 迭代00–06 的历史基线图） | **16 张**（3 页 × ≥5 档宽度，含抽屉真点击、两档溢出测量、费曼卡修前修后对照） | `glob out/迭代07-…/evidence/断点截图/*.png` |
| 横向溢出（实测） | 未测 | 700px：`clientW=670 scrollW=670`，超界元素 **0**；390px：`clientW=504 scrollW=504`，超界元素 **0** | `evidence/断点截图/测量-*.png` |
| 真跑抓到的 bug（静态看不出来） | — | **4 处**：① `renderDock()` 用未声明变量 `mine` → 每次启动必抛并**憋死三条接口请求**；② `/favicon.ico` 用 `JSONResponse({}, 204)` → 每次开页面留一条假 500 栈；③ ≤880 导航分组名 `display:none` → A/B/C 三组看着一模一样；④ `--w-lab: 92px` 定宽不够 → 「代码落点」被拆两行 | `acceptance-11-16.md` §17 |
| 服务端日志错误数 | 未测 | `LocalProtocolError` **0**、`Traceback` **0**（修复前每次页面加载各 1 条） | `D:\Temp\dic_server.log` 复核 |
| 单次页面加载的三条接口调用数 | 0（前端异常吞掉了） | `/api/overview` **13**、`/api/learn/records` **13**、`/api/params-refs` **13**（13 次加载各一次） | 同上 |

| 指标 | 变更前 | 变更后（本轮） | 核实命令 |
|---|---|---|---|
| 承载视觉数值的文件数 | 2（theme.css 两套色值块 + 各组件字面值） | **1**（tokens.css） | `grep '^  --[a-z0-9-]+:' app/static/css/*.css` → 只命中 tokens.css |
| 语义/数值令牌定义数 | 约 40（散落两处） | **150**（一处，分 6 层） | 同上 |
| `components.css` 裸色值数 | **1**（`:297 rgba(0,0,0,.55)`） | **0** | `grep '#…\|rgba?(\|hsla?(' app/static/css/components.css` |
| `theme.css` 裸色值数 | 2 套色值块（约 40 处）+ 1 句注释 | **0 生效色值**（仅 1 句注释复述 §2.5） | 同上，对 theme.css |
| 外部字体 / CDN / 品牌资产引用数 | 0 | **0** | `grep '@font-face\|fonts.googleapis\|cdn\.\|unpkg\|jsdelivr\|@import' app/static/**` |
| 断点数量 | 4（1080 / 880 / 760 / 700） | **4**（数值未变；新增行为全部并入既有档） | `grep '@media' app/static/css/*.css` |
| 轮次目录带交接文档的比例 | 0 / 8 | **8 / 8 + 1 模板** | `glob out/**/PROJECT_STATE.md` |
| 侧栏折叠能力 | 无（只有固定左栏 / 顶排两态） | **三态**：宽屏图标条（`min-width:881px`）/ 顶排（≤880px）/ 抽屉（≤700px） | `grep -n 'nav-fold\|nav-open' app/static/css/theme.css app/static/js/app.js` |
| >1080px 左右分栏对照 | 无 | **有**（`@media (min-width:1081px)` 下 `.split` 变 grid，右栏常驻对照面板 `--dock-w:300px`；窄屏自动回上下） | `grep -n 'min-width: 1081px' app/static/css/components.css` |
| `#overview` 数据来源接口数 | 0（原本是静态「今日三件事」） | **1**（复用基线里就有的 `GET /api/overview`，只读聚合 7 张既有表） | `grep -rn 'api/overview' app/static/js/` |
| 接口总数 | 40（开工前真基线；`升级描述.md` §1.3 自报的 42 是复述代码写完之后才数的，已含本轮 2 条） | **42**（+`POST /api/learn/recite`、+`GET /api/learn/records`；`/api/overview` 属 40 之内） | `grep -c '^@app\.\(get\|put\|post\|delete\)("/api/' app/server.py` |
| 页面路由数 | 7 | **7**（刻意不加 `/learn`） | `grep -n '@app.get("/' app/server.py` |
| 名词卡的复述环节 | 0 / 23 张卡 | **23 / 23 张卡都有**（读卡即可复述，不分核心卡与普通卡） | `grep -n 'reciteSection' app/static/js/app.js` |
| 离线评分引擎 | 无 | `app/learn.py` **542 行**，只 import `re`；`scripts/test_learn.py` **302 行**断言、`scripts/smoke_api.py` **520 行**端到端（**两者均已真跑通过**，见上表） | `grep -nE '^\s*import ' app/learn.py` |
| 修掉的真 bug（读代码+演算发现） | — | **5 处**：① `ELEM_BY_Q["t18"]["q4"]` 混进不属于该问的要素；② `/api/overview` 的 `steps_done` 把 done 数两遍（现按 `step_progress` 覆盖快照计数，并与 `/api/bootstrap` 同口径）；③ 接口账目把 §1.3 自报的 42 当基线（真账 40 → 42）；④ 总览卡墙 `$('#ov-status2').remove()` 只删第一个 → boot 两次渲染会留下两个同 id 的 div（改 `querySelectorAll`）；⑤ `class="empty sm"` 缺复合选择器 `.empty.sm` → 兜底文案按整块大空框渲染（已补规则） | `read app/learn.py` 的 `ELEM_BY_Q`、`app/server.py` 的 `api_overview`、`grep -c '^@app\.' app/server.py`、`app/static/js/app.js` 的 `renderOverviewStatus`、`app/static/css/components.css:287` |
| 真跑之后**又**修掉的真 bug | — | **4 处**（前端/协议/像素，静态读代码看不出来）：⑥ `renderDock()` 用未声明变量 `mine`；⑦ `/favicon.ico` 的 204 带 body；⑧ ≤880 导航分组名消失；⑨ `--w-lab` 定宽导致 4 字标签换行。**另一处不是 bug 的修正**：术语项阈值 `TERMS_PASS=0.75`（≈要求默写）改成 `TERMS_MIN_CATS=1` | `acceptance-11-16.md` §17；`evidence/断点截图/名词-1080-标签换行（修前）.png` |
| 记录层表数 | 11 | **12**（+`learn_recite`；`schema_version` 3 → 4） | `grep -c 'CREATE TABLE IF NOT EXISTS' app/db.py` → 12 |
| 有新表/新列的既有表 | — | **没有**（`learn_recite` 是新表；`ADDED_COLUMNS` 未动） | `read app/db.py` 的 `ADDED_COLUMNS` 元组 |

### 按 persona 的趋势观察（画像取值照 `agent小组-体验反馈迭代.md` §1.3 的六个：`sprint` / `fragment` / `newbie` / `scholar` / `cross` / `rush`，另加 `teacher`）

- **newbie**：接手成本从「读完 6 轮全部文档」降到「读 1 份 PROJECT_STATE.md」；**流程页右侧对照面板**（§3.4）直接回答「我现在该干什么」——这条是直接收益。
- **scholar**：**直接收益**。读完卡有复述区，四项评分告诉他哪一问没讲清楚，并给下一次复习问题（UX-07-04 落地）。
- **sprint**：**部分收益**。新建实验弹层支持从流程页「就这一步开实验」预填（`设计描述.md` §5 的 #4 问题**部分**解决）；**仍有**「从实验页空态进来还是空表单」的摩擦。UX-07-02 的手机端总览与导航拥挤也已修（侧栏三态）。
- **teacher**：**直接收益**。讲课台「⑥ 复述掌握情况」表能看到每张卡最新一次复述的判定（UX-07-05 落地）。
- **fragment / cross / rush**：**本轮无变化**。碎片时间与跨部分检索的摩擦（例如「手机上能不能一边看卡一边看实验」）只被分栏部分缓解，没有专门设计。
- **使用者（改样式的人）**：改一次主题从「全项目搜色值」变成「改 tokens.css 的 ①②层」。

**本轮没有让任何既有指标变坏**：上传链路未动、教师链路未动（只在讲课台末尾追加一个区块）、4 档断点的**数值**未变、无新增外部依赖、`data/*.json` 一个字没动。原先列的三个运行时风险，**2026-10-07 已闭环两个**：①「theme.css 删定义后页面是否仍取到变量」→ 16 张截图无一处退回浏览器默认色；②「侧栏三态在 880/881、700/701 交界处的真实表现」→ 交界处均已截图（含抽屉真点击）。**仍开着的一个**：③「复述提交后的真实渲染」—— 无头截图不点按钮，只有 API 层证据。另加两条未做到：真 390 CSS 像素宽、浅色主题实测。已列入 `verify.md` §7 与 `PROJECT_STATE.md` 下一步。
