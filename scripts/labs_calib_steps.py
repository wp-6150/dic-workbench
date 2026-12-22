#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""实验页验收 · 第 1～5 组（一个入口一页 / 三步徽标 / 清除本步 / 顺序守卫）。

每段都是同一套动作：真驱动页面（run_ops）→ 读页面（ev）→ 读接口（api），
结论用 c.add 记账。这些函数不改库、不清场：清场与还原在主脚本的 try/finally 里。
"""
from __future__ import annotations

import json

from _browser import api, ev, run_ops
from labs_api import BASE, VIEW_H, VIEW_W, js_shot, status_of


def entry_and_landing(c, note_errors):
    """第 1 组：侧栏实验区四个独立入口；实验二（单目标定）页不空白，其余实验也各有页面。"""
    # ---------------- 1. 四个实验各一页 ----------------
    res = run_ops([
        {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
        {"op": "goto", "url": BASE + "/?v=labtest#lab2", "settle": 2600},
        {"op": "reload", "settle": 3200},
        {"op": "eval", "label": "struct", "await": True, "js": """(()=>{
            const nav=[...document.querySelectorAll('.nav-i')].map(n=>n.dataset.v);
            const wraps=[...document.querySelectorAll('.lab-wrap')];
            return JSON.stringify({nav:nav, wraps:wraps.length,
              lab:wraps.map(w=>w.getAttribute('data-lab'))});})()"""},
        {"op": "goto", "url": BASE + "/?v=labtest#lab2", "settle": 3000},
        {"op": "eval", "label": "h1", "await": True, "js": """(()=>{
            const v=document.getElementById('v-lab2');
            const w=document.querySelector('.lab-wrap[data-lab="lab2"]');
            return JSON.stringify({on:!!v&&v.classList.contains('on'),
              lab:w?w.getAttribute('data-lab'):'',
              head:(w&&w.querySelector('.lab-head')||{}).textContent||'',
              text:((w||{}).textContent||'').trim().slice(0,30),
              edit:!!document.getElementById('lab-edit-lab2'),
              cap:!!document.getElementById('cap-new-lab2'),
              file:!!document.getElementById('lab-file-in-lab2'),
              tabs:[...document.querySelectorAll('.lab-wrap[data-lab="lab2"] .lab-tab')].map(t=>t.textContent.trim())});})()"""},
        {"op": "goto", "url": BASE + "/?v=labtest#lab3", "settle": 3000},
        {"op": "eval", "label": "h2", "await": True, "js": """(()=>{
            const v=document.getElementById('v-lab3');
            const w=document.querySelector('.lab-wrap[data-lab="lab3"]');
            return JSON.stringify({on:!!v&&v.classList.contains('on'),
              lab:w?w.getAttribute('data-lab'):'',
              text:((w||{}).textContent||'').trim().slice(0,30)});})()"""},
        {"op": "goto", "url": BASE + "/?v=labtest#lab4", "settle": 3000},
        {"op": "eval", "label": "h3", "await": True, "js": """(()=>{
            const v=document.getElementById('v-lab4');
            const w=document.querySelector('.lab-wrap[data-lab="lab4"]');
            return JSON.stringify({on:!!v&&v.classList.contains('on'),
              lab:w?w.getAttribute('data-lab'):'',
              text:((w||{}).textContent||'').trim().slice(0,30)});})()"""},
        js_shot("after-标定-01-相机标定页.png"),
    ])

    note_errors(res)
    st = json.loads(ev(res, "struct") or "{}")
    nav = st.get("nav") or []
    c.add("侧栏实验区是四个独立入口（lab1 / lab2 / lab3 / lab4），旧 calib 入口已移除",
          all(k in nav for k in ("lab1", "lab2", "lab3", "lab4")) and "calib" not in nav,
          "入口：%s" % nav)
    c.add("四个实验各占一个视图（.lab-wrap[data-lab] = lab1 / lab2 / lab3 / lab4）",
          st.get("wraps") == 4 and st.get("lab") == ["lab1", "lab2", "lab3", "lab4"],
          "%s 个 / %s" % (st.get("wraps"), st.get("lab")))
    h1 = json.loads(ev(res, "h1") or "{}")
    c.add("实验二（#lab2）落在 v-lab2 且不空白",
          h1.get("on") is True and h1.get("lab") == "lab2"
          and len(h1.get("text") or "") > 6,
          "视图=%s 首屏=%s" % (h1.get("on"), h1.get("text")))
    c.add("实验二页头显示「实验二 单目标定」与记录名，可编辑",
          h1.get("edit") is True and "实验二 单目标定" in (h1.get("head") or "")
          and "实验二" in (h1.get("head") or ""),
          "标题：%s" % h1.get("head"))
    c.add("实验页有方案 / 工具 / 数据 / 结论四个页签",
          h1.get("tabs") == ["方案", "工具", "数据", "结论"],
          "页签=%s" % h1.get("tabs"))
    c.add("同一页上有新建照片文件夹与方案上传",
          h1.get("cap") is True and h1.get("file") is True)
    h2 = json.loads(ev(res, "h2") or "{}")
    c.add("实验三（#lab3）落在 v-lab3 且不空白",
          h2.get("on") is True and h2.get("lab") == "lab3" and len(h2.get("text") or "") > 6,
          "首屏=%s" % h2.get("text"))
    h3 = json.loads(ev(res, "h3") or "{}")
    c.add("实验四（#lab4）落在 v-lab4 且不空白",
          h3.get("on") is True and h3.get("lab") == "lab4" and len(h3.get("text") or "") > 6,
          "首屏=%s" % h3.get("text"))


def steps_start_all_gray(c, lab_id, note_errors):
    """第 2 组：标定三步的起点必须全灰（不许「一直绿」）。"""
    # ---------------- 2. 标定三步：起点全灰 ----------------
    res = run_ops([
        {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
        {"op": "goto", "url": BASE + "/?v=labtest#lab2", "settle": 2600},
        {"op": "reload", "settle": 3200},
        {"op": "eval", "label": "steps0", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            await w(700);
            const box=document.getElementById('calib-box-lab2');
            if(!box) return JSON.stringify({err:'no-box'});
            return JSON.stringify({
              has3:!!document.getElementById('c1-save-lab2')&&!!document.getElementById('c2-save-l-lab2')&&!!document.getElementById('c3-save-lab2'),
              clears:!!document.getElementById('c1-clear-lab2')&&!!document.getElementById('c2-clear-l-lab2')&&!!document.getElementById('c2-clear-r-lab2')&&!!document.getElementById('c3-clear-lab2'),
              ok:box.querySelectorAll('.badge.ok').length,
              muted:box.querySelectorAll('.badge.muted').length,
              warn:box.querySelectorAll('.badge.warn').length});})()"""},
    ])
    note_errors(res)
    s0 = json.loads(ev(res, "steps0") or "{}")
    calib0 = api("/api/calib/%s" % lab_id)
    c.add("实验页（工具页签）有「获取相机 → 单目标定 → 双目标定」三块",
          s0.get("has3") is True, "三块按钮齐全=%s" % s0.get("has3"))
    c.add("每一步都有「清除本步」按钮", s0.get("clears") is True)
    c.add("还没做时一个绿色徽标都不许有（修「一直绿」）",
          s0.get("ok") == 0 and not any(calib0["done"].values()),
          "绿=%s 灰=%s 后端子=%s" % (s0.get("ok"), s0.get("muted"), calib0["done"]))
    c.add("没做时三步都写「未完成」", (s0.get("muted") or 0) >= 3,
          "灰徽标 %s 个" % s0.get("muted"))


