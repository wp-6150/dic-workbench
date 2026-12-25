## Agent skills

### Issue tracker

Issues 与 spec 都是 `.scratch/<feature-slug>/` 下的 markdown 文件 —— 本地 markdown；远端仓库以 `git remote -v` 为准。详见 `docs/agents/issue-tracker.md`。

### Triage labels

沿用五个规范角色的默认字符串；本地 markdown 追踪器里，「标签」就是 issue 文件靠近顶部的一行 `Status:`。详见 `docs/agents/triage-labels.md`。

### Domain docs

单上下文（single-context）：根目录 `GLOSSARY.md`，`docs/adr/` 按需惰性创建。详见 `docs/agents/domain.md`。

## 检查命令

本项目没有 pytest 套件，自检入口是 `scripts/` 下的脚本（用项目自带的虚拟环境跑，Python 3.11.9）。

**收尾只跑一条**：`.venv/Scripts/python.exe scripts/accept.py` —— 它把下面这些检查全跑一遍，
并按人话给出 12 条验收句的判定（讲义每节有正文 / §引用无死链 / 名词卡挂得上节 / 线代 8 篇够厚 / 章节切换与交互图结构 /
前后端语法 / 生成层与手写层一致 / 界面导航与绑定自洽 / 接口形状 / 公式渲染 / 照片与数据能打包导出 / 文档只有一份使用说明）。
任何一条红了退出码就是 1。

**提交前闸门**：`.githooks/pre-commit`（`git config core.hooksPath .githooks` 已配好）会拦三类东西 ——
手写源里超过 20 KB 的单个文本文件、密钥类文件（.env / *.pem / *secret*）、超过 5 MB 的二进制。
闸门管 `app/ scripts/ content/ docs/ .scratch/ 采集台/ 标定/` 七个目录（2026-12-09 补上后两个，此前它们整个漏检）。
已经超标的文件按实际大小登记成棘轮，**只准变小**：`app/db.py`（建表、迁移、`schema_version` 必须同处一文件，`smoke_static` 还直接读它数表数）、`采集台/process_page.html`、`采集台/process_api.py`、`标定/calib_cli.py`。新增文件不得援引这份名单。
明知故犯用 `--no-verify`，并在提交说明里写原因。
**被钩子拒了不要拿 `--no-verify` 蒙过去**：报错里写着这个文件多大，按功能拆成几个文件再提交。

**动手前先搜一遍**：要写新函数、新常量、新校验规则，先在仓库里搜有没有现成的（`grep` 函数名/关键字）。
同一条规矩只许有一个出处 —— 采集台的误差阈值只在 `process_api.DIAG_OVER_PX`，页面图例跟着它走；
起服务/等健康检查只在 `scripts/_browser.ensure_service`，测试脚本不许再抄一遍。

**代码已按职责拆开（2026-12-02），改之前先确认落点**

- 后端接口在 `app/api_*.py`（每个末尾一个 `register(app)`，由 `app/server.py` 按序调一次），共享工具与常量在 `app/common.py`
- 前端 `index.html` 的标签顺序就是加载顺序：CSS 层叠、JS 普通脚本靠先后建全局名 —— 换序会白屏，新文件要插在依赖它之前；检查脚本的主入口只留 `main()`，规则在同目录的 `layout_*` / `labs_*` 里

**手写层 / 生成层（改 `content/**` 或 `data/*.json` 后必跑）**

