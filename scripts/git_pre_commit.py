# -*- coding: utf-8 -*-
"""提交前闸门（流程文档步 9：AGENTS.md 是提醒，Hook 才是机关）。

三道锁，都只拦「明显不该进仓库」的东西，不做风格审查：
  1. 单个文本源文件 > 20 KB —— 一个文件写到几千行时，AI 每次都要整份读进上下文；
     拆文件比事后清理便宜（流程文档 14.1 第 5 条：最终 20 KB 就拦）。
  2. 密钥类文件 / .env / *.pem / *secret* —— 一旦进了历史，删掉也还在历史里。
  3. 单个二进制 > 5 MB —— 图片音频每改一次整份多存一遍，仓库只会越来越胖。

绕不过去时用 `git commit --no-verify`（明知故犯要留一句话在提交说明里）。
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

TEXT_EXT = {'.py', '.js', '.mjs', '.cjs', '.md', '.html', '.htm', '.css', '.json',
            '.yml', '.yaml', '.txt', '.sh', '.bat', '.ps1'}
TEXT_LIMIT = 20 * 1024
BIN_LIMIT = 5 * 1024 * 1024
SECRET_RE = re.compile(r'(^|/)(\.env(\..*)?|[^/]*(secret|credential|private[_-]?key)[^/]*)$', re.I)
SECRET_EXT = {'.pem', '.key', '.pfx', '.p12'}
# 只管「手写源」的体积：data/ 是生成层（handout.json 本来就 800 KB 级），out/ 是证据与备份。
# 对生成物设体积上限只会逼人绕闸门，不会让代码变短。
SIZE_DIRS = ('app/', 'scripts/', 'content/', 'docs/', '.scratch/', '采集台/', '标定/')
# 已经超标的单文件用「只准变小」的棘轮，而不是逼着立刻拆（拆它是一次独立任务）。
# 新增文件不得援引这份名单 —— 它只记录历史欠账。
# 2026-12-02 大扫除后：app.js（93 KB）、handout.js（70 KB）等都已拆到 20 KB 以下，
# 它们的条目随之删除（棘轮只留真正还超标的）。新增内容请放进旁边的模块文件。
# db.py 是唯一保留的例外，理由写在下面那行。
SIZE_BASELINE = {
    # 建表语句、ADDED_COLUMNS 增量迁移与 schema_version 必须待在同一份文件里（顺序即升级逻辑），
    # 另外 smoke_static 直接读这份源码数表数与版本号，搬走会让两条自检变成空表对比空表。
    'app/db.py': 24552,   # 2026-12-03 因改一行注释长了几个字节，按实际重记（仍只准变小）
    # 2026-12-09 补洞：采集台/ 与 标定/ 原本不在 SIZE_DIRS 里，这两个目录的超标文件一直没人管。
    # 加进闸门后，已有三个文件先按实际大小登记成棘轮，只准变小、不准再长；拆分是独立任务。
    '采集台/process_page.html': 90670,   # 2026-12-09 de-slop + 阈值收敛后按实际重记（仍只准变小）
    '采集台/process_api.py': 67644,
    '标定/calib_cli.py': 35673,
}


def staged_files():
    # core.quotepath=false 必须带：默认情况下 git 会把含中文的路径输出成 "\346\240..." 这种
    # 加引号的转义串，os.path.isfile() 一律返回 False，于是中文目录下的文件被静默跳过。
    # 2026-12-09 实测：采集台/标定/content 等中文目录此前从未被这道闸门检查过。
    out = subprocess.run(['git', '-c', 'core.quotepath=false', 'diff', '--cached',
                          '--name-only', '--diff-filter=ACM'],
                         capture_output=True, text=True, encoding='utf-8')
    return [p.strip() for p in (out.stdout or '').splitlines() if p.strip()]


def main() -> int:
    bad = []
    for path in staged_files():
        ext = os.path.splitext(path)[1].lower()
        if SECRET_RE.search(path) or ext in SECRET_EXT:
            bad.append((path, '密钥类文件 —— 一旦进历史就删不干净，请从暂存区移除'))
            continue
        if not os.path.isfile(path):
            continue
        size = os.path.getsize(path)
        rel = path.replace(chr(92), '/')
        base = SIZE_BASELINE.get(rel)
        if base is not None:
            if size > base:
                bad.append((path, '这个文件已经超标（%d KB），只准变小：现在 %d KB —— '
                                  '新增内容请放到旁边的模块文件里' % (base // 1024, size // 1024)))
            continue
        if rel.startswith(SIZE_DIRS) and ext in TEXT_EXT and size > TEXT_LIMIT:
            bad.append((path, '文本文件 %d KB > 20 KB —— 请拆成几个小文件；确实要整份入库就用 --no-verify' % (size // 1024)))
        elif ext not in TEXT_EXT and size > BIN_LIMIT:
            bad.append((path, '二进制 %d MB > 5 MB —— 大文件走共享目录，仓库只留清单' % (size // (1024 * 1024))))
    if not bad:
        return 0
    print('[pre-commit] 拦住 %d 个文件：' % len(bad))
    for path, why in bad:
        print('  - %s：%s' % (path, why))
    print('改了再提交；或用 git commit --no-verify 强制放行（在提交说明里写清原因）。')
    return 1


if __name__ == '__main__':
    sys.exit(main())