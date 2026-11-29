#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""阅读形态的真浏览器验收（2026-11-29 改成「整章连续 + 左侧章节联动」之后补的）。

为什么要有这一条：scripts/check_chapter_nav.py 只查代码里有没有那几个关键字，
它证明不了「点左边 3.3，右边真的停在 3.3」。这次改出来的两个缺陷（路由把滚动拽回页顶、
章首按钮读成章末的节）都只在真浏览器里现形，静态检查当时是全绿的。

守的是用户看得见的三件事：
  1. 右边一次铺开整章，左边点到哪节就停在哪节（落点不被顶栏盖住）；
  2. 滚动时左边的「节」与它所在的「章」同时高亮；
  3. 跨章：章末继续下滚进下一章、章首继续上滚回上一章末；
     附录不混进正文，第 4 章读完停住。

用法（自己会拉起服务和浏览器，跑完收摊）：
    .venv/Scripts/python.exe scripts/test_reading.py
退出码 0 = 全过；1 = 有断言失败；控制台报错也算失败。
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT_WEB = 8000
PORT_CDP = 9333
VIEW_W, VIEW_H = 1764, 922
SHOTS = os.path.join(ROOT, "out", "迭代24-体验与编辑", "evidence", "reading")
EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def say(msg):
    print(msg)
    sys.stdout.flush()


class Checks:
    def __init__(self):
        self.items = []

    def add(self, name, passed, detail=""):
        self.items.append((name, bool(passed), detail))
        say("  %s %s%s" % ("[通过]" if passed else "[失败]", name,
                           ("  —— " + detail) if detail else ""))

    def summary(self):
        bad = [x for x in self.items if not x[1]]
        say("")
        say("[小结] 通过 %d 条，失败 %d 条" % (len(self.items) - len(bad), len(bad)))
        return 0 if not bad else 1


def port_open(port):
    s = socket.socket()
    s.settimeout(0.4)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def wait_http(url, seconds=25):
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def ensure_server():
    if port_open(PORT_WEB):
        say("[服务] 已在 127.0.0.1:%d 上跑" % PORT_WEB)
        return None
    say("[服务] 没在跑，自己起一个（跑完关掉）")
    py = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
    if not os.path.isfile(py):
        py = sys.executable
    log = open(os.path.join(tempfile.gettempdir(), "dic-test-server.log"), "w", encoding="utf-8")
    proc = subprocess.Popen([py, "app/server.py", "--port", str(PORT_WEB)], cwd=ROOT,
                            stdout=log, stderr=subprocess.STDOUT)
    if not wait_http("http://127.0.0.1:%d/" % PORT_WEB):
        proc.terminate()
        raise SystemExit("[失败] 服务起不来，看 %s" % log.name)
    return proc


def edge_exe():
    for p in EDGE_CANDIDATES:
        if os.path.isfile(p):
            return p
    return None


def ensure_browser():
    if port_open(PORT_CDP):
        say("[浏览器] CDP %d 端口已开，复用" % PORT_CDP)
        return None
    exe = edge_exe()
    if not exe:
        raise SystemExit("[失败] 找不到 msedge.exe")
    profile = os.path.join(tempfile.gettempdir(), "dic-test-edge-%d" % int(time.time()))
    say("[浏览器] 起无头 Edge（临时 profile）")
    proc = subprocess.Popen([exe, "--headless=new", "--disable-gpu",
                             "--remote-debugging-port=%d" % PORT_CDP,
                             "--user-data-dir=" + profile, "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + 20
    while time.time() < end and not port_open(PORT_CDP):
        time.sleep(0.3)
    if not port_open(PORT_CDP):
        proc.terminate()
        raise SystemExit("[失败] 无头 Edge 没起来")
    return proc


def run_ops(ops):
    cfg = {"port": PORT_CDP, "ops": ops}
    path = os.path.join(tempfile.gettempdir(), "dic-reading-ops.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False)
    r = subprocess.run(["node", os.path.join(ROOT, "scripts", "cdp.js"), path],
                       cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0 or not r.stdout.strip():
        raise SystemExit("[失败] cdp.js 跑不动：%s\n%s" % (r.stdout[-800:], r.stderr[-800:]))
    return json.loads(r.stdout)


def ev(res, label):
    """res 是 cdp.js 的一整包 {results, pageErrors}；按 label 取回页面里返回值。"""
    results = res.get("results") if isinstance(res, dict) else res
    for x in results or []:
        if x.get("op") == "eval" and x.get("label") == label:
            return x.get("value")
    return None


JS_CHAPTER = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));await w(600);
const parts=[...document.querySelectorAll('#hd-main .hd-part')].map(p=>p.id);
return JSON.stringify({parts, title:(document.getElementById('vtitle')||{}).textContent,
treeX:Math.round(document.getElementById('hd-tree').getBoundingClientRect().x)});})()"""

JS_CLICK = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
const a=[...document.querySelectorAll('#hd-tree .hd-sec')].find(x=>x.textContent.includes('3.3'));
if(!a) return JSON.stringify({err:'meiyou'});
a.click(); await w(2400);
const el=document.getElementById('sec-3.3');
const on=document.querySelector('#hd-tree .hd-sec.on');
const ch=document.querySelector('#hd-tree .hd-ch.on');
return JSON.stringify({top:Math.round(el.getBoundingClientRect().top), hash:location.hash,
on:on&&on.textContent.trim(), ch:ch&&ch.textContent.trim()});})()"""

