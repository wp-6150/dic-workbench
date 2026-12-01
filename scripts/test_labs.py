# -*- coding: utf-8 -*-
"""实验页的端到端验收（2026-11-29：手动拍照 / 方案上传 / 归档删除）。

为什么要真浏览器跑：这一层的地方全在「点了之后后端有没有真动手」——
建目录、数张数、落盘、归档、恢复。cURL 打得通不代表页面上的按钮接上了；
上一次「实验页没有编辑入口」就是接口全在、页面全空。

守的是用户能看见的五件事：
  1. 实验页有「编辑 / 删除」，不是只有一块只读记录；
  2. 点「新建一组照片文件夹」真的在磁盘上建出 xxx_L / xxx_R；
  3. 往 L 里放两张照片，页面显示「左 2 张」（张数不写死）；
  4. 上传一份 .md 方案，列表里出现它；
  5. 删除＝归档，页面出现「恢复这条实验」，点一下恢复原样。

跑完会把自检造出来的目录、文件记录、归档状态全部清掉（真库，不能留垃圾）。
用法：.venv/Scripts/python.exe scripts/test_labs.py
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import time
import urllib.request

from _browser import (ROOT, Checks, api, ensure_browser, ensure_server, ev,
                      run_ops, say)

PORT_WEB = 8000
VIEW_W, VIEW_H = 1440, 900
SHOTS = os.path.join(ROOT, "out", "迭代25-实验可编辑", "evidence")
DB = os.path.join(ROOT, "dic.db")


def _post_file_status(path, fname):
    """把一个文件按 multipart 传给接口，只返回 HTTP 状态码（用来验证后端会拦）。"""
    import mimetypes
    import urllib.error
    boundary = "----dictest%s" % os.getpid()
    body = b""
    body += ("--%s\r\n" % boundary).encode()
    body += ('Content-Disposition: form-data; name="file"; filename="%s"\r\n'
             % os.path.basename(fname)).encode()
    body += b"Content-Type: application/octet-stream\r\n\r\n"
    with open(fname, "rb") as f:
        body += f.read()
    body += ("\r\n--%s--\r\n" % boundary).encode()
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT_WEB, path),
                                 data=body, method="POST")
    req.add_header("Content-Type", "multipart/form-data; boundary=%s" % boundary)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def _post_json_status(path, body):
    """POST 一段 JSON，只回状态码 —— 用来验后端会不会拦住跳步。"""
    import urllib.error
    import urllib.request
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT_WEB, path),
                                 data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def js_click(sel_or_text):
    return ("(()=>{const t=%s;if(!t)return 'NOELEM';t.click();return 'CLICKED';})()" % sel_or_text)


def main():
    os.makedirs(SHOTS, exist_ok=True)
    server = ensure_server()
    browser = ensure_browser()
    c = Checks()
    made_dirs = []
    made_files = []
    lab_id = None
    try:
        # 先记下实验一原来的样子，跑完要还回去
        labs = api("/api/labs")
        lab = [x for x in labs if "lab1" in (x.get("tags") or [])]
        if not lab:
            raise SystemExit("[失败] 库里没有 tag=lab1 的实验，先跑 scripts/seed_labs.py")
        lab_id = lab[0]["id"]

        # 起点必须是干净的：把这一实验的标定记录清掉（否则「一开始全未完成」不成立）
        _conn = sqlite3.connect(DB)
        _conn.execute("DELETE FROM calib_stage WHERE lab_id=?", (lab_id,))
        _conn.commit(); _conn.close()

        url = "http://127.0.0.1:%d/?v=labtest#lab1" % PORT_WEB
        ops = [
            {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
            {"op": "goto", "url": url, "settle": 2500},
            {"op": "reload", "settle": 3500},
            {"op": "eval", "label": "toolbar", "await": True, "js": """(()=>{
                const q=id=>!!document.getElementById(id);
                return JSON.stringify({edit:q('lab-edit-lab1'), arch:q('lab-arch-lab1'), cap:q('cap-new-lab1'), file:q('lab-file-in-lab1')});})()"""},
            {"op": "shot", "path": os.path.join(SHOTS, "01-实验页.png")},
            # 清掉可能残留的归档态，保证起点干净
            {"op": "eval", "label": "newcap", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                document.querySelector('#cap-new-lab1').click(); await w(1800);
                const rows=[...document.querySelectorAll('#cap-list-lab1 .lab-cap .hd')].map(e=>e.textContent.trim());
                return JSON.stringify({rows});})()"""},
            # 2026-12-01（修 bug 1 / 2）：原来只断言「按钮存在」，从没点过 —— 全绿而按钮是死的。
            # 这里真点两页的「编辑」，再查全站重复 id，并看 ① 的「记录」打去哪个实验。
            {"op": "eval", "label": "edit", "await": True, "js": """(async()=>{
                const w=ms=>new Promise(r=>setTimeout(r,ms));
                const q=s=>document.querySelector(s);
                const st={};
                const closeMask=()=>{const m=document.getElementById('lab-mask'); if(m) m.classList.remove('on');};
                const clickEdit=async(v)=>{ const b=q('.lab-wrap[data-lab="'+v+'"] #lab-edit-'+v);
                  if(!b) return {found:false};
                  b.click(); await w(400);
                  const mask=document.getElementById('lab-mask');
                  const name=((document.getElementById('f-name')||{}).value||'');
                  const on=!!mask && mask.classList.contains('on');
                  closeMask(); await w(150);
                  return {found:true, open:on, name:name}; };
                const probe=async(v)=>{ const calls=[]; const real=window.fetch;
                  window.fetch=(u,o)=>{calls.push(String(u));
                    return Promise.resolve(new Response('{"ok":true,"done":{}}',
                      {status:200,headers:{'Content-Type':'application/json'}}));};
                  const b=q('.lab-wrap[data-lab="'+v+'"] #c1-save-'+v); if(b) b.click();
                  await w(900); window.fetch=real;
                  // 只留「记录这一下」自己发的 POST；后面那次 GET /api/calib/<id> 是刷新，不算
                  return calls.filter(x=>/\/cameras$/.test(x)); };
                st.lab1 = await clickEdit('lab1');
                st.save1 = await probe('lab1');
                location.hash='#lab2'; await w(2600);
                st.lab2 = await clickEdit('lab2');
                st.save2 = await probe('lab2');
                st.box2=((q('.lab-wrap[data-lab="lab2"] #calib-box-lab2')||{}).textContent||'').trim().slice(0,12);
                const ids=[...document.querySelectorAll('[id]')].map(e=>e.id);
                const dup={}; ids.forEach(i=>{dup[i]=(dup[i]||0)+1;});
                st.dupes=Object.keys(dup).filter(k=>dup[k]>1);
                location.hash='#lab1'; await w(2600);   // 后续断言都在实验一页上做
                return JSON.stringify(st);})()"""},
        ]
        res = run_ops(ops)
        page_errors = list(res.get("pageErrors") or [])
        tb = json.loads(ev(res, "toolbar") or "{}")
        c.add("实验页有「编辑」按钮", tb.get("edit") is True)
        c.add("实验页有「删除」按钮", tb.get("arch") is True)
        c.add("实验页有「新建一组照片文件夹」", tb.get("cap") is True)
        c.add("实验页有方案上传框", tb.get("file") is True)
        nc = json.loads(ev(res, "newcap") or "{}")
        rows = nc.get("rows") or []
        c.add("点一下真的出现一组照片文件夹", len(rows) >= 1, "列表：%s" % rows[:2])
        c.add("目录名符合「日期_时分」格式",
              bool(rows) and len(rows[0]) >= 13 and rows[0][:8].isdigit(),
              "第一组：%s" % (rows[0] if rows else None))

        ed = json.loads(ev(res, "edit") or "{}")
        e1, e2 = ed.get("lab1") or {}, ed.get("lab2") or {}
        c.add("实验一点「编辑」真的弹出弹窗（不是只断言按钮存在）",
              e1.get("open") is True, "弹窗=%s 名字=%s" % (e1.get("open"), e1.get("name")))
        c.add("实验二点「编辑」弹出的是实验二自己的数据",
              e2.get("open") is True and "实验二" in (e2.get("name") or ""),
              "弹窗=%s 名字=%s" % (e2.get("open"), e2.get("name")))
        c.add("两页同时在场后没有重复元素 ID", ed.get("dupes") == [],
              "重复：%s" % ((ed.get("dupes") or [])[:8],))
        c.add("实验二的「标定三步」不再停在读取中",
              (ed.get("box2") or "").startswith("标定三步"), "首屏：%s" % ed.get("box2"))
        s1, s2 = ed.get("save1") or [], ed.get("save2") or []
        c.add("两页的 ①「记录」各打自己那条实验（不串到实验一）",
              len(s1) == 1 and len(s2) == 1 and s1[0] != s2[0]
              and s1[0].startswith("/api/calib/") and s2[0].startswith("/api/calib/"),
              "实验一 %s / 实验二 %s" % (s1, s2))

        caps = api("/api/labs/%s/captures" % lab_id)
        if not caps:
            raise SystemExit("[失败] 后端读不到刚建的拍摄组")
        cap = caps[0]
        made_dirs += [cap["dir_l"], cap["dir_r"]]
        c.add("磁盘上左文件夹真的建出来了", os.path.isdir(cap["dir_l"]), cap["dir_l"])
        c.add("右文件夹也在，且名字只差 L/R",
              os.path.isdir(cap["dir_r"]) and cap["dir_r"][:-1] == cap["dir_l"][:-1],
              cap["dir_r"])
        c.add("刚建出来时张数是 0", cap["shots_l"] == 0 and cap["shots_r"] == 0,
              "L=%s R=%s" % (cap["shots_l"], cap["shots_r"]))

        # 往左相机文件夹里放两张「照片」，看页面是不是按目录实时数
        for n in ("selftest-a.png", "selftest-b.jpg"):
            open(os.path.join(cap["dir_l"], n), "wb").write(b"x")
        caps2 = api("/api/labs/%s/captures" % lab_id)
        c.add("放两张后接口读到左 2 张", caps2[0]["shots_l"] == 2, "L=%s" % caps2[0]["shots_l"])

        # 上传一份方案（真文件、真落盘）
        sample = os.path.join(ROOT, ".scratch", "方案自检.md")
        with open(sample, "w", encoding="utf-8") as f:
            f.write("# 自检用方案\n\n这份文件由 scripts/test_labs.py 生成，跑完会删掉。\n")
        ops2 = [
            {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
            {"op": "reload", "settle": 3000},
            {"op": "eval", "label": "counts", "await": True, "js": """(()=>{
                const t=(document.getElementById('cap-list-lab1')||{}).textContent||'';
                return JSON.stringify({has2: t.indexOf('左 2 张')>=0, text: t.slice(0,120)});})()"""},
            {"op": "setFiles", "sel": "#lab-file-in-lab1", "files": [sample], "settle": 2500},
            {"op": "shot", "path": os.path.join(SHOTS, "02-上传方案后.png")},
            {"op": "eval", "label": "afterUpload", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                await w(600);
                const t=(document.getElementById('lab-file-list-lab1')||{}).textContent||'';
                return JSON.stringify({text:t.slice(0,160), hasFile:t.indexOf('方案自检.md')>=0});})()"""},
            # 归档 → 出现恢复按钮
        ]
        # ---- 标定三步：起点未完成 → 依次记录 → 全部完成（顺序强制另用 API 验） ----
        # ---- 三块真 Tab + 空状态给下一步（评审 P1-6 / P1-7）----
        res_tab = run_ops([
            {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
            {"op": "reload", "settle": 3000},
            {"op": "eval", "label": "tab", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                await w(600);
                const tabs=[...document.querySelectorAll('.lab-tab')];
                const on=()=>['rec','shots','files'].filter(k=>{const p=document.getElementById('lab-pane-'+k+'-lab1');
                  return p&&!p.classList.contains('hide');});
                const a=on();
                const b0=tabs[1]; b0.click(); await w(350); const b=on();
                const aria=tabs.map(t=>t.getAttribute('aria-selected'));
                tabs[2].click(); await w(500);
                const empty=(document.getElementById('lab-file-list-lab1')||{}).textContent||'';
                tabs[0].click(); await w(400);
                const recEmpty=(document.getElementById('lab-rec-lab1')||{}).textContent||'';
                return JSON.stringify({n:tabs.length, roles:tabs.map(t=>t.getAttribute('role')), a, b, aria,
                  fileHint:empty.indexOf('选择文件')>=0, recHint:recEmpty.indexOf('「编辑」')>=0});})()"""},
            {"op": "shot", "path": os.path.join(SHOTS, "06-实验页Tab.png")},
        ])
        page_errors += list(res_tab.get("pageErrors") or [])
        tb2 = json.loads(ev(res_tab, "tab") or "{}")
        c.add("实验页三块是真 Tab（role=tab，可切换）",
              tb2.get("n") == 3 and set(tb2.get("roles") or []) == {"tab"} and tb2.get("a") == ["rec"],
              "标签 %s；初始显示 %s" % (tb2.get("n"), tb2.get("a")))
        c.add("点「照片」只显示照片面板", tb2.get("b") == ["shots"], "切到 %s" % tb2.get("b"))
        c.add("aria-selected 跟着切换", (tb2.get("aria") or [])[1] == "true", "aria=%s" % tb2.get("aria"))
        c.add("方案为空时告诉你下一步怎么传", tb2.get("fileHint") is True, "")
        c.add("记录为空时告诉你去点「编辑」", tb2.get("recHint") is True, "")

        res_calib = run_ops([
            {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
            {"op": "reload", "settle": 3000},
            {"op": "eval", "label": "steps0", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                await w(700);
                const box=document.getElementById('calib-box-lab1');
                if(!box) return JSON.stringify({err:'no-box'});
                const t=box.textContent;
                return JSON.stringify({has3:!!document.getElementById('c1-save-lab1')&&!!document.getElementById('c2-save-l-lab1')&&!!document.getElementById('c3-save-lab1'),
                  pending:(t.match(/未完成/g)||[]).length, ticks0:(t.match(/✓/g)||[]).length});})()"""},
            {"op": "eval", "label": "steps1", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const set=(id,v)=>{const e=document.getElementById(id+'-lab1'); if(e) e.value=v;};
                const click=id=>{const e=document.getElementById(id+'-lab1'); if(e) e.click();};
                set('c1-l','1'); set('c1-r','2'); click('c1-save'); await w(1500);
                set('c2-lf','2010'); set('c2-lc','1290'); set('c2-lr','0.24'); click('c2-save-l'); await w(1500);
                set('c2-rf','2009'); set('c2-rc','1284'); set('c2-rr','0.26'); click('c2-save-r'); await w(1500);
                set('c3-base','168.2'); set('c3-rms','0.31'); click('c3-save'); await w(1800);
                const t=document.getElementById('calib-box-lab1').textContent;
                return JSON.stringify({done:(t.match(/已完成/g)||[]).length, pending:(t.match(/未完成/g)||[]).length,
                  ticks:(t.match(/✓/g)||[]).length});})()"""},
            {"op": "shot", "path": os.path.join(SHOTS, "05-标定三步.png")},
        ])
        page_errors += list(res_calib.get("pageErrors") or [])
        st0 = json.loads(ev(res_calib, "steps0") or "{}")
        st1 = json.loads(ev(res_calib, "steps1") or "{}")
        c.add("相机标定页有「获取相机 → 单目标定 → 双目标定」三块",
              st0.get("has3") is True, "三块按钮齐全=%s" % st0.get("has3"))
        # ② 的徽标写的是「L — · R —」，不含「未完成」三个字，所以起点只有 ①③ 两块写未完成
        c.add("三步一开始都没做完",
              st0.get("pending") is not None and st0.get("pending") >= 2 and st0.get("ticks0", 0) == 0,
              "未完成 %s 个；打勾 %s 个" % (st0.get("pending"), st0.get("ticks0")))
        # 别用「x or 默认值」判 0 —— 0 会被当成假值（这里踩过一次）
        _pend = st1.get("pending")
        c.add("依次记录后三步都变成已完成",
              _pend == 0 and (st1.get("done") or 0) >= 2 and (st1.get("ticks") or 0) >= 2,
              "已完成 %s / 未完成 %s / 打勾 %s" % (st1.get("done"), _pend, st1.get("ticks")))
        calib = api("/api/calib/%s" % lab_id)
        c.add("后端把四段结果都记下来了（相机 + L + R + 双目）",
              all(calib["done"].values()) and len(calib["items"]) >= 4,
              "done=%s 段数=%s" % (calib["done"], len(calib["items"])))
        # 顺序强制：清空后跳步必须被拒（用接口直接验，避免页面里留一条红色网络错误）
        conn = sqlite3.connect(DB)
        conn.execute("DELETE FROM calib_stage WHERE lab_id=?", (lab_id,))
        conn.commit(); conn.close()
        code_mono = _post_json_status("/api/calib/%s/mono" % lab_id, {"side": "L", "fx": 2010})
        c.add("没确认相机就做单目标定会被拒", code_mono == 409, "HTTP %s" % code_mono)

        res2 = run_ops(ops2)
        page_errors += list(res2.get("pageErrors") or [])

        cnt = json.loads(ev(res2, "counts") or "{}")
        c.add("刷新页面后显示「左 2 张」（张数不写死）", cnt.get("has2") is True, cnt.get("text"))

        up = json.loads(ev(res2, "afterUpload") or "{}")
        c.add("上传的 .md 方案出现在列表里", up.get("hasFile") is True, up.get("text"))

        files = api("/api/labs/%s/files" % lab_id)
        c.add("后端记下了这份方案", any(f["name"] == "方案自检.md" for f in files),
              "共 %d 个" % len(files))
        # 只传了一次就必须只有一条：当初的 bug 就是同一文件被传了两遍
        c.add("只传一次就只留一条记录（防重复上传）", len(files) == 1, "共 %d 条" % len(files))
        if files:
            # 接口故意不返回磁盘路径（少暴露本机目录），落盘与否直接查库确认
            conn = sqlite3.connect(DB)
            row = conn.execute("SELECT path FROM lab_file WHERE lab_id=? ORDER BY created_at DESC LIMIT 1",
                               (lab_id,)).fetchone()
            conn.close()
            path = row[0] if row else ""
            c.add("文件真的落盘了（不是只写数据库）", bool(path) and os.path.isfile(path), path)

        # 归档单独跑一次：接口在归档后按设计就是 404，不能和文件校验挤在同一批里
        res_arch = run_ops([
            {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
            {"op": "eval", "label": "archive", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                window.confirm=()=>true;
                document.getElementById('lab-arch-lab1').click(); await w(1800);
                const box=document.querySelector('.lab-wrap[data-lab="lab1"]');
                return JSON.stringify({hasRestore:!!document.getElementById('lab-restore-lab1'),
                  head:(box.querySelector('.lab-head')||{}).textContent||''});})()"""},
            {"op": "shot", "path": os.path.join(SHOTS, "03-归档后.png")},
        ])
        page_errors += list(res_arch.get("pageErrors") or [])
        ar = json.loads(ev(res_arch, "archive") or "{}")
        c.add("删除后页面出现「恢复这条实验」", ar.get("hasRestore") is True, ar.get("head"))
        live = api("/api/labs")
        gone = api("/api/labs/deleted")
        c.add("归档后从在册列表消失、进归档表",
              (not any(x["id"] == lab_id for x in live)) and any(x["id"] == lab_id for x in gone),
              "在册有=%s 归档有=%s" % (any(x["id"] == lab_id for x in live),
                                     any(x["id"] == lab_id for x in gone)))

        ops3 = [
            {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
            {"op": "reload", "settle": 3000},
            {"op": "eval", "label": "restore", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const b=document.getElementById('lab-restore-lab1'); if(!b) return JSON.stringify({err:'no-restore'});
                b.click(); await w(1800);
                return JSON.stringify({hasEdit:!!document.getElementById('lab-edit-lab1'),
                  hasArch:!!document.getElementById('lab-arch-lab1')});})()"""},
            {"op": "shot", "path": os.path.join(SHOTS, "04-恢复后.png")},
        ]
        res3 = run_ops(ops3)
        page_errors += list(res3.get("pageErrors") or [])

        rs = json.loads(ev(res3, "restore") or "{}")
        c.add("点恢复后回到可编辑状态",
              rs.get("hasEdit") is True and rs.get("hasArch") is True)

        # 格式白名单与 50 MB 上限：真的往接口打一次，不写「假设它会拦」
        bad = os.path.join(ROOT, ".scratch", "selftest.exe")
        open(bad, "wb").write(b"MZ")
        code = _post_file_status("/api/labs/%s/files" % lab_id, bad)
        c.add("乱格式（.exe）被后端拒掉", code == 400, "HTTP %s" % code)
        big = os.path.join(ROOT, ".scratch", "selftest-big.pdf")
        with open(big, "wb") as f:
            f.write(b"%PDF-1.4\n")
            f.seek(51 * 1024 * 1024)
            f.write(b"\0")
        code2 = _post_file_status("/api/labs/%s/files" % lab_id, big)
        c.add("超过 50 MB 被后端拒掉", code2 == 413, "HTTP %s" % code2)
        for p in (bad, big):
            if os.path.isfile(p):
                os.remove(p)
        left = api("/api/labs/%s/files" % lab_id)
        c.add("两次被拒都没在库里留下垃圾记录",
              all(f["name"] not in ("selftest.exe", "selftest-big.pdf") for f in left),
              "库里 %d 条" % len(left))
        c.add("控制台零报错", not page_errors, "报错：%s" % str(page_errors)[:160])
        say("[截图] %s" % SHOTS)
        return c.summary()
    finally:
        # 清理：删掉这次造的目录、文件记录、磁盘文件；把实验一恢复成在册
        try:
            conn = sqlite3.connect(DB)
            if lab_id:
                for (p,) in conn.execute("SELECT path FROM lab_file WHERE lab_id=?", (lab_id,)).fetchall():
                    try:
                        if os.path.isfile(p):
                            os.remove(p)
                    except OSError:
                        pass
                conn.execute("DELETE FROM lab_file WHERE lab_id=?", (lab_id,))
                conn.execute("DELETE FROM lab_capture WHERE lab_id=?", (lab_id,))
                conn.execute("DELETE FROM calib_stage WHERE lab_id=?", (lab_id,))
                conn.execute("UPDATE lab SET deleted_at=NULL WHERE id=?", (lab_id,))
                conn.commit()
            conn.close()
            for d in made_dirs:
                if not (d and os.path.isdir(d)):
                    continue
                # 目录里可能还留着自检造的假图（.png/.jpg），不清掉就永远删不掉这个目录 ——
                # 这是实测踩过的：清理逻辑只删空目录，结果 runs 下攒了一排空壳。
                for n in os.listdir(d):
                    if n.startswith("selftest-"):
                        os.remove(os.path.join(d, n))
                if not os.listdir(d):
                    os.rmdir(d)
            sample = os.path.join(ROOT, ".scratch", "方案自检.md")
            if os.path.isfile(sample):
                os.remove(sample)
            say("[清理] 自检造的目录与记录已删，实验一已恢复在册")
        except Exception as e:  # 清理失败要说出来，不能假装干净
            say("[警告] 清理没做完：%s" % e)
        if browser is not None:
            browser.terminate()
        if server is not None:
            server.terminate()


if __name__ == "__main__":
    sys.exit(main())