def record_all_steps(c, lab_id, note_errors):
    """第 3 组：依次记录四段 → 全绿，并且四段结果都落到后端。"""
    # ---------------- 3. 依次记录 → 全绿，并落到库里 ----------------
    res = run_ops([
        {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
        {"op": "eval", "label": "fill", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            const set=(id,v)=>{const e=document.getElementById(id+'-lab2'); if(e) e.value=v;};
            const click=id=>{const e=document.getElementById(id+'-lab2'); if(e) e.click();};
            set('c1-l','1'); set('c1-r','2'); click('c1-save'); await w(1600);
            set('c2-lf','2010'); set('c2-lc','1290'); set('c2-lr','0.24'); click('c2-save-l'); await w(1600);
            set('c2-rf','2009'); set('c2-rc','1284'); set('c2-rr','0.26'); click('c2-save-r'); await w(1600);
            set('c3-base','168.2'); set('c3-rms','0.31'); click('c3-save'); await w(1900);
            const box=document.getElementById('calib-box-lab2');
            return JSON.stringify({ok:box.querySelectorAll('.badge.ok').length,
              muted:box.querySelectorAll('.badge.muted').length,
              warn:box.querySelectorAll('.badge.warn').length});})()"""},
        {"op": "reload", "settle": 3200},
        {"op": "eval", "label": "persist", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            await w(800);
            const box=document.getElementById('calib-box-lab2');
            return JSON.stringify({ok:box.querySelectorAll('.badge.ok').length,
              muted:box.querySelectorAll('.badge.muted').length});})()"""},
        js_shot("after-标定-02-三步全绿.png"),
    ])
    note_errors(res)
    fl = json.loads(ev(res, "fill") or "{}")
    calib1 = api("/api/calib/%s" % lab_id)
    c.add("依次记录后四段徽标全绿（① + L + R + ③）",
          fl.get("ok") == 4 and (fl.get("muted") or 0) == 0,
          "绿=%s 灰=%s" % (fl.get("ok"), fl.get("muted")))
    c.add("后端把四段结果都记下来了（相机 + L + R + 双目）",
          all(calib1["done"].values()) and len(calib1["items"]) >= 4,
          "done=%s 段数=%s" % (calib1["done"], len(calib1["items"])))
    ps = json.loads(ev(res, "persist") or "{}")
    c.add("刷新页面后徽标仍是绿的（状态来自后端而不是内存）",
          ps.get("ok") == 4, "刷新后绿=%s" % ps.get("ok"))


