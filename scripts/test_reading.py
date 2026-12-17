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
location.hash='#handout!sec-3.1'; await w(1300);
const p=[...document.querySelectorAll('#hd-main .hd-part')];
p[6].scrollIntoView(); await w(900);
const on=document.querySelector('#hd-tree .hd-sec.on');
return JSON.stringify({target:p[6].id, on:on&&on.getAttribute('data-sec')});})()"""

JS_DOWN = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
window.scrollTo(0,document.documentElement.scrollHeight); await w(400);
const before=location.hash;
for(let i=0;i<4;i++){window.dispatchEvent(new WheelEvent('wheel',{deltaY:120,bubbles:true,cancelable:true}));await w(90);}
await w(1200);
const afterWheel=location.hash;
const b=document.querySelector('#hd-main .hd-next');
const btnText=b&&b.textContent;
if(b) b.click();
await w(1800);
return JSON.stringify({before, afterWheel, btnText, afterBtn:location.hash});})()"""

JS_UP = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
window.scrollTo(0,0); await w(500);
const before=location.hash;
for(let i=0;i<4;i++){window.dispatchEvent(new WheelEvent('wheel',{deltaY:-140,bubbles:true,cancelable:true}));await w(90);}
await w(1200);
const afterWheel=location.hash;
const p=document.querySelector('#hd-main .hd-prev');
if(p) p.click();
await w(1800);
const firstPart=(document.querySelector('#hd-main .hd-part')||{}).id;
const chOn=document.querySelector('#hd-tree .hd-ch.on');
return JSON.stringify({before, afterWheel, afterBtn:location.hash, firstPart,
chOn:chOn&&chOn.textContent.trim()});})()"""

JS_APX = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
location.hash='#handout!sec-1.1'; await w(1400);
const sel="#hd-tree .hd-vol[data-vol='appendix']";
const box=()=>document.querySelector(sel+" + .hd-volbox");
const closed0=!!(box()&&box().classList.contains('closed'));
const v=document.querySelector(sel); if(!v) return JSON.stringify({err:'no-volume'});
v.click(); await w(600);
const b2=box();
const closed1=!!(b2&&b2.classList.contains('closed'));
const rows=b2?b2.querySelectorAll('.hd-ch').length:0;
const vols=[...document.querySelectorAll('#hd-tree .hd-vol')].map(e=>e.getAttribute('data-vol')||e.getAttribute('data-vgo'));
return JSON.stringify({closed0, closed1, rows, vols});})()"""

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
        url = "http://127.0.0.1:%d/?v=reading-test#handout!sec-3.1" % PORT_WEB
        ops = [
            {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
            {"op": "goto", "url": url, "settle": 2500},
            {"op": "reload", "settle": 3500},
            {"op": "eval", "label": "chapter", "await": True, "js": JS_CHAPTER},
            {"op": "shot", "path": os.path.join(SHOTS, "01-整章铺开.png")},
            {"op": "eval", "label": "click_sec", "await": True, "js": JS_CLICK},
            {"op": "shot", "path": os.path.join(SHOTS, "02-点节落点与高亮.png")},
            {"op": "eval", "label": "pinned", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const t=document.getElementById('hd-tree');
                const a=Math.round(t.getBoundingClientRect().top);
                window.scrollTo(0,2400); await w(500);
                const b=Math.round(t.getBoundingClientRect().top);
                location.hash='#handout!sec-4.6'; await w(1500);
                const on=document.querySelector('#hd-tree .hd-sec.on');
                const nb=on&&on.getBoundingClientRect(), tb=t.getBoundingClientRect();
                const vis=!!(nb && nb.top>=tb.top-2 && nb.bottom<=tb.bottom+2);
                // 这一步借用了第 4 章做「远处那一节」，做完要把位置还回第 3 章，
                // 否则后面的「章末下一章」会落在全书最后一章上（实测踩过）。
                location.hash='#handout!sec-3.1'; await w(1200);
                return JSON.stringify({a,b,vis,bar:parseInt(getComputedStyle(document.documentElement).getPropertyValue('--top-h'))});})()"""},
            # ②c 跨卷跳转 → 顶部出现「返回原文」→ 点了回到原来那一节
            {"op": "eval", "label": "ret", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                location.hash='#handout!sec-3.2'; await w(1400);
                window.scrollTo(0,900); await w(300);
                const j=[...document.querySelectorAll('#hd-main .hd-jump')].find(a=>/附录 E/.test(a.textContent));
                if(!j) return JSON.stringify({err:'no-jump'});
                j.click(); await w(1500);
                const bar=document.querySelector('#hd-main .hd-ret');
                const text=bar&&bar.textContent;
                if(bar) bar.click(); await w(1600);
                const el=document.getElementById('sec-3.2');
                const top=el?Math.round(el.getBoundingClientRect().top):null;
                return JSON.stringify({jumpHash:'#handout!sec-E3', barText:text, backHash:location.hash, secTop:top});})()"""},
            {"op": "eval", "label": "math", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                location.hash='#handout!sec-3.1'; await w(1400);
                const m=document.querySelector('#hd-main .hd-body .math');
                if(!m) return JSON.stringify({err:'no-math'});
                return JSON.stringify({align:getComputedStyle(m).textAlign});})()"""},
            # ②d 宽屏不许把正文挤在左边留一大片白（2026-11-30 用户截图指出）
            {"op": "viewport", "width": 2559, "height": 1388},
            {"op": "reload", "settle": 2500},
            {"op": "eval", "label": "wide", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                location.hash='#handout!sec-1.1'; await w(1600);
                const main=document.getElementById('hd-main');
                const body=main.querySelector('.hd-body');
                if(!body) return JSON.stringify({err:'no-body'});
                const m=main.getBoundingClientRect(), b=body.getBoundingClientRect();
                return JSON.stringify({bw:Math.round(b.width),
                  left:Math.round(b.left-m.left), right:Math.round(m.right-b.right)});})()"""},
            {"op": "viewport", "width": 1764, "height": 922},
            {"op": "reload", "settle": 2500},
            # ②e 交互图必须自己挂上（评审 P0-1：原来要点了目录才出现）
            # 2026-12-17：第0章已删，改跳到代码卷 sec-C-1（单个 data-src 交互图，滚到即挂）
            {"op": "eval", "label": "archify", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                location.hash='#handout!sec-C-1'; await w(2200);
                const emb=document.querySelectorAll('#hd-main .archify-embed').length;
                const ifr=document.querySelectorAll('#hd-main .archify-embed iframe').length;
                const hint=(document.querySelector('#hd-main .archify-fallback')||{}).textContent||'';
                return JSON.stringify({emb, ifr, fallback:hint.length>0});})()"""},
            # 交互图断言后回到第3章，保持后续 spy/down/up 的原前提
            {"op": "eval", "label": "back3", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                location.hash='#handout!sec-3.1'; await w(400); return '{}';})()"""},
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

        pin = json.loads(ev(res, "pinned") or "{}")
        c.add("滚页面时左侧目录不动（固定）", pin.get("a") == pin.get("b") and pin.get("a") is not None,
              "滚动前 y=%s 滚动后 y=%s" % (pin.get("a"), pin.get("b")))
        c.add("目录不压在顶栏下面", (pin.get("a") or 0) >= (pin.get("bar") or 0),
              "目录 y=%s 顶栏=%s" % (pin.get("a"), pin.get("bar")))
        c.add("换到远处那一节后，当前节仍留在目录框内", pin.get("vis") is True, "可见=%s" % pin.get("vis"))

        rt = json.loads(ev(res, "ret") or "{}")
        c.add("从正文跳进附录后，顶部出现「返回原文」", bool(rt.get("barText")), "文字：%s" % rt.get("barText"))
        c.add("返回条写明从哪一节走的", "3." in (rt.get("barText") or ""), rt.get("barText") or "")
        c.add("点返回条回到原来那一节", rt.get("backHash") == "#handout!sec-3.2", "回到 %s" % rt.get("backHash"))
        c.add("回去后落在那一节的标题上（距顶 40–160 px）",
              rt.get("secTop") is not None and 40 <= (rt.get("secTop") or -999) <= 160,
              "该节距顶 %s px" % rt.get("secTop"))

        mth = json.loads(ev(res, "math") or "{}")
        c.add("公式块统一居中", mth.get("align") == "center", "text-align=%s" % mth.get("align"))

        wd = json.loads(ev(res, "wide") or "{}")
        c.add("2559 宽屏下正文栏不再挤在左边（≥1000px 且左右留白接近）",
              (wd.get("bw") or 0) >= 1000 and abs((wd.get("left") or 0) - (wd.get("right") or 9999)) <= 60,
              "宽 %s；左 %s / 右 %s" % (wd.get("bw"), wd.get("left"), wd.get("right")))

        ax = json.loads(ev(res, "archify") or "{}")
        c.add("交互图自己挂上（不点目录也有 iframe）",
              (ax.get("emb") or 0) >= 1 and ax.get("ifr") == ax.get("emb"),
              "嵌入 %s / iframe %s" % (ax.get("emb"), ax.get("ifr")))
        c.add("不再挂「未自动载入」的失败文案", ax.get("fallback") is False, "失败文案=%s" % ax.get("fallback"))

        sp = json.loads(ev(res, "spy") or "{}")
        c.add("滚动到第 7 段后左侧高亮跟着换", sp.get("on") == sp.get("target"),
              "目标 %s / 高亮 %s" % (sp.get("target"), sp.get("on")))

        dn = json.loads(ev(res, "down") or "{}")
        # 2026-11-29 用户决策：取消自动翻章 —— 滚到底必须停住，只有按钮/目录能换章
        c.add("章末继续下滚不再自动换章（手动切换）",
              dn.get("afterWheel") == dn.get("before"),
              "滚轮后 hash 仍是 %s" % dn.get("afterWheel"))
        c.add("章末「下一章」按钮写了章名", "下一章" in (dn.get("btnText") or ""), "按钮：%s" % dn.get("btnText"))
        c.add("点「下一章」按钮才换章", dn.get("afterBtn") != dn.get("before"),
              "%s → %s" % (dn.get("before"), dn.get("afterBtn")))

        up = json.loads(ev(res, "up") or "{}")
        c.add("章首继续上滚也不自动换章", up.get("afterWheel") == up.get("before"),
              "滚轮后 hash 仍是 %s" % up.get("afterWheel"))
        c.add("点「上一节」按钮回到上一章（页面换成第 3 章）",
              (up.get("firstPart") or "").startswith("sec-3.") or (up.get("firstPart") or "").startswith("intro-ch3"),
              "hash %s → %s；首段 %s" % (up.get("before"), up.get("afterBtn"), up.get("firstPart")))
        c.add("回上一章时左侧高亮的是第 3 章", "第3章" in (up.get("chOn") or ""), "高亮：%s" % up.get("chOn"))

        ap = json.loads(ev(res, "appendix") or "{}")
        vols = ap.get("vols") or []
        # 2026-11-30：树里不再重复「线性代数工具库」（左侧导航已有），卷数由六变五。
        # 2026-12-17：第0章「全过程」卷随第0章删除，卷数由五变四（正文/附录/代码/算例）。
        c.add("目录树分成四卷（正文/附录/代码/算例）",
              vols[:1] == ["text"] and "appendix" in vols and "code" in vols
              and "case" in vols and "flow" not in vols and "algebra" not in vols, "实际：%s" % vols)
        c.add("附录卷默认收起", ap.get("closed0") is True, "closed0=%s" % ap.get("closed0"))
        c.add("点卷头能展开，露出附录各篇", ap.get("closed1") is False and (ap.get("rows") or 0) >= 4,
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
