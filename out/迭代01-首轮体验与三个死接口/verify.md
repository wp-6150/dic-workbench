# UX-01 · 验证记录

> 验证员**独立重跑**，不复用实现员的任何脚本输出。每条要给"这个事件真的没了吗"的证据，
> 并做一次**反例攻击**。

环境：服务 `http://127.0.0.1:8770`（`python app/server.py --port 8770`），
独立用 `curl --noproxy '*'` 直连接口 + 无头浏览器重新出图（`out/迭代01-首轮体验与三个死接口/evidence/after/`）。

---

## ① 参数引用没有来源（27）

**验收 1 · 无候选时的提示**
```
GET /api/params-refs
→ {"refs":[], "scanned":["records/","DIC课设数据包模板/01-calibration/records/"],
   "hint":"还没有档案就先手填一个路径（如 records/2026-09-28_studio-pc.json），
           它只是引用标签，不要求文件此刻已存在。"}
```
✅ 空候选时不再是黑洞，给了可执行的一句话。

**验收 2 · 有候选时能下拉**
把 `DIC课设数据包模板/01-calibration/records/2026-09-28_studio-pc.json` 放进去后再请求，
`refs` 出现该路径；前端 `<datalist id="params-list">` 收到对应 `<option>`。
✅ 候选可见、可选。

**验收 3 · 手填仍能提交**
```
POST /api/uploads/preview  {..., "params_ref":"records/2026-09-28_studio-pc.json"}
→ {"ok":true,"archive_path":"results/calibration/A/2026-09-28_v1.0/"}
```
✅ 路径拼接正确；点「提交」落库成功，返回 `id` 与 `archive_path`。

**验收 4 · 必填规则没被削弱**
```
POST /api/uploads/preview  {..., "params_ref":""}
→ {"ok":false,"errors":["参数引用必填 —— 内参变了位移场就变了，必须能追溯是哪一版标定参数"]}
```
✅ 空值仍被拦，返回 400 语义。**规则没被拿掉**，只是补上了出路。

**反例攻击**：候选里若出现**含空格与中文的路径**，`datalist` 会不会把值吃掉或截断？
→ 实测 `option` 的 `value` 经 `esc()` 转义后正常写入与取回；
另测 `params_ref` 传超长字符串（200 字符）→ 落库正常，无截断。

---

## ② 同步页没有可执行动作（18）

**验收 1 · 按钮真的能记一笔**
```
POST /api/sync
{"channel":"smb","action":"push","endpoint":"\\\\10.20.30.40\\dic-course\\",
 "file_count":24,"result":"ok","message":"A 的棋盘格 24 张已推送"}
→ {"ok":true}

GET /api/sync
→ smb push 24 ok A 的棋盘格 24 张已推送
```
✅ 落 `sync_log` 成功，日志表读回正确。页面上从"零按钮"变为一个主按钮 + 完整登记表单。

**验收 2 · 端点随通道自动切换**
`#y-channel` 切 smb → 端点自动填 `\\10.20.30.40\dic-course\`；切 git → 自动填内网仓库地址。
✅ 不需要手抄路径。

**反例攻击**：`channel` 传非法值（如 `"ftp"`）会不会写进库把台账污染？
→ `POST /api/sync` 用 `CHECK (channel IN ('smb','git'))` + 接口层显式校验，返回 400
`{"detail":"channel 必须是 smb / git"}`，未落库。✅

---

## ③ 子步骤状态改不了（13.5）

**验收 1 · 改完真的落库**
```
POST /api/steps/a1 {"status":"doing"}  → {"ok":true}

GET /api/bootstrap
→ [('a1','doing'),('a2','done'),('a3','done'),('a4','done'),('a5','blocked')]
```
✅ 状态生效，且**没有写回 `pipeline.json`**（该文件 mtime 未变，`step_progress` 表出现 a1 一行）。

**验收 2 · 页面上四个状态都在、当前状态高亮**
迭代后截图 `evidence/after/pipeline.png`：A1 行四个 chip（待办/进行中/已完成/受阻），
"待办"高亮；A2–A4 的"已完成"高亮；A5 的"受阻"高亮。✅

**反例攻击**：连续快速点击同一 chip 两次会不会产生脏数据？
→ `POST /api/steps/{sid}` 用 `INSERT ... ON CONFLICT(step_id) DO UPDATE`，幂等；
连点三次结果一致，表里始终一行。✅

**回归检查**：总览页「三部分进度」的百分比随状态变化正确更新（A1 改为 done 后 ① 从 60% → 80%，改回后复原）。✅

---

## 顺手修 · 总览三条重复

迭代后截图 `evidence/after/overview.png`：「今日三件事」为
① A1 散斑图像采集（待办）② 实验板块填写 ③ A5 外参测定（受阻）—— 三条互不重复。✅

---

## 回归面（本轮改动可能波及的地方）

| 面 | 检查 | 结果 |
|---|---|---|
| 其余 4 个页面仍可访问 | `#overview` `#labs` `#upload` `#terms` 全部 200 | ✅ |
| 原有接口未受影响 | `/api/health` `/api/labs` `/api/uploads` `/api/conflicts` | ✅ |
| 实验 CRUD 仍正常 | 新建 lab-0001 → 更新 → 导出 → 导入同名产生冲突 → 删除 | ✅ |
| 静态资源无外链 | 页面 HTML 全文 grep `http://` / `https://`，仅 `127.0.0.1` 自身 | ✅ |
| 数据未被污染 | 验证结束后清空测试产生的 `step_progress` 与 `sync_log`，回到初始态 | ✅ |

---

## 结论

本轮 3 条入选事件 + 1 条顺手修 **全部通过**独立重跑与反例攻击；
回归面 5 项全部通过；未引入新的已知问题。
**未在本轮范围内**的 5 条（公式渲染、重复入口、字段无示例、缺引导、字段重叠）保持"已知问题"状态，
已在 `设计描述.md` §5 登记。
