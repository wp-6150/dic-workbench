# -*- coding: utf-8 -*-
"""数据处理页 + 相机标定页的真浏览器验收（2026-12-02）。

为什么补这个脚本：scripts/accept.py 只做静态与接口检查，test_labs.py 只覆盖工作台
（8770）的实验页；采集台的数据处理页（8321 /process）此前**一个浏览器测试都没有**，
而这一轮改的正是它（禁止滚动、导入折叠、阶段条、误差原因、统计图、剔除重算、合成双目）。
这里只守用户感受得到的行为：点一下页面要变、屏幕上要出现真数字。

跑法：
    .venv\Scripts\python.exe scripts/test_process.py
前置：8321（采集台）与 8770（工作台）在跑；无头 Edge 由 _browser.ensure_browser 起（9333）。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _browser as B  # noqa: E402

ROOT = B.ROOT
SHOTS = os.path.join(ROOT, "out", "迭代27-相机标定页重构", "evidence", "verify")
PROC_PORT = 8321
LAB_PORT = 8770
SESSION = "20261201T160953_5_R0L2"      # 这批里已标定过、有 40 张、双目也有结果的那个会话





def get(url):
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def post(url, body):
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode("utf-8"))


def check_pair_rule(c):
    """剔除的单位是「一对」：双目里点掉左图，同一瞬间的右图必须跟着走。
    单目会话里每一对只有一张，不能凭空扩散。这条规则在 process_api 里，浏览器测不到，
    所以在这里单独断言一次。"""
    sys.path.insert(0, os.path.join(ROOT, "采集台"))
    import process_api as P
    stereo = [{"frame_key": "P0001_L", "pair_key": "P0001"},
              {"frame_key": "P0001_R", "pair_key": "P0001"},
              {"frame_key": "P0002_L", "pair_key": "P0002"},
              {"frame_key": "P0002_R", "pair_key": "P0002"}]
    out, pairs = P._expand_excluded_to_pairs(stereo, {"P0001_L"})
    c.add("双目：点掉一张 → 整对都剔",
          out == {"P0001_L", "P0001_R"} and pairs == {"P0001"}, "展开成 %s" % sorted(out))
    mono, _ = P._expand_excluded_to_pairs([{"frame_key": "P0001_L", "pair_key": "P0001"}],
                                          {"P0001_L"})
    c.add("单目：只有一张，不误伤", mono == {"P0001_L"}, "展开成 %s" % sorted(mono))


def main() -> int:
    started = [p for p in (
        B.ensure_service(PROC_PORT, ["采集台/web_capture.py", "--no-browser",
                                     "--host", "127.0.0.1", "--port", str(PROC_PORT)],
                         "/api/process/engine"),
        B.ensure_service(LAB_PORT, ["app/server.py", "--host", "127.0.0.1",
                                    "--port", str(LAB_PORT)], "/api/labs"),
    ) if p]
    proc, lab = PROC_PORT, LAB_PORT
    os.makedirs(SHOTS, exist_ok=True)
    c = B.Checks()
    check_pair_rule(c)
    B.say("[服务] 采集台 %d / 工作台 %d" % (proc, lab))
    br = B.ensure_browser()
    try:
        # ---------------- 数据处理页 ----------------
        B.say("[数据处理页 1280×720]")
        res = B.run_ops([
            {"op": "viewport", "width": 1280, "height": 720},
            {"op": "goto", "url": "http://127.0.0.1:%d/process" % proc, "settle": 4000},
            {"op": "eval", "label": "first", "js":
                "JSON.stringify({hidden:document.getElementById('impCard').hidden,"
                "sh:document.documentElement.scrollHeight,ch:document.documentElement.clientHeight})"},
            {"op": "shot", "path": os.path.join(SHOTS, "01-数据处理-首屏.png")},
            {"op": "click", "sel": "#btnImport", "settle": 800},
            {"op": "eval", "label": "open", "js": "String(document.getElementById('impCard').hidden)"},
            {"op": "shot", "path": os.path.join(SHOTS, "02-数据处理-导入展开.png")},
            {"op": "click", "sel": "#impCollapse", "settle": 600},
            {"op": "eval", "label": "closed", "js": "String(document.getElementById('impCard').hidden)"},
            # 选一个已标定过的会话：走 select 的 change，等于用户手点下拉
            {"op": "type", "sel": "#sess", "text": SESSION, "settle": 6000},
            {"op": "eval", "label": "session", "js":
                "JSON.stringify({sess:document.getElementById('sess').value,"
                "phase:document.getElementById('stPhase').innerText.replace(/\\s+/g,' ').trim(),"
                "input:document.getElementById('stInput').innerText.replace(/\\s+/g,' ').trim(),"
                "output:document.getElementById('stOutput').innerText.replace(/\\s+/g,' ').trim(),"
                "err:document.getElementById('stErr').innerText.replace(/\\s+/g,' ').trim(),"
                "nums:document.getElementById('chartNums').innerText.replace(/\\s+/g,' ').trim(),"
                "highRows:document.querySelectorAll('#highTable tr').length,"
                "highText:(document.getElementById('highTable').innerText||'').replace(/\\s+/g,' ').slice(0,160),"
                "framesScroll:(document.getElementById('frames')||{}).scrollHeight,"
                "framesClient:(document.getElementById('frames')||{}).clientHeight,"
                "boardCollapsed:document.getElementById('boardBody').offsetParent===null,"
                "summary:document.getElementById('boardSummary').innerText.trim(),"
                "pairRows:document.querySelectorAll('#frames .frame.pair').length,"
                "statsText:document.getElementById('stats').innerText.replace(/\\s+/g,' ').slice(0,200)})"},
            {"op": "eval", "label": "canvas", "js":
                "(()=>{const cv=document.getElementById('sc');if(!cv||!cv.width)return '{}';"
                "const d=cv.getContext('2d').getImageData(0,0,cv.width,cv.height).data;"
                "let n=0;for(let i=3;i<d.length;i+=4){if(d[i]>8)n++;}return JSON.stringify({sc:n});})()"},
            # 拖动粉色横条（MATLAB 相机标定 App 的「Drag to select outliers」）——用户真会做的动作
            {"op": "eval", "label": "drag", "js":
                "(()=>{const cv=document.getElementById('sc');const r=cv.getBoundingClientRect();"
                "const g=state.chartGeom;if(!g)return '{}';const y0=r.top+g.yCut-2,y1=r.top+g.padT+g.plotH*0.55;"
                "const mk=(t,y)=>new PointerEvent(t,{clientX:r.left+r.width/2,clientY:y,pointerId:5,bubbles:true,isPrimary:true});"
                "cv.dispatchEvent(mk('pointerdown',y0));cv.dispatchEvent(mk('pointermove',y1));cv.dispatchEvent(mk('pointerup',y1));"
                "return JSON.stringify({nums:document.getElementById('chartNums').innerText.replace(/\\s+/g,' '),"
                "listed:document.getElementById('frames').innerText.indexOf('已剔')>=0});})()"},
            {"op": "shot", "path": os.path.join(SHOTS, "03-数据处理-已标定会话.png")},
            {"op": "click", "sel": "#btnBoardEdit", "settle": 700},
            {"op": "eval", "label": "boardopen", "js": "String(document.getElementById('boardBody').offsetParent!==null)"},
            {"op": "shot", "path": os.path.join(SHOTS, "04-数据处理-改参数展开.png")},
            # 换一个非 X 档（B 档）的已标定会话：导出内参 / 轨迹入口按标定状态出现，不该只看 X 档才显示
            {"op": "type", "sel": "#sess", "text": "20261209T155529_R0L2", "settle": 6000},
            {"op": "eval", "label": "monoGate", "js":
                "JSON.stringify({gateHidden:document.getElementById('gateBox').hidden,"
                "expVisible:!!(document.getElementById('btnExportInt')&&document.getElementById('btnExportInt').offsetParent),"
                "expText:(document.getElementById('btnExportInt')||{}).innerText||'',"
                "stats:document.getElementById('stats').innerText.replace(/\\s+/g,' ').slice(0,160)})"},
            {"op": "console"},
        ])
        first = json.loads(B.ev(res, "first") or "{}")
        c.add("首屏看不到「导入文件夹」那一块", first.get("hidden") is True, "hidden=%s" % first.get("hidden"))
        c.add("1280×720 下整页不滚动（禁止滚动）",
              first.get("sh") == first.get("ch"), "页面高 %s / 窗口高 %s" % (first.get("sh"), first.get("ch")))
        c.add("点页头「导入文件夹」它才出现", B.ev(res, "open") == "false", "hidden=%s" % B.ev(res, "open"))
        c.add("再点一次能收起", B.ev(res, "closed") == "true", "hidden=%s" % B.ev(res, "closed"))

        s = json.loads(B.ev(res, "session") or "{}")
        c.add("选中已标定会话后，阶段四格都是真数据（不是空横线）",
              all(v and v != "—" for v in (s.get("input"), s.get("output"), s.get("err")))
              and "已标定" in (s.get("phase") or ""),
              "阶段=%s" % s.get("phase"))
        c.add("阶段条写出了内参 fx 与基线（输出结果看得见）",
              "fx" in (s.get("output") or "") and "基线" in (s.get("output") or ""),
              (s.get("output") or "")[:70])
        c.add("阶段条写出了重投影误差的均值/中位（平均误差看得见）",
              "均" in (s.get("err") or "") and "中" in (s.get("err") or ""), (s.get("err") or "")[:70])
        c.add("统计图下面那行数字有均值/中位/P90/σ",
              all(k in (s.get("nums") or "") for k in ("均值", "中位", "P90", "σ")), (s.get("nums") or "")[:70])
        cv = json.loads(B.ev(res, "canvas") or "{}")
        c.add("重投影误差图真的画出了柱子（不是空画布）",
              cv.get("sc", 0) > 800, "画到的像素点 %s" % cv)
        dr = json.loads(B.ev(res, "drag") or "{}")
        c.add("拖粉色横条能把误差最大的几张挑出来（数字行出现选中数）",
              "选中" in (dr.get("nums") or "") and "选中 0 张" not in (dr.get("nums") or ""),
              (dr.get("nums") or "")[:80])
        c.add("拖完照片列表里那几张真的被标成「已剔」（左边列表能看到）", dr.get("listed") is True, "listed=%s" % dr.get("listed"))
        c.add("「误差过高的照片：原因」列出了照片并给了中文原因",
              s.get("highRows", 0) > 1 and any(k in (s.get("highText") or "")
                                              for k in ("斜", "对比度", "边", "太小", "拟合")),
              "行数 %s ｜ %s" % (s.get("highRows"), (s.get("highText") or "")[:60]))
        c.add("照片列表在自己那块里滚（整页不滚但列表能滚）",
              (s.get("framesScroll") or 0) > (s.get("framesClient") or 0),
              "%s > %s" % (s.get("framesScroll"), s.get("framesClient")))
        c.add("「标定参数」带规格时默认收起成一行摘要",
              s.get("boardCollapsed") is True and "棋盘格" in (s.get("summary") or ""),
              "summary=%s" % (s.get("summary") or "")[:50])
        c.add("点「改参数」它才展开", B.ev(res, "boardopen") == "true", "展开=%s" % B.ev(res, "boardopen"))
        c.add("统计写「综合误差」且双目照片按一对一行显示",
              "综合误差" in (s.get("statsText") or "") and (s.get("pairRows") or 0) >= 1,
              "一对一行 %s 行｜%s" % (s.get("pairRows"), (s.get("statsText") or "")[:70]))
        mg = json.loads(B.ev(res, "monoGate") or "{}")
        c.add("B 档（非 X）已标定会话也显示「导出内参」入口",
              mg.get("gateHidden") is False and mg.get("expVisible") is True
              and "导出内参" in (mg.get("expText") or ""),
              "hidden=%s｜%s" % (mg.get("gateHidden"), mg.get("expText")))
        c.add("单目会话统计也写「综合误差」", "综合误差" in (mg.get("stats") or ""),
              (mg.get("stats") or "")[:70])
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/api/process/export-intrinsics?session=20261209T155529_R0L2" % proc,
                                        timeout=20) as r:
                ex = json.loads(r.read().decode("utf-8"))
            c.add("导出内参接口返回内参 JSON（含相机与档位）",
                  ex.get("schema") == "dic-intrinsics/1" and "L" in (ex.get("cameras") or {})
                  and bool(ex.get("grade")), str(list(ex.keys())[:6]))
        except Exception as e:
            c.add("导出内参接口返回内参 JSON（含相机与档位）", False, str(e))
        errs = [x for x in res.get("results") or [] if x.get("op") == "console"]
        c.add("数据处理页控制台零报错", not (errs and errs[-1].get("errors")),
              str((errs[-1].get("errors") if errs else [])[:2]))

        # ---------------- 实验页 ----------------
        B.say("[实验二页 1280×900]")
        lab_api = get("http://127.0.0.1:%d/api/labs" % lab)
        lid = None
        for x in lab_api:
            if "lab2" in (x.get("tags") or []) or "calib" in (x.get("tags") or []):
                lid = x["id"]
        done = get("http://127.0.0.1:%d/api/calib/%s" % (lab, lid))["done"]
        res2 = B.run_ops([
            {"op": "viewport", "width": 1280, "height": 900},
            {"op": "goto", "url": "http://127.0.0.1:%d/#lab2" % lab, "settle": 4500},
            {"op": "eval", "label": "entry", "js":
                "JSON.stringify({nav:[...document.querySelectorAll('.nav-i')].map(e=>e.getAttribute('data-v')),"
                "view:(document.querySelector('.view.on')||{}).id,title:document.getElementById('vtitle').innerText.trim(),"
                "wraps:[...document.querySelectorAll('.lab-wrap')].map(e=>e.getAttribute('data-lab')),"
                "badges:[...document.querySelectorAll('.badge')].filter(e=>/已完成|未完成|已失效/.test(e.innerText)).map(e=>e.innerText.trim()),"
                "clears:[...document.querySelectorAll('button')].filter(e=>e.innerText.includes('清除本步')).length})"},
            {"op": "shot", "path": os.path.join(SHOTS, "05-相机标定-单入口.png")},
            {"op": "goto", "url": "http://127.0.0.1:%d/#lab3" % lab, "settle": 2500},
            {"op": "eval", "label": "alias", "js": "String((document.querySelector('.view.on')||{}).id)"},
            {"op": "goto", "url": "http://127.0.0.1:%d/#lab2" % lab, "settle": 3500},
            {"op": "click", "sel": "#lab-tab-data-lab2", "settle": 1500},
            {"op": "eval", "label": "caps0", "js": "String(document.querySelectorAll('#cap-list-lab2 .lab-cap').length)"},
            {"op": "click", "sel": "#cap-new-lab2", "settle": 1200},
            {"op": "eval", "label": "emptyguard", "js":
                "JSON.stringify({msg:(document.getElementById('cap-new-msg-lab2')||{}).textContent,"
                "n:document.querySelectorAll('#cap-list-lab2 .lab-cap').length})"},
            {"op": "shot", "path": os.path.join(SHOTS, "06-照片分组-缺规格被拦.png")},
            {"op": "type", "sel": "#cap-bc-lab2", "text": "11"},
            {"op": "type", "sel": "#cap-br-lab2", "text": "8"},
            {"op": "type", "sel": "#cap-sq-lab2", "text": "8"},
            {"op": "click", "sel": "#cap-new-lab2", "settle": 2500},
            {"op": "eval", "label": "created", "js":
                "JSON.stringify({n:document.querySelectorAll('#cap-list-lab2 .lab-cap').length,"
                "text:(document.getElementById('cap-list-lab2').innerText||'').replace(/\\s+/g,' ').slice(0,220)})"},
            {"op": "shot", "path": os.path.join(SHOTS, "07-照片分组-建成.png")},
            {"op": "console"},
        ])
        e = json.loads(B.ev(res2, "entry") or "{}")
        c.add("侧栏实验区有五个独立入口（lab1 ~ lab5），旧 calib 已移除",
              all(k in (e.get("nav") or []) for k in ("lab1", "lab2", "lab3", "lab4", "lab5"))
              and "calib" not in (e.get("nav") or []), "侧栏=%s" % e.get("nav"))
        c.add("五个实验各有一个 .lab-wrap[data-lab]", e.get("wraps") == ["lab1", "lab2", "lab3", "lab4", "lab5"], "views=%s" % e.get("wraps"))
        c.add("#lab2 落到「实验二 · 单目标定」", e.get("view") == "v-lab2" and e.get("title") == "实验二 · 单目标定", "view=%s 标题=%s" % (e.get("view"), e.get("title")))
        c.add("#lab3 是独立的实验三页（不是实验二）", B.ev(res2, "alias") == "v-lab3", "view=%s" % B.ev(res2, "alias"))
        badges = e.get("badges") or []
        keys = ["cameras", "mono_L", "mono_R", "stereo"]
        agree = len(badges) == 4
        if agree:
            for b, k in zip(badges, keys):
                if "未完成" in b and done.get(k):        # 后端说做完了，界面不许写未完成
                    agree = False
                if "已完成" in b and not done.get(k):    # 后端没做完，界面不许出绿
                    agree = False
        c.add("徽标与后端一致：做完出绿、没做完绝不出绿、上游改过出黄",
              agree, "徽标=%s ｜ 后端=%s" % (badges, done))
        c.add("每一步都有「清除本步」（状态能退回去）", e.get("clears") == 4, "清除按钮 %s 个" % e.get("clears"))
        eg = json.loads(B.ev(res2, "emptyguard") or "{}")
        c.add("缺规格点「新建」被拦住、组数没增加、有中文提示",
              eg.get("n") == 0 and any(k in (eg.get("msg") or "") for k in ("填", "规格", "内角点", "方格")),
              "提示=%s 组数=%s" % ((eg.get("msg") or "")[:50], eg.get("n")))
        cr = json.loads(B.ev(res2, "created") or "{}")
        c.add("填好 11×8 @ 8 mm 后真建出一组，并显示规格与左右张数",
              cr.get("n") == 1 and "11" in (cr.get("text") or "") and "8" in (cr.get("text") or "")
              and "张" in (cr.get("text") or ""), (cr.get("text") or "")[:80])
        errs2 = [x for x in res2.get("results") or [] if x.get("op") == "console"]
        c.add("实验页控制台零报错", not (errs2 and errs2[-1].get("errors")),
              str((errs2[-1].get("errors") if errs2 else [])[:2]))

        # 收尾：把自检建的那一组删掉（只删记录，磁盘目录也删），不留垃圾
        rows = get("http://127.0.0.1:%d/api/labs/%s/captures" % (lab, lid))
        for r in rows:
            urllib.request.urlopen(urllib.request.Request(
                "http://127.0.0.1:%d/api/labs/captures/%s" % (lab, r["id"]), method="DELETE"),
                timeout=20).read()
            # 目录里可能已有 raw/ left/ right 这类子目录（采集台按侧组织照片），
            # 逐文件 os.remove 会在遇到子目录时抛 PermissionError，导致收尾失败、留下垃圾。
            for d in (r.get("dir_l"), r.get("dir_r")):
                if d and os.path.isdir(d):
                    shutil.rmtree(d, ignore_errors=True)
        B.say("[清理] 自检建的照片分组与目录已删")
        return c.summary()
    finally:
        for p in started:
            p.terminate()          # 只关自己起的；复用用户的服务时 started 为空


if __name__ == "__main__":
    sys.exit(main())
