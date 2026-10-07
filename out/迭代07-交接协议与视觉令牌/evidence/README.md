# Evidence · UX-07

## 为什么这里没有 after 截图

`pwsh` 在本工作区完全不可用（`SetNamedSecurityInfoW failed (Win32 5): grantWrite(D:\deepseek harness)`），所以本轮**起不了服务、开不了无头浏览器、截不了图**。详见 `../verify.md` §0。

对比能力降级为**可复核的文本断言**（每条给命令），见 `../verify.md` 各节与 `../acceptance-11-16.md`。

**注意**：本轮不只是「搬数值」——§3.4 与 §3.1 带来了**可见的新界面**（侧栏三态 / 分栏对照面板 / 总览卡墙 / 复述区）。这些**没有一张 after 截图**，是本轮最大的证据缺口。

## 本轮改动的文件（新→旧状态全在这一条链上，不需要截图也能复核）

| 文件 | 变更 |
|---|---|
| `app/static/css/tokens.css` | **新增**：唯一数值来源；语义层加 `--nav-w-fold: 60px`、`--dock-w: 300px` |
| `app/static/css/theme.css` | 删两套色值块 + 全部令牌定义；只留重置、骨架、880px 响应式，全部改引用变量；**新增** `min-width:881px` 折叠态与 `max-width:700px` 抽屉态 |
| `app/static/css/components.css` | 全文件换变量；遮罩 → `var(--scrim)`；**新增** `.split`/`.dock`（`min-width:1081px` 分栏）与整套复述区样式（末尾 700px 折叠块） |
| `app/static/index.html` | 第 8 行插入 `<link rel="stylesheet" href="/static/css/tokens.css">`（排在 theme.css 之前）；`#nav-btn`、`#nav-scrim`、`#ov-status`、三个 `.terms-bar`、三个 `.split`、讲课台 `#rc-list`；14 个 `.nav-i` 的标签包进 `.lbl` |
| `app/learn.py` | **新增**：离线评分引擎（四项 + 三道硬闸）；**后修** `ELEM_BY_Q["t18"]["q4"]` 去掉不属于该问的要素（542 行） |
| `app/db.py` | **新增** `learn_recite` 表；`schema_version` 3 → 4 |
| `app/server.py` | **新增** `POST /api/learn/recite`、`GET /api/learn/records`；**后修** `api_overview` 的 `steps_done` 双计（改按 `step_progress` 覆盖快照计数） |
| `app/static/js/data.js` | `API.learn`、`API.overview` |
| `app/static/js/app.js` | `renderDock` / `renderOverviewStatus` / `renderRecite*` / 侧栏开合 / `prefill` |
| `scripts/test_learn.py` | **新增**（302 行）断言，**本轮未能执行**；后修四处用例缺陷（好答案须分点、好/作弊答案撞 `copied` 阈值、原迁移用例实际撞 `all_same`） |
| `scripts/smoke_api.py` | **新增**（520 行）端到端自检，**本轮未能执行**；后加 `learn.py` 池子静态自检、`/api/overview` 行为断言与「复述记录与 POST 同形」断言 |
| `evidence/跑自检.bat` | **新增**：一键把上面三个脚本依次跑完，输出写进同目录 `自检输出.txt`（`PYTHONIOENCODING=utf-8`）。这是「未闭环第 1 条」的关闭入口 —— 本机 `pwsh` 被 ACL 挡住，只能由人在工作台终端窗里按一次 |

## 变更前基线（变更前截图在哪）

- **§3.3（视觉令牌）**不是视觉改版，是「把已有数值搬到一处」——取值全部来自原有 CSS，理论上**逐像素不变**。它的基线就是既有 7 轮的全部截图。
- **§3.4 / §3.1**是**新增可见界面**，严格讲基线应是「改动前的同一页面」，但那些页面还要重新起服务才截得到（本轮做不到）。

| 基线出处 | 覆盖页面 |
|---|---|
| `out/迭代00-历史截图/evidence/` | 最初形态（总览/流程/名词/实验/上传/同步） |
| `out/迭代01-首轮体验与三个死接口/evidence/` | 三个死接口修复前 |
| `out/迭代02-三部分信息架构重构/evidence/` | A/B/C 三部分 × 三视图重构前 |
| `out/迭代03-公式渲染/evidence/` | 自研 LaTeX 渲染器接入前 |
| `out/迭代04-费曼卡基础层/evidence/` | 费曼卡 14 张时期 |
| `out/迭代05-扩员与精简/evidence/` | 四画像走查 + `dom-*.html/txt` 证据 |
| `out/迭代06-老师角色/evidence/` | 老师角色 8 张（含 `base-`/`after-` 对照） |

**本轮无法产出 after 截图 = §3.3 的「逐像素不变」与 §3.4/§3.1 的新界面都自证不了。** 这一条已写入 `../verify.md` §7「未闭环」，并在 `PROJECT_STATE.md` §5 列为下一轮第一件事（真浏览器跑 4 档宽度 + 深/浅主题 + 复述提交 + 卡墙各一张）。

## 怎么把「未闭环第 1 条」关掉（跑一次就行）

```
双击  out\迭代07-交接协议与视觉令牌\evidence\跑自检.bat
```

跑完会在同目录生成 `自检输出.txt` —— 里面是三条脚本的完整输出与各自退出码
（`smoke_api.py` 期望 `FAIL 0`；`test_learn.py` 期望退出码 `0`；`check_formulas.js` 期望 23 条全过）。
**那一份 txt 就是本轮缺的那件证据。** 第 2、3 条（4 档断点截图、深浅主题对照）仍要手动截图。