JS_SPY = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
const p=[...document.querySelectorAll('#hd-main .hd-part')];
p[6].scrollIntoView(); await w(700);
const on=document.querySelector('#hd-tree .hd-sec.on');
return JSON.stringify({target:p[6].id, on:on&&on.getAttribute('data-sec')});})()"""

JS_DOWN = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
window.scrollTo(0,document.documentElement.scrollHeight); await w(400);
const before=location.hash;
for(let i=0;i<3;i++){window.dispatchEvent(new WheelEvent('wheel',{deltaY:120,bubbles:true,cancelable:true}));await w(90);}
await w(1200);
return JSON.stringify({before, after:location.hash});})()"""

JS_UP = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
window.scrollTo(0,0); await w(500);
const before=location.hash;
for(let i=0;i<4;i++){window.dispatchEvent(new WheelEvent('wheel',{deltaY:-140,bubbles:true,cancelable:true}));await w(90);}
await w(1200);
const atBottom=Math.round(window.scrollY+window.innerHeight)>=Math.round(document.documentElement.scrollHeight)-12;
const firstPart=(document.querySelector('#hd-main .hd-part')||{}).id;
const chOn=document.querySelector('#hd-tree .hd-ch.on');
return JSON.stringify({before, after:location.hash, atBottom, firstPart,
chOn:chOn&&chOn.textContent.trim()});})()"""

JS_APX = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
location.hash='#handout!sec-1.1'; await w(1400);
const closed0=!!document.querySelector('#hd-tree .hd-apbox.closed');
const grp=document.querySelector('#hd-tree .hd-grp');
if(!grp) return JSON.stringify({err:'no-group'});
grp.click(); await w(500);
const closed1=!!document.querySelector('#hd-tree .hd-apbox.closed');
const rows=document.querySelectorAll('#hd-tree .hd-apbox .hd-ch').length;
return JSON.stringify({closed0, closed1, rows});})()"""

