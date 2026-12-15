# DIC 课设工作台

一个**跑在本机、各人一份**的课设工作台：课程流程、名词卡、实验记录、相机标定照片与结果，全在一个文件夹里。
无构建链、断网可用。同学之间靠**发 exe + 发 zip** 对接数据；服务只绑本机，别人连不上是设计如此。
参考同机的《英语工作台》形态搭建（FastAPI + SQLite + 原生前端 + 资料/记录分离）。

**怎么用只看一份文档**：`使用说明.md` —— 它是全项目唯一的操作手册，其它文档只写结论与理由，不写操作步骤。

---

## 技术栈

| 层 | 选择 |
|---|---|
| 服务 | FastAPI（单进程；接口按职责拆到 `app/api_*.py`，每个文件末尾一个 `register(app)`，由 `app/server.py` 按序调一次） |
| 存储 | SQLite + WAL + `busy_timeout=8000`，库文件 `dic.db` |
| 前端 | 原生 HTML/CSS/JS，无框架、无 CDN、无构建链；单页 + hash 路由 |
| 公式 | 自研极简 LaTeX 子集渲染器 `app/static/js/latex.js`（零依赖、离线） |
| 视觉 | `app/static/css/tokens.css` 是唯一数值来源，主题与组件只引用 |
| 交付 | `启动.bat` 自动建 `.venv` 装依赖；`打包/build_exe.py` 出单文件 exe |

## 维护者命令（想干哪件事跑哪条）

| 想干的事 | 命令 |
|---|---|
| 起本机服务 | `启动.bat`（本机 `http://127.0.0.1:8770`，换端口加 `--port 8123`） |
| 全量自检 | `.venv/Scripts/python.exe scripts/accept.py` |
| 文档口径闸 | `.venv/Scripts/python.exe scripts/check_docs.py` |
| 重出 exe | `.venv/Scripts/python.exe 打包/build_exe.py` → `打包/dist/DIC工具.exe`（约 110 MB） |

---

## 信息架构（以讲义为主干）

```
总览          整个课设的进度（三部分 + 数据接口链 + 今日三件事）
讲义正文      第0章 … 第4章 + 附录 A–F，一章一个文件；章内小节目录、§N.N 与 图N.M 交叉引用
线代工具箱    独立一册：L01 齐次坐标 … L08 矩阵分解（共 8 篇）；讲义正文里的术语反向链过来
相机标定      记录 → 照片（内嵌双目采集台）→ 方案；下面挂标定三步：获取相机 → 单目标定 → 双目标定
```

真源（手写层）与生成层：

| 层 | 位置 | 谁产出 |
|---|---|---|
| 讲义正文 | `content/讲义/*.html`（一章一个片段，公式是原始 HTML） | `scripts/convert_handout_html.py` 从 `01_讲义/…完善版讲义.html` 切出 |
| 线性代数 | `content/线性代数/L*.html`（8 篇 L01–L08） | 手写（依据讲义 §0.3 的 8 篇扩写） |
| 名词卡 | `content/章节一/第N章.md`、`content/代码对照/代码对照.md` | 手写 |
| 生成层 | `data/handout.json`、`data/algebra.json`、`data/guide.json`、`data/terms.json`、`data/code_refs.json`、`data/figures.json` | `build_handout_content.py` / `build_terms.py` / `build_code_refs.py` |

改讲义只改 `content/讲义/*.html`，然后跑一次 `scripts/build_handout_content.py`（它同时刷新
`handout.json` / `guide.json`，并把新出现的缺图记进 `figures.json`）。

**已下线**：协同同步、结果上传、冲突台账、老师/学生两套身份、讲课台的发布流转 —— 单人单机使用，
不再维护多端与权限（理由见 `docs/decisions-工作台重构.md`）。
2026-12-03 **连代码一起删干净了**：`/api/uploads*`、`/api/conflicts`、`/api/sync` 的处理函数、
界面里的「同步登记」弹窗、前端这三族调用都不在了。共享方式只有一种 —— 发 exe + 发 zip。

---

## 目录

