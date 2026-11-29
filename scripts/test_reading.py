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
import sys

from _browser import (ROOT, PORT_WEB, Checks, ensure_browser, ensure_server, ev,
                      run_ops, say)

VIEW_W, VIEW_H = 1764, 922
SHOTS = os.path.join(ROOT, "out", "迭代24-体验与编辑", "evidence", "reading")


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
