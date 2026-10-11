# Issue tracker：本地 Markdown

本仓库的 issue 与 spec 都是 `.scratch/` 下的 markdown 文件。

## 约定

- 一个 feature 一个目录：`.scratch/<feature-slug>/`
- spec 是 `.scratch/<feature-slug>/spec.md`
- 实现类工单一个 ticket 一个文件：`.scratch/<feature-slug>/issues/<NN>-<slug>.md`，从 `01` 编号，**不要**写成单个汇总的 tickets 文件
- 分诊状态写在每个 issue 文件靠近顶部的一行 `Status:` 上（角色字符串见 `triage-labels.md`）
- 评论与对话历史追加到文件底部的 `## Comments` 标题下

## Language

- spec、issue、评论一律用中文写 —— 维护者用中文工作。但结构以及字段名（`Status:`、`Blocked by:`、`Type:`）和五个标签字符串保持本文件规定的原文，不要翻译。

## 当技能说「publish to the issue tracker」

在 `.scratch/<feature-slug>/` 下新建文件（必要时先建目录）。

## 当技能说「fetch the relevant ticket」

读取所引用的路径。用户通常直接给路径或工单号。

## Wayfinding 操作

供 `/wayfinder` 使用。**map** 是一个文件，每个 ticket 一个 **child** 文件。

- **Map**：`.scratch/<effort>/map.md`（正文为 Notes / Decisions-so-far / Fog）。
- **Child ticket**：`.scratch/<effort>/issues/NN-<slug>.md`，从 `01` 编号，问题是正文。`Type:` 行记录 ticket 类型（`research`/`prototype`/`grilling`/`task`）；`Status:` 行记录 `claimed`/`resolved`。
- **Blocking**：靠近顶部一行 `Blocked by: NN, NN`。它列出的每个文件都是 `resolved` 时，该 ticket 才算 unblocked。
- **Frontier**：扫描 `.scratch/<effort>/issues/`，取 open、unblocked、unclaimed 的文件；编号最小者优先。
- **Claim**：动手前先写入 `Status: claimed` 并保存。
- **Resolve**：在 `## Answer` 标题下追加答案，写入 `Status: resolved`，然后把一条上下文指针（要点 + 链接）追加到 `map.md` 的 Decisions-so-far。

## 本仓库现状

- 没有 remote，所以没有 GitHub/GitLab issues 可写；上游 PR 也不构成分诊入口。
- `.scratch/` 目前尚未创建 —— 第一次发布工单时建即可。