```
DIC课设工作台/
├── 启动.bat              一键启动（只在本机打开 http://127.0.0.1:8770）
├── wheels/               离线依赖安装包（fastapi/uvicorn，py3.11/3.12/3.13）—— 断网也能装
│                         不进 Git（7 MB 二进制），只留在本机文件夹里；clone 下来的仓库没有它
├── 打包/                 发给同学的东西
│   ├── build_exe.py          重新打一次包（产出 dist/DIC工具.exe）
│   └── dist/DIC工具.exe      发给同学的软件本体，约 110 MB
├── app/
│   ├── server.py         页面 + 路由装配
│   ├── api_*.py          接口（base / labs / lab_extra / drafts / tasks / learn / sync / export / export_photos）
│   ├── db.py             SQLite 层（WAL）、建表与增量迁移
│   ├── seed.py           资料层种子；teacher.py 讲义解析与名词卡抽取（离线规则）
│   └── static/           前端：index.html + css/ + js/（无构建链，含自研 latex.js）
├── data/                 【资料】可随时重新生成，进 Git
│   ├── course.json       课设题名 + 三部分元数据 + 数据接口约定
│   ├── pipeline-a/b/c.json   三个部分的流程步骤
│   ├── terms.json        71 张费曼卡（A 58 / B 7 / C 6，带 part 归属）
│   ├── figures.json / animations.json / upload_types.json / schema.json
├── dic.db                【记录】不可再生：实验 / 照片分组 / 标定三步 / 讲义 / 草稿 / 任务 / 台账
├── records/              标定档案（「参数引用」的候选来源）
├── uploads/              实验页上传的方案文件（PDF / Word / Excel，按实验归档）
├── handouts/             讲义附件（按日期分目录）
├── 采集台/               双目采集台（独立小程序，8321；照片分组与标定在它的「数据处理」页跑）
├── scripts/              自检脚本（accept.py 全量 / check_docs.py 文档口径 / cdp.js 驱动真浏览器）
├── out/                  历次迭代产物与截图
├── 使用说明.md            唯一的操作手册（先看这个）
├── 项目描述.md            要做什么
├── 设计描述.md            已经成了什么、为什么（含被否方案）
├── 数据质量记录.md         内容缺陷台账（与交互迭代解耦）
└── AGENTS.md              给 agent 的施工须知（检查命令、提交闸门、改动落点）
```

**资料 / 记录分离是硬规矩**：`data/*.json` 可以重新生成、可以进 Git；
`dic.db` 一旦生成就绝不能被重跑资料的过程覆盖，不进 Git（`.gitignore` 已排除）。
`dic.db` 是唯一不可再生的文件。

---

## 红线

- **断网可用**：不引任何外部资源、不发任何外部请求（名词卡生成是本地规则引擎）。
- **不做登录与权限**：「老师」就是讲课台那个页面，操作全部留台账。
- **不做联网 AI 生成**：宁可缺一段让人补，也不让模型编一段看着像真的话。
- **实验板块不预置内容**：工作台只给结构与归档，不替学生编数据。
- **同名不静默覆盖**：导入同名实验另存「（导入副本）」并登记一条，两份都留。
- **同一条规矩只有一个出处**：阈值、路径拼接、服务启动都只有一处实现。

## 实验板块是空的 —— 这是刻意的

每个实验要填四样东西：

| 字段 | 说明 | 例子 |
|---|---|---|
| **项目名称** | 这个实验叫什么 | 单相机内参测定 |
| **流程** | 分步，每步「做什么 / 怎么做」 | ① 拍标定图 → ② 检测角点 → ③ 解 K 与畸变 |
| **实验数据** | 量名 / 值 / 单位 / 备注 | fx = 1250.31 px |
| **结果** | 指标 / 值 / 判定（通过·未通过） | rms_px = 0.24 → 通过 |

原顶栏「导出实验 / 导入」按钮已按用户确认删除（D4），后端 `/api/labs/export`、`/api/labs/import` 仍在。

---

## 共享方式：只有「发 exe + 发 zip」这一种

**各人一份、数据靠文件互发**：服务默认只绑 `127.0.0.1`，别人连不上是设计如此；
工作台和采集台都只在 `127.0.0.1` 本机使用，不提供让别的设备连进来的入口。

**没有第二种共享方式**：不做共享盘（SMB）、不做内网 Git、不做协同同步登记、不做冲突台账，
也没有「把结果上传到某个地方」的页面。要给别人东西，就发 exe 或发 zip 这两个文件。

| 发什么 | 是什么 |
|---|---|
| **exe**（软件本体） | `打包/dist/DIC工具.exe`，同学双击即用；第一次运行会在 exe 旁边自己铺 `dic.db` / `data\` / `handouts\` / `数据\runs\` 等目录，各人数据互不影响 |
| **zip**（照片 + 实验数据） | 一组照片，或整条实验的全部照片；包里是 `照片\左`、`照片\右` 的**原图** + `拍摄记录.json` + `实验记录.json` + `采集台数据\` + `说明.txt` |

对应接口：`GET /api/labs/captures/{cid}/export`（一组）、`GET /api/labs/{lid}/captures/export`（整条实验）。
两边怎么操作，看 `使用说明.md` 第三节。

---

## agent 小组

一轮最多改 3 条，事件落在 `out/迭代<编号>-<主题>/events.json`，改完必须有独立验证记录并把结论回写 `设计描述.md`。
`kind=content` 的事件由指导教师出、带 `reference`，**不进迭代环**，直接转 `数据质量记录.md`。

事件字段的**唯一定义**在 `app/db.py` 的 `feedback` 表与 `app/api_sync.py` 的导出形状里
（原《agent小组-体验反馈迭代.md》已于 2026-12-03 随旧迭代建议一并下线，本文不再指向它）。
