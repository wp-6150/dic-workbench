# design · 迭代09-多端入口与下一步口径

> 每条都必须写**至少一个被否掉的替代方案**及否定理由（`agent小组-体验反馈迭代.md` §3 ④ 出口条件）。
> 硬锁照旧：不加接口、不加外部依赖、不加构建链、不发外部请求、不手改 `dic.db`。

---

## 改动 1 · UX-09-01 + UX-09-02：让"给出去的地址"是对的，而且拿到就能用

### 现状（实测）

| 位置 | 实测值 |
|---|---|
| `app/server.py` → `api_lan()` | `return {"ips": _lan_ips(), "port": 8770}` —— **字面量** |
| `app/static/js/app.js:1754` | `API.get('/api/lan').then(d => { $('#lan-urls').textContent = d.ips.map(ip => \`http://${ip}:${d.port}\`).join(…) })` |
| `app/static/index.html:233` | `<span class="mono" id="lan-urls">…</span>` —— 纯文本，无 `href`、无复制 |

服务跑在 8775 时，`GET /api/lan` 仍返回 `"port":8770`，页面上给同学的地址因此是打不开的。
`启动.bat` 自己在报错文案里推荐 `--port 8123`，等于**脚本推荐的用法会让分享地址失效**。

### 方案（采用）

1. **服务器报告真实监听端口**：`server.py` 加模块级 `_LISTEN_PORT = 8770`，
   `main()` 里 `args = ap.parse_args()` 之后 `global _LISTEN_PORT` 赋成 `args.port`；
   `api_lan()` 返回 `{"ips": _lan_ips(), "port": _LISTEN_PORT}`。
   默认值与 `--port` 默认值一致，所以"直接 python app/server.py"的行为不变。
2. **地址变成能点、能复制的东西**：`index.html` 里 `#lan-urls` 由 `<span>` 改成容器
   `<span class="lan-list" id="lan-urls"></span>`，其后加一枚 `<button class="btn sm" id="lan-copy">复制</button>`；
   `app.js` 改成按 IP 生成 `<a class="link mono" href="http://ip:port">http://ip:port</a>`（分隔符不变）。
3. **复制按钮要能在手机上真的工作**：`navigator.clipboard` 只在安全上下文存在，
   而同学用的正是 `http://10.161.62.45:8770` 这种**非安全上下文**，直接调会静默失效。
   所以：先试 `navigator.clipboard.writeText`，失败或不存在则退到「临时 textarea + `document.execCommand('copy')`」。
   另外给地址链接加 `user-select: all`，长按能整段选中——即使两个办法都被浏览器挡了，也还有落地手段。

### 被否的方案

| 方案 | 否决理由 |
|---|---|
| 前端改成读 `location.port` 自己拼 | 把"服务器在哪个端口"的真相放到前端猜。`location.port` 只在直连时对；一旦有人用端口转发 / 反向代理 / 内网穿透（`#sync` 页正是教同学换网络后用），拼出来的地址就错，而且错得**看不出来**。真相在服务器，就在服务器报。 |
| 把端口做进 `data/app_meta` 或配置文件 | 端口是**进程启动参数**，是"这一次跑在哪"，不是资料。写进资料层会多出一份要维护、要同步、还必然过期的状态；而且"每次启动都要改一个 JSON"本身就是新的摩擦。 |
| 只用 `navigator.clipboard`，不做兜底 | 非安全上下文下该 API 为 `undefined`，按钮会变成"点了没反应"——正是本轮要消灭的那类现象。 |
| 直接把地址做成 `<input readonly>` 让人手动全选 | 手机上要"长按 → 全选 → 复制"三步，比现在多一步；而且输入框在窄屏会撑宽。 |

**取舍说明**：本轮**不动**"换网络后 IP 会变"的提示文案，也不做自动发现（那要联网/组播，越线）。
只保证"服务器报的端口是真的"+"这个地址能被点开或被复制"。

---

## 改动 2 · UX-09-03：让「下一步」由流程顺序决定，而不是种入顺序

### 现状（实测）

```sql
-- app/server.py:314  原句
SELECT * FROM step_progress WHERE step_id IN (…) AND status IN ('todo','doing')
ORDER BY CASE status WHEN 'doing' THEN 0 ELSE 1 END, updated_at LIMIT 1
```

库里两行：`a2 → 2026-10-04 09:57:42`、`a1 → 2026-10-04 09:57:44`，两个都是 `todo`。
`updated_at` 是有默认值的**插入时间**，于是"谁先被种进库"决定了谁是"下一步"——
a2 早了 2 秒，卡墙就报 a2，而 `data/pipeline-a.json` 里 a1 明明排在前面，
同屏的「今日三件事」第 1 条也正是 A1。