- 手写层格式闸：`.venv/Scripts/python.exe scripts/check_content.py` —— frontmatter 解析失败会大声报错（不静默返回空）、`定义`/`通俗化解释` 非空、每张卡的 `section` 能挂到 `data/guide.json` 的小节上、讲义里每个 `图N.M` 都能在 `figures.json` 里找到
- 重建生成层：`build_terms.py`（→ `terms.json`）、`build_handout_content.py`（→ `handout.json` + `guide.json` + `algebra.json`）、`build_code_refs.py`（→ `code_refs.json`）；加 `--check` 只校验不写盘
- 公式渲染：`node scripts/check_formulas.js`（同时盯残留 `\` 与残留 `$`）、`node scripts/check_md_math.js`（讲义 markdown 的公式片段）

**引擎 / 前端（改抽取器、评分器或 `app/static/**` 后必跑）**

- 角点识别核心：`.venv/Scripts/python.exe scripts/test_corner.py`（合成棋盘格，不启服务）
- 挠度对比核心（实验五）：`.venv/Scripts/python.exe scripts/test_bridge.py`（合成双目 + 3 mm 棋盘格，不启服务；验相机挠度回到真值、差值与相对误差、Excel 导出）
- 语法：`.venv/Scripts/python.exe -m py_compile app/*.py scripts/*.py`、`node --check app/static/js/*.js`

**需要真浏览器（本机 Edge + `scripts/cdp.js`）**：`layout_regression.py`（布局回归）、`perf_check.py`（首屏耗时预算）、`shot_ui.py`（截图）。这几条要先手动起服务与无头浏览器，跑法见各自 docstring。

例外（**会自己拉起服务和浏览器，跑完关掉，直接跑就行**）：
- `.venv/Scripts/python.exe scripts/test_reading.py` —— 讲义侧。改过 `app/static/js/handout.js` / `chapter-nav.js` 或 `content/**` 的章节结构后必跑；它守的是「点左边第 3.3 节，右边真停在 3.3」「滚动时左侧章与节同时高亮」「跨章上下翻」「附录不混进正文」。
- `.venv/Scripts/python.exe scripts/test_process.py` —— 采集台的**数据处理页**（8321 /process）与相机标定页的
  单入口/徽标/照片分组。没在跑就自己起 8321 与 8770，在跑就复用（用户的服务不连坐）。**改了
  `采集台/process_page.html`、`采集台/process_api.py` 或标定页的入口与徽标，必须跑这个。**
- `scripts/test_library.py`（资料库页签/文件夹/侧栏拍照按钮，自起 8101 隔离数据根）与 `scripts/test_ui_fixes.py`（2026-12-22 修复回归，8102）、`scripts/test_bridge_ui.py`（实验五挠度对比页，自起 8103 隔离数据根 + 合成会话）—— 都自己起服务与浏览器，跑完关掉。

**放映版幻灯片（改 `handouts/*/…/pages/**` 或 `slides-build/**` 后必跑）**

工具在 `handouts/2026-10-11/第三章-单目标定方法/slides-build/`，语法约定见同目录 `SLIDES-SPEC.md`，页序真源见 `PAGE-PLAN.md`。
**下面所有命令都先 `cd` 到该目录再跑**（脚本用相对路径找 `pages/`，在仓库根直接跑会 Cannot find module）：

```
cd "handouts/2026-10-11/第三章-单目标定方法"
```

- 合成与页数闸：`node slides-build/build-deck.mjs pages/_deck.md --render /tmp/deck.html` —— 段落页数、每页 layout/备注齐全、总页数一次报错；输出 `problems: 0` 才算过
- 出 HTML + PDF：`node slides-build/render-slides.mjs pages/_deck.md <名>.html --pdf`
- 抽讲稿：`node slides-build/build-script.mjs <名>.html 讲稿.md`（与幻灯片同源，不需人工同步）
- 截图 + 量测：`node slides-build/shots.mjs --html <名>.html --pages 30 --out <目录>`，再 `node slides-build/measure.mjs --dir <目录> --page 1280x720 --content-right 1184 --ink 240`
- 公式硬闸：`node slides-build/check-formulas.cjs pages/_deck.md` —— 每块公式真渲染一遍，`failures: 0` 才算过。KaTeX 语法错误不会抛异常，会把原文原样印到幻灯片上（附录 A-4 踩过）
- **量测两个坑**：新图必须带 `--ink 240`（默认 245 会把 dpr=2 的背景当墨迹，全部假报裁切）；`blankMasked` 因底部栏而虚高，**内容铺满要看** `node slides-build/out/probe-content.cjs <目录> 60`

改完代码后，至少跑一遍与你改动相关的那一个；收尾前跑一遍全量。

## 收尾三步（三个 skill 的落点，缺一步不算完成）

1. **tidy**：同一条规矩只留一处；死代码、复述代码的注释、作废稿删掉；单个源文件超标交给下面的闸门。
2. **prove-it**：`scripts/accept.py` 必须全绿；改过前端就在真浏览器里把改过的流程点一遍（控制台报错即失败），截图存 `out/迭代NN-<主题>/evidence/`。
3. **de-slop**：对着截图按清单查 —— 删掉不承载信息的说明小字、不用渐变/发光、图标只用一套、字号不超过四种、按钮写动作。

| 规则 | 由什么拦住 |
|---|---|
| 交差前验收全绿（含界面自洽） | `scripts/accept.py`（12 条验收句，任何一条红退出码 1） |
| 侧栏入口与视图对不上、JS 绑定已删节点 | `scripts/check_ui.py`（用真实事故验证过：注入悬空绑定必报错） |
| 提交超大文件 / 密钥 / 大二进制 | `.githooks/pre-commit` |
| 界面有没有 AI 味 | 截图 + 人工清单（机器判断不了，所以放在交差截图里给人看） |
| 章节切换默认值一致 / 节尾有观察与显式按钮 / 交互图不留死链 | `scripts/check_chapter_nav.py`（已用三个真实错误做过负向验证） |
| 点左侧小节后右侧落在该节（不被顶栏盖住）/ 滚动时章节双级高亮 / 跨章上下翻 / 附录不混进正文 / 控制台零报错 | `scripts/test_reading.py`
| 后端接口的响应形状/状态码漂移（拆 server.py 时最容易犯，前端不报错只显示空白） | `scripts/snapshot_api.py --check`（临时库起服务，18 个 GET 接口形状快照；已用「改字段名」「删路由」两次注入验证会报红）；已并入 `scripts/accept.py` 第 10 条 |
| 数据处理页的布局/阶段条/误差统计图（拖动选择离群点）/照片分组建组规则有没有被改坏 | `scripts/test_process.py`（真浏览器 25 条，控制台报错即失败；用「导入块默认展开」「阶段条误差只剩横线」两次注入验证过会报红） |
| 轨迹追踪页（/trajectory）双目轨迹/三视图/画面与关注点切换/CSV/画布文字不出界不重叠 | `scripts/test_traj.py` + `scripts/test_traj_stereo.py`（合成真值）+ `scripts/test_traj_ui.py`（真浏览器 18 条，画布文字量测带 3 个坏框反例自检） |
| 拍照标定的三段顺序（获取相机 → 单目标定 → 双目标定）不许跳步、三段结果都要落库 | `scripts/test_labs.py`（真浏览器 + 真库；用「去掉顺序守卫」注入验证过会报红） |
| 实验页有编辑/删除入口、照片文件夹真建在磁盘上、张数按目录实时数、方案真落盘、删除可恢复、乱格式与超 50 MB 会被拒、同一文件只留一条记录 | `scripts/test_labs.py`（真浏览器 + 真数据库 22 条断言；用「把张数写死为 0」注入验证过会报红） |
| 发出去的 zip 里照片/规格/采集台数据/说明得齐全；没照片时不许悄悄给个空包 | `scripts/test_export.py`（11 条；用「右相机照片不进包」注入验证过会报红），已并入 `accept.py` |
| 全项目只许一份「怎么用」的说明，任何文档都不许写版本对比 | `scripts/check_docs.py`（只有 `使用说明.md` 能写操作步骤；「上一版/本版新增/版本区别」报红），已并入 `accept.py` |
| 实验五挠度对比：合成双目下相机挠度回到真值、差值/相对误差按定义、Excel 可导出；表单两列/六列对齐、结果页四块编号小节、单图查看器（编号气泡 / 上下级 / 信息条在图上方 / 点行切图 / 灯箱整幅与局部）、标签等高铺满 | `scripts/test_bridge.py`（合成真值，不启服务）+ `scripts/test_bridge_ui.py`（真浏览器 33 条，8103 隔离） |

> 这三个 skill 装在本机 `~/.dsh/skills`，但**不会自动运行**：
> 没有任何东西会替你调用它们，只能靠这张表在收尾时逐条走一遍。
