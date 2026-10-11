## Agent skills

### Issue tracker

Issues 与 spec 都是 `.scratch/<feature-slug>/` 下的 markdown 文件 —— 本地 markdown；本仓库是 git 仓库但**没有 remote**。详见 `docs/agents/issue-tracker.md`。

### Triage labels

沿用五个规范角色的默认字符串；本地 markdown 追踪器里，「标签」就是 issue 文件靠近顶部的一行 `Status:`。详见 `docs/agents/triage-labels.md`。

### Domain docs

单上下文（single-context）：根目录 `GLOSSARY.md`，`docs/adr/` 按需惰性创建。详见 `docs/agents/domain.md`。

## 检查命令

本项目没有 pytest 套件，自检入口是 `scripts/` 下的脚本（用项目自带的虚拟环境跑，Python 3.11.9）：

- 布局回归：`.venv/Scripts/python.exe scripts/layout_regression.py`
- 性能检查：`.venv/Scripts/python.exe scripts/perf_check.py`
- 讲义抽取核对：`.venv/Scripts/python.exe scripts/check_teacher_recall.py`
- 教师端核对：`.venv/Scripts/python.exe scripts/check_teacher.py`

改完代码后，至少跑一遍与你改动相关的那一个；收尾前跑一遍全量。
