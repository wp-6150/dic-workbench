## Agent skills

### Issue tracker

Issues 与 spec 都是 `.scratch/<feature-slug>/` 下的 markdown 文件 —— 本地 markdown；本仓库是 git 仓库但**没有 remote**。详见 `docs/agents/issue-tracker.md`。

### Triage labels

沿用五个规范角色的默认字符串；本地 markdown 追踪器里，「标签」就是 issue 文件靠近顶部的一行 `Status:`。详见 `docs/agents/triage-labels.md`。

### Domain docs

单上下文（single-context）：根目录 `GLOSSARY.md`，`docs/adr/` 按需惰性创建。详见 `docs/agents/domain.md`。

## 检查命令

本项目没有 pytest 套件，自检入口是 `scripts/` 下的脚本（用项目自带的虚拟环境跑，Python 3.11.9）。

**手写层 / 生成层（改 `content/**` 或 `data/*.json` 后必跑）**

- 手写层格式闸：`.venv/Scripts/python.exe scripts/check_content.py` —— frontmatter 解析失败会大声报错（不静默返回空）、`定义`/`通俗化解释` 非空、每张卡的 `section` 能挂到 `data/guide.json` 的小节上、讲义里每个 `图N.M` 都能在 `figures.json` 里找到
- 重建生成层：`build_terms.py`（→ `terms.json`）、`build_guide.py`（→ `guide.json`）、`build_code_refs.py`（→ `code_refs.json`）；加 `--check` 只校验不写盘
- 公式渲染：`node scripts/check_formulas.js`（同时盯残留 `\` 与残留 `$`）、`node scripts/check_md_math.js`（讲义 markdown 的公式片段）

**引擎 / 前端（改抽取器、评分器或 `app/static/**` 后必跑）**

- 讲义抽取核对：`.venv/Scripts/python.exe scripts/check_teacher_recall.py --handout handouts/2026-10-07/机器视觉-讲义01.md`
- 教师端核对：`.venv/Scripts/python.exe scripts/check_teacher.py`
- 复述评分器：`.venv/Scripts/python.exe scripts/test_learn.py`
- 语法：`.venv/Scripts/python.exe -m py_compile app/*.py scripts/*.py`、`node --check app/static/js/*.js`

**需要真浏览器（本机 Edge + `scripts/cdp.js`）**：`layout_regression.py`（布局回归）、`perf_check.py`（首屏耗时预算）、`shot_ui.py`（截图）。这几条要先手动起服务与无头浏览器，跑法见各自 docstring。

改完代码后，至少跑一遍与你改动相关的那一个；收尾前跑一遍全量。