### 方案（采用）

排序改成**流程声明顺序**（`pipeline-a/b/c.json` 里 steps 的先后），保留"doing 优先"：

```python
flow_rank = {sid: i for i, sid in enumerate(flow_ids)}   # flow_ids 本来就是按 A→B→C、按声明顺序拼的
rows = conn.execute(f"SELECT * FROM step_progress WHERE step_id IN ({marks}) "
                    "AND status IN ('todo','doing')", flow_ids).fetchall()
best = None
for r in rows:
    key = (0 if r["status"] == "doing" else 1, flow_rank.get(r["step_id"], 10 ** 6))
    if best is None or key < best[0]:
        best = (key, r)
```

**被否的方案**

| 方案 | 否决理由 |
|---|---|
| 删掉「今日三件事」，只留卡墙 | 它是"今天做哪三件"的教学意图（跨三部分按推进顺序排，新手要用它起步）。删掉是拿教学换一致，方向反了。 |
| 反过来让「今日三件事」去读 `next_step` | 把两条口径**绑死**：以后流程一改，两处一起错。两条各自独立、且都对，才叫一致。 |
| 往 `step_progress` 加一个 `order` 列 | 加列 = 动记录层表结构（`验收16` 卡着"表数 12"与 `schema_version`），为了排序读一个本来就在资料层（`pipeline-*.json`）已有的顺序，代价不成比例。 |
| 改 `updated_at` 的默认值让它有序 | 治不了：`updated_at` 的语义就是"被改过的时间"，种入顺序本来就该相同；改默认值是拿注释骗自己。 |

---

## 改动 3 · UX-09-04：手机档把点击热区抬到 44px

### 现状（实测，390×844）

| 元素 | 实测尺寸 |
|---|---|
| 侧栏开关 `☰`（`.btn.sm.ghost`） | 32 × 28 |
| 主题开关 `◐`（`.btn.sm.ghost`） | 33 × 28 |
| `⬇ 导出交付包（zip）`（`.btn.primary`） | 152 × **31** |

来源是 `.btn.sm { padding: var(--sp-1) var(--sp-25); font-size: var(--fs-11); }`
与 `--fs-11` 的小行高，在桌面是紧凑，在手指下就是点不中。

### 方案（采用）

- `tokens.css` 加一枚令牌：`--sz-tap: 44px;`（触摸最小命中尺寸，44 是 iOS HIG / 安卓可访问性的通行下限）。
- `components.css` 现有的 `@media (max-width: 700px)` 块里加：

```css
.btn.sm, .btn.primary { min-height: var(--sz-tap); }
.btn.sm.ghost { min-width: var(--sz-tap); }
```

**被否的方案**

| 方案 | 否决理由 |
|---|---|
| 全局把 `.btn` 调大 | 桌面是密集的工程工具，一排按钮一起变大是倒退；而且热区问题是**触摸**才有的，不该让鼠标设备陪着改版。 |
| 给每个小按钮单独挂新 class | 散在 7 个页面里，本轮改的 3 个，下一轮新增的按钮又会漏——闸要建在样式层，不是页面层。 |
| 用 `padding` 撑大而不是 `min-height` | 会把文字所在的行盒一起撑高、连带动到相邻元素；`min-height` 只动命中区，回归面最小。 |
| 只把 `☰` 加大（因为它是"最该点中的"） | `◐` 与主按钮同样在 31~33px，等于承认另外两个点不中也没关系。 |

---

## 回归范围（本轮三处改动各自会碰到什么）

| 改动 | 会动到 | 必须重测 |
|---|---|---|
| 1 端口 + 地址 | `server.py`（1 个函数 + main 里 2 行）、`index.html`（1 处）、`app.js`（1 个块） | `GET /api/lan` 真值；`#sync` 页在 1440/700/390 三档的排版；**接口总数仍为 42** |
| 2 下一步排序 | `server.py`（`next_step` 那一段） | `GET /api/overview.next_step`；smoke 里"改步骤后 done +1 / doing −1"那条断言 |
| 3 手机热区 | `tokens.css`（加 1 行）、`components.css`（1 个媒体块加 3 条） | **4 档既有断点全过**（1080 / 880 / 760 / 700），手机上无横向溢出 |

`index.html` 只动了 `#lan-urls` 那一处结构，不涉及侧栏 / 路由，所以**不重跑全套新旧截图基线**，
只对本轮改到的 2 个页面（`#sync`、`#overview`）留新旧对照。
