#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""一条命令跑完验收（流程文档步 11：别当人肉测试员）。

它做两件事：① 跑既有的全部检查脚本；② 用人话写出 12 条验收句的判定。
任何一条失败 → 退出码 1。故意弄坏一处（例如把某张卡的「定义」删到 3 个字），
这个脚本必须报红 —— 它不报红就说明它没写对。

用法：  .venv/Scripts/python.exe scripts/accept.py [--quiet]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(ROOT, '.venv', 'Scripts', 'python.exe')
if not os.path.isfile(PY):
    PY = sys.executable


def run(args, cwd=None):
    p = subprocess.run(args, cwd=cwd or ROOT, capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    return p.returncode, (p.stdout or '') + (p.stderr or '')


def load(name):
    path = os.path.join(ROOT, 'data', name)
    if not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def check_handout_complete():
    d = load('handout.json') or {}
    chs = d.get('chapters') or []
    secs = [s for c in chs for s in (c.get('sections') or [])]
    empty = [s['title'] for s in secs if len((s.get('text') or '').strip()) < 50]
    ok = len(chs) >= 9 and len(secs) >= 50 and not empty
    return ok, '讲义 %d 章 / %d 节，空节 %d 个' % (len(chs), len(secs), len(empty))


def check_no_dead_links():
    d = load('handout.json') or {}
    ids = set()
    for c in d.get('chapters') or []:
        for s in c.get('sections') or []:
            ids.add(s['id'])
            for x in s.get('subs') or []:
                ids.add(x['id'])
    dead = []
    for c in d.get('chapters') or []:
        for s in c.get('sections') or []:
            for href in re.findall(r'href="#(sec-[^"]+|sub-[^"]+)"', s.get('html') or ''):
                if href not in ids:
                    dead.append(href)
    return not dead, '正文里的 §小节 引用 %s' % ('全部有效' if not dead else '有死链：%s' % dead[:5])


def check_cards_anchored():
    code, out = run([PY, os.path.join('scripts', 'check_content.py'), '--quiet'])
    return code == 0, '名词卡与代码对照卡挂节：' + ('通过' if code == 0 else out.strip().splitlines()[-1][:120])


def check_algebra_pages():
    d = load('algebra.json') or {}
    chs = d.get('chapters') or []
    thin = [c['title'] for c in chs
            if len(re.findall(r'[\u4e00-\u9fff]', ''.join((s.get('text') or '') for s in c.get('sections') or []))) < 800]
    return len(chs) == 8 and not thin, '线代 %d 篇，不足 800 字 %d 篇' % (len(chs), len(thin))


def check_syntax():
    py_files = glob.glob(os.path.join(ROOT, 'app', '*.py')) + glob.glob(os.path.join(ROOT, 'scripts', '*.py'))
    bad = []
    for f in py_files:
        code, out = run([PY, '-m', 'py_compile', f])
        if code != 0:
            bad.append(os.path.basename(f))
    js_files = glob.glob(os.path.join(ROOT, 'app', 'static', 'js', '*.js'))
    for f in js_files:
        code, out = run(['node', '--check', f])
        if code != 0:
            bad.append(os.path.basename(f))
    return not bad, '语法：%d 个 py + %d 个 js %s' % (len(py_files), len(js_files), '全部通过' if not bad else '有错：%s' % bad)


def check_generators():
    bad = []
    for name, args in [('terms', ['build_terms.py', '--check']),
                       ('code_refs', ['build_code_refs.py', '--check']),
                       ('handout', ['build_handout_content.py', '--check'])]:
        code, out = run([PY, os.path.join('scripts', args[0])] + args[1:])
        if code != 0:
            bad.append(name)
    return not bad, '生成层与手写层一致：%s' % ('通过' if not bad else '有漂移：%s' % bad)


def check_api_shape():
    """用临时库起一次服务，比对每个 GET 接口的返回形状（scripts/api_snapshot.json）。

    为什么放进验收：server.py 要拆成 repos/services/api，拆分时最容易「状态码/字段名悄悄变」——
    前端不报错，只显示空白。这条把形状钉住，漂了就红。快照在 --write 时重拍。
    """
    code, out = run([PY, os.path.join('scripts', 'snapshot_api.py'), '--check'])
    tail = [l for l in out.strip().splitlines() if l.strip()][-1:] or ['']
    return code == 0, tail[0]


def check_ui_wiring():
    code, out = run([PY, os.path.join('scripts', 'check_ui.py')])
    return code == 0, '界面自检：' + ('导航与视图一致、绑定目标都在' if code == 0
                                    else out.strip().splitlines()[-1][:120])


def check_formulas():
    checks = []
    for script in ('check_formulas.js', 'check_md_math.js'):
        code, out = run(['node', os.path.join('scripts', script)])
        checks.append((script, code == 0))
    bad = [n for n, ok in checks if not ok]
    return not bad, '公式渲染：%s' % ('全部通过' if not bad else '有错：%s' % bad)


def check_chapter_nav():
    code, out = run([PY, os.path.join('scripts', 'check_chapter_nav.py')])
    return code == 0, '章节切换与交互图：' + ('结构全绿' if code == 0 else out.strip().splitlines()[-1][:120])


def check_photo_export():
    """照片 + 实验数据能不能打包成完整的 zip（共享方式「发 exe + 发 zip」的那条腿）。"""
    code, out = run([PY, os.path.join('scripts', 'test_export.py'), '--quiet'])
    tail = [l for l in out.strip().splitlines() if l.strip()][-1:] or ['']
    return code == 0, '照片与数据打包：' + (tail[0] if code != 0 else (tail[0] or '通过'))


def check_docs_policy():
    code, out = run([PY, os.path.join('scripts', 'check_docs.py'), '--quiet'])
    lines = [l for l in out.strip().splitlines() if l.strip()]
    first = (lines[0] if lines else '').replace('[失败] ', '')
    return code == 0, '文档口径：' + ('只有一份使用说明、没有版本对比' if code == 0 else first[:120])


ITEMS = [
    ('讲义每一节都有正文', check_handout_complete),
    ('正文里的 §引用 没有死链', check_no_dead_links),
    ('名词卡都挂在真实小节上', check_cards_anchored),
    ('线代 8 篇且每篇够厚', check_algebra_pages),
    ('前后端语法零错误', check_syntax),
    ('生成层与手写层一致', check_generators),
    ('界面导航与绑定自洽', check_ui_wiring),
    ('接口形状没漂移', check_api_shape),
    ('公式全部渲染通过', check_formulas),
    ('章节切换与交互图结构', check_chapter_nav),
    ('照片与实验数据能打包导出', check_photo_export),
    ('文档只有一份使用说明', check_docs_policy),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--quiet', action='store_true')
    args = ap.parse_args()
    failed = 0
    for title, fn in ITEMS:
        try:
            ok, detail = fn()
        except Exception as e:  # noqa: BLE001
            ok, detail = False, '检查本身出错：%s' % e
        failed += 0 if ok else 1
        print('%s %-24s %s' % ('[通过]' if ok else '[失败]', title, detail))
    print('')
    if failed:
        print('[结论] %d 条没过 —— 改完再跑一次；不要靠肉眼点页面代替这一步。' % failed)
        return 1
    print('[结论] 全部通过。')
    return 0


if __name__ == '__main__':
    sys.exit(main())