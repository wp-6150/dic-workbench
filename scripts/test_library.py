# -*- coding: utf-8 -*-
"""资料库真浏览器验收（2026-12-22 修订）：页签 / 多层文件夹 / 上传 / 深链 / 侧栏拍照按钮 / 同步位置。

全程在隔离数据根里跑（DIC_DATA_ROOT=out/_test_tmp/libtest_<pid>，自己起 8101 端口的服务），
不碰真实 dic.db / 资料库 / data/settings.json；跑完关服务、删临时根目录。"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

from _browser import (ROOT, Checks, ensure_browser, ev, run_ops, say)

PORT = 8101
SHOTS = os.path.join(ROOT, 'out', '迭代46-资料库合并与四实验去重', 'evidence')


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


def main():
    os.makedirs(SHOTS, exist_ok=True)
    base = os.path.join(ROOT, 'out', '_test_tmp', 'libtest_%d' % os.getpid())
    if os.path.isdir(base):
        shutil.rmtree(base)
    os.makedirs(base)
    sample = os.path.join(ROOT, 'out', '_test_tmp', 'lib_upload_sample_%d.txt' % os.getpid())
    with open(sample, 'w', encoding='utf-8') as f:
        f.write('upload sample')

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
            raise SystemExit('[失败] 隔离服务 8101 没起来，看 %s' % log.name)
        with urllib.request.urlopen('http://127.0.0.1:%d/api/settings' % PORT, timeout=8) as r:
            st0 = json.loads(r.read().decode('utf-8'))
        c.add('隔离数据根生效：资料库根在临时目录里', os.path.abspath(st0.get('library_root', '')).startswith(os.path.abspath(base)), str(st0.get('library_root')))
        browser = ensure_browser()
        base_url = 'http://127.0.0.1:%d' % PORT
        url = base_url + '/#library!A'
        ops = [
            {'op': 'viewport', 'width': 1440, 'height': 900},
            {'op': 'goto', 'url': url, 'settle': 2600},
            {'op': 'reload', 'settle': 2600},
            {'op': 'eval', 'label': 'init', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));await w(1000);
                const tabs=[...document.querySelectorAll('.lib-tab')].map(b=>b.textContent.trim());
                const on=document.querySelector('.view.on');
                const pane=[...document.querySelectorAll('.lib-pane.on')].map(p=>p.getAttribute('data-lib-pane'));
                const nl=[...document.querySelectorAll('.nav-i')].map(b=>b.dataset.v);
                return JSON.stringify({tabs, view:on&&on.id, pane, title:(document.getElementById('vtitle')||{}).textContent, nav:nl});})()"""},
            {'op': 'eval', 'label': 'treeA', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));await w(700);
                const crumb=(document.getElementById('lib-crumb')||{}).textContent||'';
                const nodes=[...document.querySelectorAll('#lib-tree .lib-node')].map(b=>b.getAttribute('data-dir'));
                const rows=document.querySelectorAll('#lib-content tbody tr').length;
                return JSON.stringify({crumb, n:nodes.length, rows});})()"""},
            {'op': 'shot', 'path': os.path.join(SHOTS, '01-资料库-A-文件夹树.png')},
            {'op': 'eval', 'label': 'toAlg', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                document.querySelector('.lib-tab[data-lib-tab=\"algebra\"]').click(); await w(1800);
                const on=document.querySelector('.view.on');
                const pane=[...document.querySelectorAll('.lib-pane.on')].map(p=>p.getAttribute('data-lib-pane'));
                const tree=document.querySelectorAll('#alg-tree .hd-ch, #alg-tree .hd-sec').length;
                return JSON.stringify({hash:location.hash, view:on&&on.id, pane, tree});})()"""},
            {'op': 'eval', 'label': 'toHd', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                document.querySelector('.lib-tab[data-lib-tab=\"handout\"]').click(); await w(1600);
                const on=document.querySelector('.view.on');
                const pane=[...document.querySelectorAll('.lib-pane.on')].map(p=>p.getAttribute('data-lib-pane'));
                const tree=document.querySelectorAll('#hd-tree .hd-ch, #hd-tree .hd-sec').length;
                return JSON.stringify({hash:location.hash, view:on&&on.id, pane, tree});})()"""},
            {'op': 'shot', 'path': os.path.join(SHOTS, '02-资料库-讲义页签.png')},
            {'op': 'eval', 'label': 'toA', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                document.querySelector('.lib-tab[data-lib-tab=\"A\"]').click(); await w(1400);
                const first=[...document.querySelectorAll('#lib-tree .lib-node')].find(b=>/\//.test(b.getAttribute('data-dir')));
                if(first) first.click(); await w(600);
                return JSON.stringify({hash:location.hash, crumb:(document.getElementById('lib-crumb')||{}).textContent||''});})()"""},
            {'op': 'reload', 'settle': 2600},
            {'op': 'eval', 'label': 'afterReload', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));await w(1200);
                const crumb=(document.getElementById('lib-crumb')||{}).textContent||'';
                return JSON.stringify({hash:location.hash, crumb});})()"""},
            {'op': 'eval', 'label': 'rootBack', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const c=document.querySelector('#lib-crumb button'); if(c) c.click(); await w(700);
                return JSON.stringify({crumb:(document.getElementById('lib-crumb')||{}).textContent||''});})()"""},
            {'op': 'eval', 'label': 'mkdir', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                window.prompt=()=> '自检子文件夹'; document.getElementById('lib-mkdir').click(); await w(1400);
                const nodes=[...document.querySelectorAll('#lib-tree .lib-node')].map(b=>b.getAttribute('data-dir'));
                return JSON.stringify({nodes});})()"""},
            {'op': 'eval', 'label': 'enter', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const n=[...document.querySelectorAll('#lib-tree .lib-node')].find(b=>/自检子文件夹$/.test(b.getAttribute('data-dir')));
                if(n) n.click(); await w(700);
                return JSON.stringify({crumb:(document.getElementById('lib-crumb')||{}).textContent||'', hash:location.hash});})()"""},
            {'op': 'setFiles', 'sel': '#lib-file', 'files': [sample], 'settle': 2600},
            {'op': 'eval', 'label': 'afterUp', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));await w(800);
                const txt=(document.getElementById('lib-content')||{}).textContent||'';
                return JSON.stringify({has:txt.indexOf('lib_upload_sample')>=0, txt:txt.slice(0,120)});})()"""},
            {'op': 'eval', 'label': 'del', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                window.confirm=()=>true;
                const b=[...document.querySelectorAll('#lib-content [data-del]')].find(x=>/lib_upload_sample/.test(x.getAttribute('data-del')));
                if(!b) return JSON.stringify({err:'no-del-btn'});
                b.click(); await w(1400);
                const txt=(document.getElementById('lib-content')||{}).textContent||'';
                return JSON.stringify({still:txt.indexOf('lib_upload_sample')>=0});})()"""},
            {'op': 'shot', 'path': os.path.join(SHOTS, '03-资料库-新建文件夹并上传.png')},
            {'op': 'eval', 'label': 'rmdir', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const crumb=document.querySelector('#lib-crumb button'); if(crumb) crumb.click(); await w(600);
                const rm=[...document.querySelectorAll('#lib-content [data-rmdir]')].find(x=>/自检子文件夹$/.test(x.getAttribute('data-rmdir')));
                if(!rm) return JSON.stringify({err:'no-rmdir-btn'});
                rm.click(); await w(1400);
                const nodes=[...document.querySelectorAll('#lib-tree .lib-node')].map(b=>b.getAttribute('data-dir'));
                return JSON.stringify({gone: !nodes.some(x=>/自检子文件夹$/.test(x))});})()"""},
            {'op': 'goto', 'url': base_url + '/#library', 'settle': 1600},
            {'op': 'reload', 'settle': 2400},
            {'op': 'eval', 'label': 'bareLibrary', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));await w(900);
                const on=document.querySelector('.view.on');
                const pane=[...document.querySelectorAll('.lib-pane.on')].map(p=>p.getAttribute('data-lib-pane'));
                const parts=document.querySelectorAll('#hd-main .hd-part').length;
                return JSON.stringify({hash:location.hash, view:on&&on.id, pane, parts, cv:window.currentView&&window.currentView()});})()"""},
            {'op': 'eval', 'label': 'syncModal', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                document.getElementById('lib-sync-btn').click(); await w(900);
                const m=document.getElementById('sync-mask');
                const open=m.classList.contains('on');
                const lib=(document.getElementById('sync-lib')||{}).value||'';
                m.dispatchEvent(new MouseEvent('click',{bubbles:true})); await w(300);
                const closedByMask=!m.classList.contains('on');
                return JSON.stringify({open, lib, closedByMask});})()"""},
            {'op': 'shot', 'path': os.path.join(SHOTS, '04-资料库-同步位置弹层.png')},
            {'op': 'goto', 'url': base_url + '/#overview', 'settle': 1800},
            {'op': 'eval', 'label': 'capBtn', 'await': True, 'js': """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const b=document.getElementById('nav-capture-btn');
                const old=document.getElementById('ov-capture-btn');
                if(!b) return JSON.stringify({err:'no-btn'});
                const r=b.getBoundingClientRect();
                const oldF=window.fetch, oldO=window.open, got={calls:[]};
                function mkWin(){ return {closed:false, location:{ set href(v){ got.calls.push('nav:'+v); } }}; }
                window.open=function(u){ got.calls.push('open:'+u); return mkWin(); };
                window.fetch=function(u,o){ if(String(u).indexOf('/api/capture/start')>=0){ got.calls.push('fetch'); return Promise.resolve({ok:true,status:200,json:function(){return Promise.resolve({ok:true,already:false,port_busy:true,url:'http://127.0.0.1:8321/'});}}); } return oldF.apply(this,arguments); };
                b.click(); await w(600);
                got.msg1=(document.getElementById('nav-capture-msg')||{}).textContent||'';
                window.fetch=function(u,o){ if(String(u).indexOf('/api/capture/start')>=0){ got.calls.push('fetch-busy'); return Promise.resolve({ok:true,status:200,json:function(){return Promise.resolve({ok:false,port_busy:true,error:'端口 8321 已被占用 —— 采集台可能已经在别的窗口里跑着',url:'http://127.0.0.1:8321'});}}); } return oldF.apply(this,arguments); };
                b.click(); await w(600);
                got.msg2=(document.getElementById('nav-capture-msg')||{}).textContent||'';
                window.fetch=oldF; window.open=oldO;
                return JSON.stringify({hasOld:!!old, h:Math.round(r.height), w:Math.round(r.width), cls:b.className, text:b.textContent.trim(), inNav:!!b.closest('.nav'), got});})()"""},
            {'op': 'shot', 'path': os.path.join(SHOTS, '05-侧栏-启动拍照程序按钮.png')},
        ]
        res = run_ops(ops)
        page_errors = res.get('pageErrors') or []
        init = json.loads(ev(res, 'init') or '{}')
        tabs = init.get('tabs') or []
        c.add('资料库页签：讲义｜线代｜A/B/C（带全称）', len(tabs) == 5 and tabs[0] == '讲义' and tabs[1] == '线代' and tabs[2].startswith('A ') and tabs[3].startswith('B ') and tabs[4].startswith('C '), str(tabs))
        c.add('主区是资料库、A 页签文件面板打开', init.get('view') == 'v-library' and init.get('pane') == ['files'], str(init.get('pane')))
        c.add('侧栏 7 项（总览/资料库/实验一~五），无三人提交区', init.get('nav') == ['overview', 'library', 'lab1', 'lab2', 'lab3', 'lab4', 'lab5'], str(init.get('nav')))
        ta = json.loads(ev(res, 'treeA') or '{}')
        c.add('A 分类渲染文件夹树与文件', ta.get('crumb', '').startswith('A-立体视觉标定与三维重建') and (ta.get('n') or 0) >= 2 and (ta.get('rows') or 0) >= 1, str(ta))
        al = json.loads(ev(res, 'toAlg') or '{}')
        c.add('切到线代：仍是资料库视图、线代面板显示、目录树有内容', al.get('view') == 'v-library' and al.get('pane') == ['algebra'] and (al.get('tree') or 0) > 0, str(al))
        hd = json.loads(ev(res, 'toHd') or '{}')
        c.add('切到讲义：仍是资料库视图、讲义面板显示、目录树有内容', hd.get('view') == 'v-library' and hd.get('pane') == ['handout'] and (hd.get('tree') or 0) > 0, str(hd))
        toa = json.loads(ev(res, 'toA') or '{}')
        c.add('点 A 页签并进入子文件夹：地址栏写入该层', '!A/' in __import__('urllib.parse', fromlist=['unquote']).unquote(toa.get('hash') or '') and '/' in (toa.get('crumb') or ''), str(toa))
        ar = json.loads(ev(res, 'afterReload') or '{}')
        c.add('子文件夹里刷新（F5）仍停在该层', ar.get('crumb') == toa.get('crumb') and '!A/' in __import__('urllib.parse', fromlist=['unquote']).unquote(ar.get('hash') or ''), str(ar))
        rb = json.loads(ev(res, 'rootBack') or '{}')
        c.add('面包屑点回分类根', rb.get('crumb') == 'A-立体视觉标定与三维重建', str(rb))
        mk = json.loads(ev(res, 'mkdir') or '{}')
        c.add('新建文件夹出现在树里', any(str(x).endswith('自检子文件夹') for x in (mk.get('nodes') or [])), str(mk))
        en = json.loads(ev(res, 'enter') or '{}')
        c.add('点文件夹进入它（面包屑走到新层）', '自检子文件夹' in (en.get('crumb') or ''), str(en))
        up = json.loads(ev(res, 'afterUp') or '{}')
        c.add('上传到当前文件夹后列表里出现', up.get('has') is True, up.get('txt'))
        dd = json.loads(ev(res, 'del') or '{}')
        c.add('页面上删除文件后它消失', dd.get('still') is False, str(dd))
        rm = json.loads(ev(res, 'rmdir') or '{}')
        c.add('删除空文件夹后它从树里消失', rm.get('gone') is True, str(rm))
        bl = json.loads(ev(res, 'bareLibrary') or '{}')
        c.add('无锚点 #library 刷新：资料库 + 讲义正文真渲染', bl.get('view') == 'v-library' and bl.get('pane') == ['handout'] and (bl.get('parts') or 0) > 0 and bl.get('cv') == 'handout', str(bl))
        sm = json.loads(ev(res, 'syncModal') or '{}')
        c.add('同步位置弹层打开并回填资料库根', sm.get('open') is True and os.path.abspath(sm.get('lib') or '') == os.path.abspath(st0.get('library_root', '')), str(sm))
        c.add('点遮罩能关掉同步位置弹层', sm.get('closedByMask') is True, str(sm))
        cb = json.loads(ev(res, 'capBtn') or '{}')
        c.add('侧栏有醒目「启动拍照程序」按钮（总览页那个旧位置已撤）', cb.get('inNav') is True and cb.get('hasOld') is False and (cb.get('h') or 0) >= 32 and 'primary' in (cb.get('cls') or '') and '启动拍照程序' in (cb.get('text') or ''), str({k: cb.get(k) for k in ('inNav','hasOld','h','w','cls','text')}))
        g = cb.get('got') or {}
        calls = g.get('calls') or []
        c.add('点了先同步开新窗口（保住点击手势，不被弹窗拦截），调启动接口后把窗口导向拍照页', calls[:3] == ['open:about:blank', 'fetch', 'nav:http://127.0.0.1:8321/'], str(calls))
        c.add('采集台已在别处跑着（端口被占）时也直接打开拍照页、不报错', calls[3:6] == ['open:about:blank', 'fetch-busy', 'nav:http://127.0.0.1:8321'] and '已经在运行' in (g.get('msg2') or ''), str(calls[3:]) + ' msg=' + str(g.get('msg2')))
        c.add('控制台零报错', not page_errors, '报错 %d 条：%s' % (len(page_errors), str(page_errors)[:200]))
        say('[截图] %s' % SHOTS)
        return c.summary()
    finally:
        try: os.remove(sample)
        except OSError: pass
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