def clear_stereo(c, lab_id, note_errors):
    """第 4 组：清除本步只删那一段，别的段不动、也不整页重载。"""
    # ---------------- 4. 清除本步：双目清掉→变灰，别的段不动 ----------------
    res = run_ops([
        {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
        {"op": "eval", "label": "clearStereo", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            window.confirm=()=>true;
            window.__noReload=1;
            document.getElementById('c3-clear-lab2').click(); await w(2000);
            const box=document.getElementById('calib-box-lab2');
            return JSON.stringify({ok:box.querySelectorAll('.badge.ok').length,
              muted:box.querySelectorAll('.badge.muted').length,
              warn:box.querySelectorAll('.badge.warn').length,
              noReload:window.__noReload===1});})()"""},
    ])
    note_errors(res)
    cs = json.loads(ev(res, "clearStereo") or "{}")
    calib2 = api("/api/calib/%s" % lab_id)
    c.add("清掉双目后后端那一段真的没了",
          calib2["done"]["stereo"] is False and calib2["done"]["mono_L"] is True
          and calib2["done"]["mono_R"] is True and len(calib2["items"]) == 3,
          "done=%s 段数=%s" % (calib2["done"], len(calib2["items"])))
    c.add("清掉双目后徽标立刻变灰、别的段仍绿（没有整页重载）",
          cs.get("ok") == 3 and cs.get("muted") == 1 and cs.get("noReload") is True,
          "绿=%s 灰=%s 未重载=%s" % (cs.get("ok"), cs.get("muted"), cs.get("noReload")))


def guard_and_invalidate(c, lab_id, note_errors, guard_409):
    """第 5 组：清掉上游后下游变黄「已失效」，再记下游会被顺序守卫 409 拦住。"""
    # ---------------- 5. 清掉「获取相机」→ 下游变黄「已失效」+ 顺序守卫 409 ----------------
    res = run_ops([
        {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
        {"op": "eval", "label": "clearCam", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            window.confirm=()=>true;
            document.getElementById('c1-clear-lab2').click(); await w(2000);
            const box=document.getElementById('calib-box-lab2');
            return JSON.stringify({ok:box.querySelectorAll('.badge.ok').length,
              muted:box.querySelectorAll('.badge.muted').length,
              warn:box.querySelectorAll('.badge.warn').length,
              text:box.textContent.indexOf('已失效')>=0});})()"""},
        {"op": "eval", "label": "guard", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            const set=(id,v)=>{const e=document.getElementById(id+'-lab2'); if(e) e.value=v;};
            set('c3-base','168.2'); set('c3-rms','0.31');
            document.getElementById('c3-save-lab2').click(); await w(1800);
            const msg=(document.getElementById('c3-msg-lab2')||{}).textContent||'';
            const toast=(document.querySelector('.toast-wrap')||{}).textContent||'';
            return JSON.stringify({msg:msg.trim(), toast:toast.trim().slice(0,40)});})()"""},
        js_shot("after-标定-03-清除与已失效.png"),
    ])
    note_errors(res)
    cc = json.loads(ev(res, "clearCam") or "{}")
    calib3 = api("/api/calib/%s" % lab_id)
    c.add("清掉「获取相机」只删这一段，L/R 的记录还在",
          calib3["done"]["cameras"] is False and calib3["done"]["mono_L"] is True
          and calib3["done"]["mono_R"] is True,
          "done=%s 段数=%s" % (calib3["done"], len(calib3["items"])))
    c.add("上游被清掉后下游显示黄色「已失效」（不是假装还绿着）",
          (cc.get("warn") or 0) == 2 and cc.get("text") is True,
          "黄=%s 文案含已失效=%s" % (cc.get("warn"), cc.get("text")))
    gd = json.loads(ev(res, "guard") or "{}")
    code_stereo = status_of("/api/calib/%s/stereo" % lab_id, "POST",
                            {"baseline_mm": "168.2", "rms": "0.31"})
    c.add("没确认相机就记双目会被顺序守卫拦住（409，中文提示）",
          code_stereo == 409 and "先做第 1 段" in (gd.get("msg") or ""),
          "HTTP %s；页面提示：%s" % (code_stereo, gd.get("msg")))
    code_mono = status_of("/api/calib/%s/mono" % lab_id, "POST", {"side": "L", "fx": "2010"})
    c.add("没确认相机就做单目标定也会被拦（409）", code_mono == 409, "HTTP %s" % code_mono)
    c.add("被顺序守卫拦住时页面留的是 409 网络日志，不是脚本异常",
          len(guard_409) == 1, "日志：%s" % str(guard_409)[:120])
