# verify · 迭代15-反馈闭环（P1）

> 验证员独立记录。下面每一条都是另起一个服务、另开一个库、重新驱动一遍得到的输出。

---

## 0. 手段与环境

| 项 | 值 |
|---|---|
| 独立库 | 重建的 `D:\Temp\dic_iter10\dic.db`（从真 `dic.db` 取一致快照，**不碰真库**） |
| 独立服务 | `app/server.py --port 8123`（`DIC_DB_PATH` 指向快照） |
| 接口层 | `urllib`（显式禁用代理 —— 本机走代理解析本地地址会 502） |
| 页面层 | 无头 Edge 154，CDP 直连 9333，关缓存、`--hide-scrollbars` |

---

## 1. 接口层

| 验什么 | 实测 |
|---|---|
| 收反馈 | 3 条全部 `200 {ok:true, id:1/2/3}` |
| 列表 | `200`，3 行；字段 `contact created_at expectation friction id note observed persona screen severity status task ua` ✅ |
| 待处理计数 | 3 条均为 `new` |
| 导出 NDJSON | `200`，`Content-Type: application/x-ndjson`，**3 行** |
| 导出形状 vs §2 事件格式 | 逐字段对齐 —— `id when persona device screen task observed expectation friction severity evidence` ✅，且带 `_real: true` ✅ |
| 库里表 | 建出 `feedback`；`health().tables` 共 **14** = 13 张业务表 + SQLite 自建的 `sqlite_sequence` |

**反例（都在该拦的地方拦住了）**

| 攻击 | 期望 | 实测 |
|---|---|---|
| `observed` 只有 2 个字 | 拒 | **400**「「发生了什么」请至少写清楚一点（4 个字以上）」✅ |
| 标 `fixed` 但不写 `note` | 拒 | **400**「标记为 fixed 时必须写一句处理说明」✅ |
| 改一个不存在的 id | 拒 | **404** ✅ |
| 非法 `status` 值 | 拒 | 代码里 `st not in FEEDBACK_STATUS` → 400（读码判定） |
| 非法 `persona` / `friction` | 降级成 `unknown` / 空，不报错 | 读码判定；**未逐值实测** ⚠️ |
| `severity` 传 `"abc"` / `99` | 归一到 2 / 夹到 1~5 | 读码判定；**未逐值实测** ⚠️ |

## 2. 页面层

| 验什么 | 实测 |
|---|---|
| 讲课台列表 | 「共 3 条，其中待处理 2 条」；3 行；首行把 现象 / 想做的 / 期望 / 在哪 / 身份 / 摩擦 / sev / 时间 都摆出来 ✅ |
| 入口 | 侧栏左下角 `✎` 在（`#fb-open`）✅ |
| 打开弹层 | 开；**自动填当前页** = `#teacher` ✅ |
| 空提交 | 被拦：提示「请至少写 4 个字」，**弹层不关** ✅ |
| 正常提交 | 弹层关；toast「收到了…」；列表 3 → **4** 条；统计同步变成「共 4 条，待处理 3 条」✅ |
| 状态流转 | 点「定性」→ 首行徽章变「已定性」✅ |
| 导出按钮 | 点下去 fetch 到 `200 / application/x-ndjson / 4 行` ✅ |
| 390 宽 | 弹层宽 354、`docOver = 0` ✅ |
| 红线 | 非本机请求 **0**、页面报错 **0** ✅ |

> 有一处**我自己写错的断言**：导出检查用了 `'"_real":true'`（无空格），
> 而 Python `json.dumps(ensure_ascii=False)` 输出的是 `"_real": true`（**有空格**），
> 于是页面层报了 `real: false`。**接口层已独立确认 `_real = True`** —— 是断言字符串写错，不是导出有问题。

## 3. 回归

| 自检 | 结果 |
|---|---|
| `scripts/smoke_api.py` | 首跑 **57 / 1**，失败项是「验收13 · 每个迭代目录都有 PROJECT_STATE.md」—— 本目录当时还没写交接文件；补上后 **58 / 0** |
| 表数断言 | 源码里 `CREATE TABLE IF NOT EXISTS` = **13** ✅ |
| `schema_version` | 已升到 **5** ✅ |
| 接口总数 | **46**（40 基线 + 2 learn + 1 docx + 3 反馈）✅ |

## 4. 结论

| 事项 | 判定 |
|---|---|
| "建一个用户反馈渠道" | ✅ 已落地（侧栏 ✎ → 本地库 → 一键导出 NDJSON，形状直接进迭代池） |
| 渠道能不能真被同学用 | ⚠️ **未验**：入口在侧栏左下角，矮窗口要滚才看得到（迭代14 已修可滚）；真机上没让人试过 |
| 输入是不是"真人"了 | ❌ **还没有** —— 库里这 4 条是我写的样例。**P1 的真正验收（≥10 条真人、其中 ≥3 条我没预见到）只能由你和同学在真机提** |
| P2 / P3 / P4 | ❌ 未开始 |