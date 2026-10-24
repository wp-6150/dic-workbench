# out/ —— 一次性的量测与校验脚本

这些不是交付物，是**证据工具**：验收报告里的每个数字都能用它们复算。全部只读，不改任何产物。

| 文件 | 用途 |
| --- | --- |
| `probe-content.cjs` | **真实内容铺满口径**（验收主依据）：排除底部 N 个 CSS px（默认 60 = 整条底部栏）后逐行扫最低墨迹，输出每页 blank 与中位数。**不要**用 measure.mjs 的 blankMasked（底部栏会让它虚高）。 |
| `guard-notes.cjs` | 防篡改闸：比对两个 HTML 每页的「版式 + 标题 + 非备注内容长度」，用于证明扩写讲稿时画面零改动。用法 `node ... <改前.html> <改后.html>`。 |
| `check-cover.cjs` | 封面只有一个 h1、全书 h1 总数 = 1（合成脚本曾重复加过大标题）。用法 `node ... <deck.html>`。 |
| `pagecount.cjs` | 逐段页数统计，对照 PAGE-PLAN 的硬账。 |
| `tag-audit.cjs` | 公式编号查重。**只传 `pages/_deck.md`**（传目录会因源文件重复而永远查不过）。 |
| `tag-order.cjs` | 公式编号是否按页码严格递增（本版要求 `严格递增=true`）。 |
| `script-stats.cjs` | 讲稿逐页字数与总口播时长（与 `build-script.mjs` 共用 `wordcount.mjs` 的汉字口径）。 |
| `probe-photos.cjs` | 用「纯黑块包围盒」定位实拍里的标定板，给选图与裁切提供坐标。 |
## 常驻闸（在 slides-build/，不在 out/）

| 文件 | 用途 |
| --- | --- |
| `build-deck.mjs` | 合成 + 页数/版式/备注齐全性检查（`problems: 0` 才算过） |
| `check-formulas.cjs` | 每块公式丢给 KaTeX 真渲染，抓「渲染成源码」的坏公式（`failures: 0`） |
| `wordcount.mjs` | 讲稿字数单一真源（只数汉字），`build-script` 与 `script-stats` 共用 |
