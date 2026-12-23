# -*- coding: utf-8 -*-
"""API · 实验内容：真实数据摘要与结论报告的读写。

默认稿在只读资源 app/static/report/ 下（labN-summary.html / labN.html）；
用户在页面上直接改过的稿子存到可写目录 `数据/实验内容/`，不覆盖默认稿；
点「恢复默认」就删掉改稿，重新读默认稿。改稿可以带图片标签，但脚本与内联事件会被清掉。
"""
from __future__ import annotations

import os
import re

import paths
from common import _err

IDS = ('lab1', 'lab2', 'lab3', 'lab4', 'lab5')
DEFAULT_DIR = os.path.join(paths.STATIC, 'report')
CUSTOM_DIR = os.path.join(paths.APP_ROOT, '数据', '实验内容')
PARTS = {
    'summary': ('-summary.html', '-summary.html', 20000, '数据摘要'),
    'report': ('-report.html', '.html', 300000, '结论报告'),
}


def _args(exp_id, part=None):
    if exp_id not in IDS:
        raise _err(404, '没有这个实验', '只能是实验一至实验五（lab1 / lab2 / lab3 / lab4 / lab5）')
    if part is None:
        return None
    if part not in PARTS:
        raise _err(404, '没有这部分内容', '只能改「摘要」或「结论报告」')
    custom_suffix, default_suffix, _, _ = PARTS[part]
    return (os.path.join(CUSTOM_DIR, exp_id + custom_suffix),
            os.path.join(DEFAULT_DIR, exp_id + default_suffix))


def _read(path):
    try:
        with open(path, encoding='utf-8') as f:
            return f.read()
    except OSError:
        return ''


def _clean(html):
    s = str(html or '')
    s = re.sub(r'(?is)<script\b[^>]*>.*?</script>', '', s)
    s = re.sub(r"(?is)\son[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", '', s)
    s = re.sub(r'(?i)javascript:', '', s)
    return s.strip()


def api_experiment_content_get(exp_id: str):
    _args(exp_id)
    out = {'ok': True}
    for part in PARTS:
        custom, default = _args(exp_id, part)
        is_custom = os.path.isfile(custom)
        out[part] = _read(custom) if is_custom else _read(default)
        out[part + '_custom'] = is_custom
    return out


def api_experiment_content_save(exp_id: str, payload: dict):
    _args(exp_id)
    payload = payload or {}
    saved = []
    for part in PARTS:
        if part not in payload:
            continue
        custom, _default, maxlen, label = PARTS[part]
        html = _clean(payload.get(part))
        if not html:
            raise _err(400, '%s不能为空' % label, '至少保留标题和正文再保存')
        if len(html) > maxlen:
            raise _err(400, '%s太长了（%d 字节，上限 %d）' % (label, len(html), maxlen), '删减一些内容再保存')
        os.makedirs(CUSTOM_DIR, exist_ok=True)
        cp = os.path.join(CUSTOM_DIR, exp_id + PARTS[part][0])
        with open(cp, 'w', encoding='utf-8') as f:
            f.write(html)
        saved.append(part)
    if not saved:
        raise _err(400, '没有要保存的内容', '至少提交数据摘要或结论报告之一')
    return {'ok': True, 'saved': saved}


def api_experiment_content_reset(exp_id: str, part: str):
    _args(exp_id, part)
    custom, _default = _args(exp_id, part)
    try:
        if os.path.isfile(custom):
            os.remove(custom)
    except OSError as e:
        raise _err(500, '恢复默认失败：%s' % e, '检查 数据/实验内容 目录能不能写') from e
    return {'ok': True, 'part': part}


def register(app) -> None:
    app.get('/api/experiment/{exp_id}/content')(api_experiment_content_get)
    app.post('/api/experiment/{exp_id}/content')(api_experiment_content_save)
    app.delete('/api/experiment/{exp_id}/content/{part}')(api_experiment_content_reset)
