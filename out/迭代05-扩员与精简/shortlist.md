# 迭代 05 · 扩员与精简 —— 本轮结论

> 日期：2026-10-04。本轮外圈首次以 **6 名学生画像**（新增 scholar / cross / rush）+ 1 名冗余审查员跑完整环。
> 使用者本轮授权：「冗余功能可以去掉」。

## 一、事件池

- `events.json` —— 18 条学生体验事件（scholar 6 / cross 6 / rush 6）
- `redundancy.json` —— 8 条冗余项（R1–R8，附代码证据与截图）
- 截图证据在 `evidence/`（各画像 × 各页面 + fix-*.png 修复后对照）

## 二、本轮实施（按优先级公式选出）

### 删除的冗余（audit R 系列）

| # | 动作 | 依据 |
|---|---|---|
| R1 | 删实验页空态卡内「新建第一个实验」按钮（与工具栏按钮完全重复），文案改为指向右上角 | 双入口同屏，零功能损失 |
| R2 | **整体删除「采集登记」死链路**：弹层 HTML + 绑定 + `/api/samples` + bootstrap `samples` 字段 | 弹层从未能打开，接口不可达，表恒空 |
| R3 | 修复 `API.uploads.list` 断裂 bug（补一行）——此前每次上传成功都弹「提交失败」 | 用户看到的是错误，数据却已落库 |
| R4 | `data/*.bak-*`、`labs.sample.json`、`members.json` 归档到 `out/迭代00-历史截图/data-backup/` | 无代码引用 |
| R5 | members 全链删除（bootstrap 不再下发，前端 STATE 清空） | UI 从未消费，成员本就是常量 A/B/C |
| R6 | 删孤立 CSS：`.kpi`、`.rep-head` 两整块 | 零引用 |

### 修的内容硬伤（scholar 抓出）

1. **TCPE 全名错误**：`Triangular Computer Perception Engine` → `Triangular Cosserat Point Elements`（Solav 2014 原文），否则按卡上名字检索不到自己引用的文献。
2. **双线性 vs 亚像素口径**：t20 白话补「双线性只是下限，正式跑精度用 order=3」，与 B 流程第 4 步「坑」衔接。
3. **Exy / γxy 差 2 倍**：t22 补记号提醒；`upload_types.json` 应变场 desc 标注换算 —— 导出列名不再有两套数值歧义。

### 修的渲染问题（cross 抓出，公式可读性）

- 根号：内容贴顶（`.rud align-items:flex-start`），横线不再悬空罩不住内容
- `min/max`：改回教材式行内下标（竖排上下限只留给 ∑/∏）
- 流程页字段渲染接入 `rich()`：`**粗体**` 不再按字面显示星号（b3「预计算一次」）

### 新增（rush 抓出的最大缺口）

- **一键导出交付包** `GET /api/export/dossier`：总览页按钮 → zip（00-交付说明.md 自动汇总进度 + labs.json + uploads.csv + 已归档文件）
- 校园网分享：服务默认绑 `0.0.0.0`，启动打印「分享给同学」地址；`/api/lan` + 协同同步页顶部显示可访问地址
- 上传表单「关联实验（可选）」下拉（audit R7 的最小实现，lab_id 落库）
- 上传页不再一打开就挂红色校验错误（改为灰色「填写中」提示）
- SMB/Git 示例地址明确标注「示例占位，按小组实际替换」
- 启动.bat：报错给「下一步怎么做」（跨专业型可执行），横幅与实际内容一致

## 三、遗留（下轮候选）

- rush#5：上传的实验类型仍要求先建实验（已加提示，未改业务规则）
- a-flow 页与「中期要交的东西」的显式对齐（交付包已部分缓解）
- R7 完整版：lab_id 关联的双向视图（实验详情里看相关上传）
- 顺带发现：旧服务进程热改静态文件会触发 `Response content longer than Content-Length`，改完代码要重启服务（已写入工作区记忆）
