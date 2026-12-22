# -*- coding: utf-8 -*-
"""体验小队问题修复的真浏览器回归（2026-12-22）：在隔离数据根里跑（8102 端口），不碰真实数据。

覆盖：名词链接报错 / 线代冷启动 § 链接 / 返回条 / 旧的已删地址回落 / 实验一取消按钮与照片分组 /
      方案附件按钮 / 提意见不再报错 / 卡片对齐 / 侧栏点资料库落回讲义 / 隔离副本新建照片分组不写真实目录。"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

from _browser import (ROOT, Checks, ensure_browser, ev, run_ops, say)

PORT = 8102
SHOTS = os.path.join(ROOT, 'out', '迭代46-资料库合并与四实验去重', 'evidence')
REAL_RUNS = os.path.join(ROOT, '数据', 'runs')


def wait_http(url, seconds=45):
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def call(base, path, method='GET', body=None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode('utf-8') or 'null')
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode('utf-8') or 'null')
        except Exception:
            return e.code, None


def main():
    os.makedirs(SHOTS, exist_ok=True)
    base = os.path.join(ROOT, 'out', '_test_tmp', 'fixtest_%d' % os.getpid())
    if os.path.isdir(base):
        shutil.rmtree(base)
    os.makedirs(base)
    env = dict(os.environ, DIC_DATA_ROOT=base, PYTHONIOENCODING='utf-8')
    py = os.path.join(ROOT, '.venv', 'Scripts', 'python.exe')
    if not os.path.isfile(py):
        py = sys.executable
    log = open(os.path.join(base, 'server.log'), 'w', encoding='utf-8')
    proc = subprocess.Popen([py, 'app/server.py', '--port', str(PORT)], cwd=ROOT, env=env,
                            stdout=log, stderr=subprocess.STDOUT)
    browser = None
    c = Checks()
    try:
        if not wait_http('http://127.0.0.1:%d/api/settings' % PORT):
            raise SystemExit('[失败] 隔离服务 8102 没起来')
        browser = ensure_browser()
        U = 'http://127.0.0.1:%d' % PORT
        ops = [
            {'op': 'viewport', 'width': 1440, 'height': 900},
            {'op': 'goto', 'url': U + '/#handout!sec-3.1', 'settle': 3000},
            {'op': 'eval', 'label': 'termClick', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));await w(700);
                const before=location.hash;
                const a=[...document.querySelectorAll('#hd-main a')].find(x=>/^#term-/.test(x.getAttribute('href')||''));
                if(!a) return JSON.stringify({err:'no-term-link'});
                a.click(); await w(1500);
                const ret=document.querySelector('#hd-main .hd-ret');
                return JSON.stringify({before, after:location.hash, ret:ret&&ret.textContent});})()"""},
            {'op': 'eval', 'label': 'placeholderGone', 'await': True, 'js': """(async()=>{
                const t=(document.getElementById('hd-main')||{}).textContent||'';
                const vsub=(document.getElementById('vsub')||{}).textContent||'';
                return JSON.stringify({hasHint:t.indexOf('这是本章第一节')>=0, vsub});})()"""},
            {'op': 'goto', 'url': U + '/#algebra!L01-what', 'settle': 1200},
            {'op': 'reload', 'settle': 2800},
            {'op': 'eval', 'label': 'algCold', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));await w(900);
                const a=[...document.querySelectorAll('#alg-main a')].find(x=>/^#sec-/.test(x.getAttribute('href')||''));
                if(!a) return JSON.stringify({err:'no-sec-link'});
                const want=a.getAttribute('href');
                a.click(); await w(2200);
                const ret=document.querySelector('#hd-main .hd-ret');
                const sec=document.getElementById(want.slice(1));
                return JSON.stringify({want, hash:location.hash, ret:ret&&ret.textContent, secFound:!!sec});})()"""},
            {'op': 'eval', 'label': 'retBack', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const b=document.querySelector('#hd-main .hd-ret'); if(!b) return JSON.stringify({err:'no-ret'});
                b.click(); await w(1800);
                const pane=[...document.querySelectorAll('.lib-pane.on')].map(p=>p.getAttribute('data-lib-pane'));
                return JSON.stringify({hash:location.hash, pane});})()"""},
            {'op': 'goto', 'url': U + '/#handout!sec-3.1', 'settle': 2200},
            {'op': 'eval', 'label': 'toAlgL01', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const a=[...document.querySelectorAll('#hd-main a')].find(x=>/^#L\d{2}/.test(x.getAttribute('href')||''));
                if(!a) return JSON.stringify({err:'no-L-link'});
                a.click(); await w(1800);
                const back=document.querySelector('#alg-main .hd-back');
                return JSON.stringify({hash:location.hash, back:back&&back.textContent});})()"""},
            {'op': 'eval', 'label': 'backToHand', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const b=document.querySelector('#alg-main .hd-back'); if(!b) return JSON.stringify({err:'no-back'});
                b.click(); await w(1600);
                const pane=[...document.querySelectorAll('.lib-pane.on')].map(p=>p.getAttribute('data-lib-pane'));
                return JSON.stringify({hash:location.hash, pane});})()"""},
            {'op': 'goto', 'url': U + '/#algebra', 'settle': 1800},
            {'op': 'eval', 'label': 'navLibFromAlg', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                document.querySelector('.nav-i[data-v=\"library\"]').click(); await w(1600);
                const pane=[...document.querySelectorAll('.lib-pane.on')].map(p=>p.getAttribute('data-lib-pane'));
                return JSON.stringify({hash:location.hash, pane});})()"""},
            {'op': 'goto', 'url': U + '/#docs', 'settle': 1200},
            {'op': 'reload', 'settle': 2400},
            {'op': 'eval', 'label': 'legacyHash', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));await w(900);
                const on=document.querySelector('.view.on');
                const pane=[...document.querySelectorAll('.lib-pane.on')].map(p=>p.getAttribute('data-lib-pane'));
                const parts=document.querySelectorAll('#hd-main .hd-part').length;
                return JSON.stringify({view:on&&on.id, pane, parts, title:(document.getElementById('vtitle')||{}).textContent});})()"""},
            {'op': 'goto', 'url': U + '/#lab1', 'settle': 2400},
            {'op': 'eval', 'label': 'lab1', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                document.getElementById('lab-tab-data-lab1').click(); await w(900);
                const pane=document.getElementById('lab-pane-data-lab1');
                const txt=(pane||{}).textContent||'';
                const sc=document.getElementById('summary-cancel-lab1');
                const rc=document.getElementById('report-cancel-lab1');
                const disp=el=>el?getComputedStyle(el).display:'none-el';
                return JSON.stringify({hasPhotoGroups:txt.indexOf('照片与分组')>=0, hasPhotoBtn:!!document.getElementById('cap-new-lab1'),
                  summaryCancel:disp(sc), reportCancel:disp(rc), headBadge:(document.querySelector('.lab-head .badge')||{}).textContent||''});})()"""},
            {'op': 'shot', 'path': os.path.join(SHOTS, '06-修复-实验一数据页.png')},
            {'op': 'goto', 'url': U + '/#lab2', 'settle': 2400},
            {'op': 'eval', 'label': 'lab2file', 'await': True, 'js': """(async()=>{
                const inp=document.getElementById('lab-file-in-lab2');
                return JSON.stringify({exists:!!inp, styled:!!(inp&&inp.closest('label.btn'))});})()"""},
            {'op': 'eval', 'label': 'fb', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                document.getElementById('fb-open').click(); await w(500);
                document.getElementById('fb-task').value='回归测试';
                document.getElementById('fb-observed').value='这是回归测试写的一条反馈，用来确认提交后不会报错';
                document.getElementById('fb-save').click(); await w(1200);
                const m=document.getElementById('fb-mask');
                return JSON.stringify({closed:!m.classList.contains('on'), hint:(document.getElementById('fb-hint')||{}).textContent||''});})()"""},
            {'op': 'goto', 'url': U + '/#overview', 'settle': 2000},
            {'op': 'eval', 'label': 'align', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));await w(600);
                const tops=[...document.querySelectorAll('#ov-parts .card')].map(c=>Math.round(c.getBoundingClientRect().top));
                return JSON.stringify({tops});})()"""},
            {'op': 'shot', 'path': os.path.join(SHOTS, '07-修复-总览卡片对齐与侧栏按钮.png')},
        ]
        res = run_ops(ops)
        perr = res.get('pageErrors') or []
        tc = json.loads(ev(res, 'termClick') or '{}')
        c.add('讲义里点名词链接：不报错、跳到该名词所在的小节', (not tc.get('err')) and str(tc.get('after', '')).startswith('#handout!sec-') and tc.get('after') != tc.get('before'), str(tc))
        pg = json.loads(ev(res, 'placeholderGone') or '{}')
        c.add('「这是本章第一节」占位字与顶栏统计字都已去掉', pg.get('hasHint') is False and (pg.get('vsub') or '') == '', str(pg))
        ac = json.loads(ev(res, 'algCold') or '{}')
        c.add('冷启动线代点讲义 § 链接：跳去讲义对应节、带「返回线代」条', str(ac.get('hash', '')).startswith('#handout!sec-') and '线代' in (ac.get('ret') or '') and ac.get('secFound') is True, str(ac))
        rb = json.loads(ev(res, 'retBack') or '{}')
        c.add('点返回条回到线代', str(rb.get('hash', '')).startswith('#algebra!') and rb.get('pane') == ['algebra'], str(rb))
        tl = json.loads(ev(res, 'toAlgL01') or '{}')
        c.add('讲义点进线代具体小节：出现「返回讲义」条', str(tl.get('hash', '')).startswith('#algebra!') and '讲义' in (tl.get('back') or ''), str(tl))
        bh = json.loads(ev(res, 'backToHand') or '{}')
        c.add('点返回条回到讲义', str(bh.get('hash', '')).startswith('#handout!') and bh.get('pane') == ['handout'], str(bh))
        nl = json.loads(ev(res, 'navLibFromAlg') or '{}')
        c.add('线代页签时点侧栏「资料库」：落回讲义页签', nl.get('pane') == ['handout'], str(nl))
        lg = json.loads(ev(res, 'legacyHash') or '{}')
        c.add('旧的已删地址 #docs 不再空白：回落默认页（资料库·讲义）', lg.get('view') == 'v-library' and lg.get('pane') == ['handout'] and (lg.get('parts') or 0) > 0 and lg.get('title') == '资料库', str(lg))
        l1 = json.loads(ev(res, 'lab1') or '{}')
        c.add('实验一数据页不再有照片与分组', l1.get('hasPhotoGroups') is False and l1.get('hasPhotoBtn') is False, str(l1))
        c.add('未编辑时取消按钮真的藏起来了', l1.get('summaryCancel') == 'none' and l1.get('reportCancel') == 'none', str({k: l1.get(k) for k in ('summaryCancel', 'reportCancel')}))
        c.add('实验页头不再重复实验名（双冒号徽标已换）', '记录：' not in (l1.get('headBadge') or ''), str(l1.get('headBadge')))
        l2 = json.loads(ev(res, 'lab2file') or '{}')
        c.add('方案附件是统一风格的「选择文件」按钮（原生控件已隐藏）', l2.get('exists') is True and l2.get('styled') is True, str(l2))
        fb = json.loads(ev(res, 'fb') or '{}')
        c.add('提意见提交成功、弹层关闭、不再报 renderFeedback 错', fb.get('closed') is True and 'renderFeedback' not in (fb.get('hint') or ''), str(fb))
        al = json.loads(ev(res, 'align') or '{}')
        tops = al.get('tops') or []
        c.add('总览三张卡片在同一水平线', len(tops) == 3 and len(set(tops)) == 1, str(tops))
        c.add('控制台零报错', not perr, '报错 %d 条：%s' % (len(perr), str(perr)[:300]))

        # ---- 隔离：新建照片分组必须落在临时根目录，不写仓库真实 数据/runs ----
        real_before = set(os.listdir(REAL_RUNS)) if os.path.isdir(REAL_RUNS) else set()
        st, labs = call(U, '/api/labs')
        lab1 = next((l for l in (labs or []) if '角点识别' in (l.get('name') or '')), None)
        cid = None
        if lab1:
            code_c, created = call(U, '/api/labs/%s/captures' % lab1['id'], 'POST', {'board_cols': 9, 'board_rows': 6, 'square_mm': 25})
            cid = (created or {}).get('id')
            dl = (created or {}).get('dir_l') or ''
            c.add('隔离副本里新建照片分组落在临时数据根内', code_c == 200 and os.path.abspath(dl).startswith(os.path.abspath(base)), '%s %s' % (code_c, dl))
        real_after = set(os.listdir(REAL_RUNS)) if os.path.isdir(REAL_RUNS) else set()
        c.add('仓库真实的 数据/runs 没有被写入', real_after == real_before, '新增：%s' % sorted(real_after - real_before))
        if cid:
            call(U, '/api/labs/captures/%s' % cid, 'DELETE')
        say('[截图] %s' % SHOTS)
        return c.summary()
    finally:
        if browser is not None:
            browser.terminate()
        try:
            proc.terminate(); proc.wait(timeout=5)
        except Exception:
            try: proc.kill()
            except Exception: pass
        try: log.close()
        except Exception: pass
        try: shutil.rmtree(base)
        except OSError: pass


if __name__ == '__main__':
    sys.exit(main())