JS_LAST = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
location.hash='#handout!sec-4.9'; await w(1600);
const b=document.querySelector('#hd-main .hd-next');
const end=document.querySelector('#hd-main .hd-end');
return JSON.stringify({btn:b&&b.textContent, disabled:!!(b&&b.disabled), end:end&&end.textContent});})()"""


def main():
    os.makedirs(SHOTS, exist_ok=True)
    server = ensure_server()
    browser = ensure_browser()
    c = Checks()
    try:
        url = "http://127.0.0.1:%d/?v=reading-test#handout!sec-2.1" % PORT_WEB
        ops = [
            {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
            {"op": "goto", "url": url, "settle": 2500},
            {"op": "reload", "settle": 3500},
            {"op": "eval", "label": "chapter", "await": True, "js": JS_CHAPTER},
            {"op": "shot", "path": os.path.join(SHOTS, "01-整章铺开.png")},
            {"op": "eval", "label": "click_sec", "await": True, "js": JS_CLICK},
            {"op": "shot", "path": os.path.join(SHOTS, "02-点节落点与高亮.png")},
            {"op": "eval", "label": "spy", "await": True, "js": JS_SPY},
            {"op": "shot", "path": os.path.join(SHOTS, "03-滚动联动.png")},
            {"op": "eval", "label": "down", "await": True, "js": JS_DOWN},
            {"op": "eval", "label": "up", "await": True, "js": JS_UP},
            {"op": "shot", "path": os.path.join(SHOTS, "04-跨章.png")},
            {"op": "eval", "label": "appendix", "await": True, "js": JS_APX},
            {"op": "shot", "path": os.path.join(SHOTS, "05-附录分组.png")},
            {"op": "eval", "label": "last_ch", "await": True, "js": JS_LAST},
        ]
        res = run_ops(ops)
        page_errors = res.get("pageErrors") or []

        ch = json.loads(ev(res, "chapter") or "{}")
        parts = ch.get("parts") or []
        c.add("整章一次铺开（第 2 章至少 5 节同页）", len(parts) >= 5, "实际 %d 段" % len(parts))
        c.add("一级标题改为「立体视觉标定与三维重建」", ch.get("title") == "立体视觉标定与三维重建", "实际：%s" % ch.get("title"))
        c.add("目录树贴着导航（x < 300）", (ch.get("treeX") or 9999) < 300, "实际 x=%s" % ch.get("treeX"))

        cs = json.loads(ev(res, "click_sec") or "{}")
        top = cs.get("top")
        c.add("点左侧 3.3 后该节标题停在顶栏下方（|top-88| <= 20）",
              top is not None and abs(top - 88) <= 20, "实际 top=%s" % top)
        c.add("点节后左侧该节高亮", (cs.get("on") or "").startswith("3.3"), "实际：%s" % cs.get("on"))
        c.add("点节后左侧该章同时高亮", "第3章" in (cs.get("ch") or ""), "实际：%s" % cs.get("ch"))

        sp = json.loads(ev(res, "spy") or "{}")
        c.add("滚动到第 7 段后左侧高亮跟着换", sp.get("on") == sp.get("target"),
              "目标 %s / 高亮 %s" % (sp.get("target"), sp.get("on")))

        dn = json.loads(ev(res, "down") or "{}")
        c.add("章末继续下滚 → 进下一章", dn.get("after") != dn.get("before"),
              "%s → %s" % (dn.get("before"), dn.get("after")))

        up = json.loads(ev(res, "up") or "{}")
        # 只比 hash 变没变是不够的：读错目标时也会「变」，只是变到了本章里的另一节。
        # 所以还要看页面上真正渲染的是哪一章、左侧高亮的是哪一章。
        c.add("章首继续上滚 → 回到上一章（页面换成第 3 章）",
              (up.get("firstPart") or "").startswith("sec-3.") or (up.get("firstPart") or "").startswith("intro-ch3"),
              "hash %s → %s；首段 %s" % (up.get("before"), up.get("after"), up.get("firstPart")))
        c.add("回上一章时左侧高亮的是第 3 章", "第3章" in (up.get("chOn") or ""), "高亮：%s" % up.get("chOn"))
        c.add("回上一章时落在章末（不是章首）", bool(up.get("atBottom")), "是否在底部：%s" % up.get("atBottom"))

        ap = json.loads(ev(res, "appendix") or "{}")
        c.add("附录默认收起", ap.get("closed0") is True, "closed0=%s" % ap.get("closed0"))
        c.add("点分组头能展开，列出全部 7 篇", ap.get("closed1") is False and ap.get("rows") == 7,
              "rows=%s closed1=%s" % (ap.get("rows"), ap.get("closed1")))

        lc = json.loads(ev(res, "last_ch") or "{}")
        c.add("第 4 章读完不再指向附录（按钮禁用且写「最后一章」）",
              lc.get("disabled") is True and "最后一章" in (lc.get("btn") or ""), "按钮：%s" % lc.get("btn"))
        c.add("章末提示不说「会翻到下一章」", "翻到下一章" not in (lc.get("end") or ""), "提示：%s" % lc.get("end"))

        c.add("控制台零报错", not page_errors, "报错 %d 条：%s" % (len(page_errors), str(page_errors)[:200]))
        say("[截图] %s" % SHOTS)
        return c.summary()
    finally:
        if browser is not None:
            browser.terminate()
        if server is not None:
            server.terminate()


if __name__ == "__main__":
    sys.exit(main())
