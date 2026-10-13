# 01: 复述提交不再 500，四问评分真正落库

**What to build:** 学生在任一名词卡下写完四问、点「提交复述 · 离线评分」，能拿到四项评分、判词与「最关键的一处缺口」，页面当场给出「已掌握 / 未掌握」。刷新后这条记录在 `/api/learn/records` 里查得到，老师侧的掌握清单与历史行同样完整（`checks`、`shortcuts`、`criticalGap`、`feedback` 都在顶层）。

今天这条路**每次提交都 500**，所以复述闭环虽然界面齐全，实际一次都没成功过 —— 真库里 `learn_recite` 是 0 行。

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

## 缺陷机制

服务端在学员未自带语境词时，回退去库里的实验名捞词表。该回退把连接器返回的记录对象当成字典用（`sqlite3.Row` 只支持按下标取，没有 `.get()`），于是抛 `AttributeError` 变成 500。

前端提交时只带 `term_id` 与 `answers`，**从不传 `context`**，所以回退分支在真实使用中是必经之路，不是边角。这也解释了为什么它藏得住：`scripts/smoke_api.py` 从接口列表里读 `/api/learn/recite` 存在、又断到 400/404 的坏输入，唯独没跑成一次好输入的 200。

## Acceptance criteria

- [ ] 一次正常四问提交返回 200，且返回体带四项评分、`criticalGap`、`nextQuestion`、`mastered`、`attempt` 与 `saved`
- [ ] 提交后 `learn_recite` 真的多一行（不是只在响应里看起来成功）
- [ ] 好答案判「已掌握」，四问复制同一段的作弊答案判「未掌握」并带 `all_same` 闸
- [ ] 刷新后 `/api/learn/records` 能看到刚提交那条，且历史行与 POST 返回同形（`checks`/`shortcuts`/`criticalGap`/`feedback` 四个键都在顶层）
- [ ] 坏输入仍按原样拒绝：缺 `term_id` → 400，不存在的卡 → 404，四问全空 → 400
- [ ] `.venv/Scripts/python.exe scripts/smoke_api.py` 里 验收11 那一族全绿（本票只负责运行时那一半，账目见 02）
- [ ] 用真库副本复跑一次，确认提交后 `learn_recite` 行数从 0 变 1
