#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""相机标定页验收 · 第 6～9 组（照片分组 / 递归数张数 / 方案与 Tab / 归档恢复）。

这几段会真建目录、真写 board.json、真传文件、真归档又恢复：
自检自己造的东西记进 made_dirs，由主脚本在 finally 里删干净。
"""
from __future__ import annotations

import json
import os

from _browser import ROOT, api, ev, run_ops
from labs_api import BASE, VIEW_H, VIEW_W, db_rows, js_shot, status_of


def board_group_and_counts(c, lab_id, made_dirs, note_errors):
    """第 6～7 组：棋盘格三样必填 → 建组真的落库落盘；张数是递归数出来的真数。"""
    # ---------------- 6. 照片分组：棋盘格三样必填 ----------------
    res = run_ops([
        {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
        {"op": "reload", "settle": 3200},
        {"op": "eval", "label": "before", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            await w(700);
            const tab=document.getElementById('lab-tab-data-lab1'); if(tab) tab.click(); await w(300);
            const n0=document.querySelectorAll('#cap-list-lab1 .lab-cap').length;
            const set=(id,v)=>{const e=document.getElementById(id+'-lab1'); if(e) e.value=v;};
            set('cap-bc','9'); set('cap-br','6');
            document.getElementById('cap-new-lab1').click(); await w(1200);
            const n1=document.querySelectorAll('#cap-list-lab1 .lab-cap').length;
            const msg=(document.getElementById('cap-new-msg-lab1')||{}).textContent||'';
            return JSON.stringify({n0:n0, n1:n1, msg:msg.trim()});})()"""},
        {"op": "eval", "label": "create", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            const set=(id,v)=>{const e=document.getElementById(id+'-lab1'); if(e) e.value=v;};
            set('cap-sq','25');
            document.getElementById('cap-new-lab1').click(); await w(2200);
            const caps=[...document.querySelectorAll('#cap-list-lab1 .lab-cap')];
            const last=caps[0]||{};
            return JSON.stringify({n:caps.length, text:(last.textContent||'').trim(),
              opens:last.querySelectorAll?last.querySelectorAll('[data-copen]').length:0,
              sides:last.querySelectorAll?[...last.querySelectorAll('[data-copen]')].map(b=>b.getAttribute('data-side')):[],
              del:last.querySelectorAll?last.querySelectorAll('[data-cdel]').length:0});})()"""},
        js_shot("after-标定-04-照片分组.png"),
    ])
    note_errors(res)
    bf = json.loads(ev(res, "before") or "{}")
    cr = json.loads(ev(res, "create") or "{}")
    c.add("棋盘格少填一样就不让建组，并给出中文提示",
          bf.get("n1") == bf.get("n0") and "三样都要填" in (bf.get("msg") or ""),
          "建组前 %s 组 / 后 %s 组；提示：%s" % (bf.get("n0"), bf.get("n1"), bf.get("msg")))
    c.add("三样填齐后新建成功，列表里出现这一组",
          (cr.get("n") or 0) == (bf.get("n0") or 0) + 1, "现在 %s 组" % cr.get("n"))
    c.add("每组的按钮是「打开左 / 打开右 / 删除组」",
          cr.get("opens") == 2 and cr.get("sides") == ["L", "R"] and cr.get("del") == 1,
          "打开按钮=%s 侧=%s 删除=%s" % (cr.get("opens"), cr.get("sides"), cr.get("del")))
    c.add("列表里写清了棋盘格规格",
          "棋盘格 9 × 6 内角点" in (cr.get("text") or "") and "方格 25" in (cr.get("text") or ""),
          (cr.get("text") or "")[:80])

    caps = api("/api/labs/%s/captures" % lab_id)
    mine = caps[0] if caps else None
    if not mine:
        raise SystemExit("[失败] 后端读不到刚建的照片分组")
    made_dirs += [mine["dir_l"], mine["dir_r"]]
    row = db_rows("SELECT board_cols,board_rows,square_mm FROM lab_capture WHERE id=?",
                  (mine["id"],))
    c.add("棋盘格三样落到库里（board_cols/board_rows/square_mm）",
          bool(row) and row[0]["board_cols"] == 9 and row[0]["board_rows"] == 6
          and abs(row[0]["square_mm"] - 25.0) < 1e-6,
          "库：%s" % (row[0] if row else None))
    for side, d in (("L", mine["dir_l"]), ("R", mine["dir_r"])):
        bj = os.path.join(d, "board.json")
        ok = os.path.isfile(bj)
        body = json.load(open(bj, encoding="utf-8")) if ok else {}
        c.add("%s 文件夹里有 board.json 且内容对" % ("左" if side == "L" else "右"),
              ok and body.get("cols") == 9 and body.get("rows") == 6
              and body.get("square_mm") == 25.0 and body.get("lab_id") == lab_id
              and body.get("session") == mine["session"], str(body))

    # ---------------- 7. 张数是递归数出来的真数 ----------------
    for side, d in (("L", mine["dir_l"]), ("R", mine["dir_r"])):
        raw = os.path.join(d, "raw", "left" if side == "L" else "right")
        os.makedirs(raw, exist_ok=True)
        for i in range(1, (3 if side == "L" else 4)):
            open(os.path.join(raw, "P%04d_%s.png" % (i, side)), "wb").write(b"x")
    caps2 = [x for x in api("/api/labs/%s/captures" % lab_id) if x["id"] == mine["id"]][0]
    c.add("raw\left / raw\right 子目录里的照片被数到了（左 2 张 / 右 3 张）",
          caps2["shots_l"] == 2 and caps2["shots_r"] == 3,
          "L=%s R=%s" % (caps2["shots_l"], caps2["shots_r"]))

    res = run_ops([
        {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
        {"op": "reload", "settle": 3200},
        {"op": "eval", "label": "counts", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            await w(800);
            const t=(document.getElementById('cap-list-lab1')||{}).textContent||'';
            return JSON.stringify({has2:t.indexOf('左 2 张')>=0,
              has3:t.indexOf('右 3 张')>=0, text:t.slice(0,120)});})()"""},
        {"op": "eval", "label": "openSide", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            const calls=[]; const real=window.fetch;
            window.fetch=(u,o)=>{calls.push(String(u));
              return Promise.resolve(new Response('{"ok":true,"opened":"X"}',
                {status:200,headers:{'Content-Type':'application/json'}}));};
            const l=document.querySelector('#cap-list-lab1 [data-copen][data-side="L"]');
            const r=document.querySelector('#cap-list-lab1 [data-copen][data-side="R"]');
            if(l) l.click(); await w(500);
            if(r) r.click(); await w(500);
            window.fetch=real;
            return JSON.stringify({calls:calls});})()"""},
    ])
    note_errors(res)
    cnt = json.loads(ev(res, "counts") or "{}")
    c.add("刷新后页面显示左 2 张 / 右 3 张（不是永远 0）",
          cnt.get("has2") is True and cnt.get("has3") is True, cnt.get("text"))
    op = json.loads(ev(res, "openSide") or "{}")
    calls = op.get("calls") or []
    c.add("打开左 / 打开右 分别打对应的目录",
          len(calls) == 2 and "side=L" in calls[0] and "side=R" in calls[1],
          "请求：%s" % calls)

    # 删组：只删记录，磁盘文件不动
    code_del = status_of("/api/labs/captures/%s" % mine["id"], "DELETE")
    left = [x for x in api("/api/labs/%s/captures" % lab_id) if x["id"] == mine["id"]]
    c.add("删组只删库里那一条，磁盘文件夹还留着",
          code_del == 200 and not left
          and os.path.isdir(mine["dir_l"]) and os.path.isdir(mine["dir_r"]),
          "HTTP %s；库里剩 %s 条" % (code_del, len(left)))


def tabs_upload_archive(c, lab_id, note_errors):
    """第 8～9 组：三块真 Tab、方案上传只留一条记录、删除＝归档且能恢复。"""
    # ---------------- 8. 方案上传 / 三块 Tab ----------------
    sample = os.path.join(ROOT, ".scratch", "方案自检.md")
    os.makedirs(os.path.dirname(sample), exist_ok=True)
    with open(sample, "w", encoding="utf-8") as f:
        f.write("# 自检用方案\n\n这份文件由 scripts/test_labs.py 生成，跑完会删掉。\n")
    res = run_ops([
        {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
        {"op": "reload", "settle": 3000},
        {"op": "eval", "label": "tab", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            await w(700);
            const tabs=[...document.querySelectorAll('.lab-tab')];
            const labels=tabs.map(t=>t.textContent.trim());
            const on=()=>['plan','tools','data','conclusion'].filter(k=>{const p=document.getElementById('lab-pane-'+k+'-lab1');
              return p&&!p.classList.contains('hide');});
            const a=on();
            tabs[1].click(); await w(350); const b=on();
            const aria=tabs.map(t=>t.getAttribute('aria-selected'));
            tabs[2].click(); await w(500); const c=on();
            const empty=(document.getElementById('lab-file-list-lab1')||{}).textContent||'';
            tabs[3].click(); await w(500); const d=on();
            tabs[0].click(); await w(400);
            const rec=(document.getElementById('lab-pane-plan-lab1')||{}).textContent||'';
            return JSON.stringify({n:tabs.length, labels:labels, roles:tabs.map(t=>t.getAttribute('role')), a:a, b:b, c:c, d:d, aria:aria,
              fileHint:empty.indexOf('选择文件')>=0,
              recOk:rec.indexOf('实验一：单目标定')>=0&&rec.indexOf('目标')>=0&&rec.indexOf('方法')>=0&&rec.indexOf('流程')>=0});})()"""},
        {"op": "setFiles", "sel": "#lab-file-in-lab1", "files": [sample], "settle": 2600},
        {"op": "eval", "label": "afterUpload", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            await w(1200);
            const box=document.getElementById('lab-file-list-lab1');
            const t=(box||{}).textContent||'';
            return JSON.stringify({text:t.slice(0,160), hasFile:t.indexOf('方案自检.md')>=0,
              hasBox:!!box,
              files:[...document.querySelectorAll('.lab-file .nm')].map(e=>e.textContent)});})()"""},
        {"op": "eval", "label": "afterUpload2", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            await w(1500);
            const box=document.getElementById('lab-file-list-lab1');
            const t=(box||{}).textContent||'';
            return JSON.stringify({text:t.slice(0,160), hasFile:t.indexOf('方案自检.md')>=0});})()"""},
        js_shot("after-标定-05-方案与Tab.png"),
    ])
    note_errors(res)
    tb2 = json.loads(ev(res, "tab") or "{}")
    c.add("实验页四个真 Tab（方案 / 工具 / 数据 / 结论，role=tab）",
          tb2.get("n") == 4 and set(tb2.get("roles") or []) == {"tab"}
          and tb2.get("labels") == ["方案", "工具", "数据", "结论"] and tb2.get("a") == ["plan"],
          "标签 %s；初始显示 %s" % (tb2.get("labels"), tb2.get("a")))
    c.add("点「工具」只显示工具面板", tb2.get("b") == ["tools"], "切到 %s" % tb2.get("b"))
    c.add("点「数据」只显示数据面板", tb2.get("c") == ["data"], "切到 %s" % tb2.get("c"))
    c.add("点「结论」只显示结论面板", tb2.get("d") == ["conclusion"], "切到 %s" % tb2.get("d"))
    c.add("aria-selected 跟着切换", (tb2.get("aria") or [])[1] == "true", "aria=%s" % tb2.get("aria"))
    c.add("方案为空时告诉你下一步怎么传", tb2.get("fileHint") is True, "")
    c.add("方案页显示实验名称 / 目标 / 方法 / 流程", tb2.get("recOk") is True, "")
    up = json.loads(ev(res, "afterUpload") or "{}")
    c.add("上传的 .md 方案出现在列表里", up.get("hasFile") is True, up.get("text"))
    files = api("/api/labs/%s/files" % lab_id)
    c.add("后端记下了这份方案", any(f["name"] == "方案自检.md" for f in files),
          "共 %d 个" % len(files))
    c.add("只传一次就只留一条记录（防重复上传）", len(files) == 1, "共 %d 条" % len(files))
    if files:
        row = db_rows("SELECT path FROM lab_file WHERE lab_id=? ORDER BY created_at DESC LIMIT 1",
                      (lab_id,))
        path = row[0]["path"] if row else ""
        c.add("文件真的落盘了（不是只写数据库）", bool(path) and os.path.isfile(path), path)

    # ---------------- 9. 归档 → 恢复 ----------------
    res = run_ops([
        {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
        {"op": "eval", "label": "archive", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            const b=document.getElementById('lab-arch-lab1');
            if(!b) return JSON.stringify({err:'no-arch-btn',
              head:((document.querySelector('.lab-wrap[data-lab="lab1"] .lab-head')||{}).textContent||''),
              btns:[...document.querySelectorAll('.lab-wrap .btn')].map(e=>e.id)});
            window.confirm=()=>true;
            b.click(); await w(2200);
            return JSON.stringify({hasRestore:!!document.getElementById('lab-restore-lab1'),
              head:((document.querySelector('.lab-wrap[data-lab="lab1"] .lab-head')||{}).textContent||'')});})()"""},
        js_shot("after-标定-06-归档后.png"),
    ])
    note_errors(res)
    ar = json.loads(ev(res, "archive") or "{}")
    c.add("删除后页面出现「恢复这条实验」", ar.get("hasRestore") is True, ar.get("head"))
    live = api("/api/labs")
    gone = api("/api/labs/deleted")
    c.add("归档后从在册列表消失、进归档表",
          (not any(x["id"] == lab_id for x in live)) and any(x["id"] == lab_id for x in gone),
          "在册有=%s 归档有=%s" % (any(x["id"] == lab_id for x in live),
                                 any(x["id"] == lab_id for x in gone)))

    res = run_ops([
        {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
        {"op": "reload", "settle": 3000},
        {"op": "eval", "label": "restore", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            const b=document.getElementById('lab-restore-lab1');
            if(!b) return JSON.stringify({err:'no-restore'});
            b.click(); await w(1800);
            return JSON.stringify({hasEdit:!!document.getElementById('lab-edit-lab1'),
              hasArch:!!document.getElementById('lab-arch-lab1')});})()"""},
        js_shot("after-标定-07-恢复后.png"),
    ])
    note_errors(res)
    rs = json.loads(ev(res, "restore") or "{}")
    c.add("点恢复后回到可编辑状态",
          rs.get("hasEdit") is True and rs.get("hasArch") is True)
    # 兜底：恢复没成的话后面的上传/格式断言都会撞 404，先把这条实验拉回在册
    if not any(x["id"] == lab_id for x in api("/api/labs")):
        status_of("/api/labs/%s/restore" % lab_id, "POST")


def edit_roundtrip(c, lab_id, note_errors):
    """第 10 组：编辑不是假编辑 —— 回填已有流程、改目标/加数据后页面与后端都变，刷新仍在。"""
    res = run_ops([
        {"op": "viewport", "width": VIEW_W, "height": VIEW_H},
        {"op": "goto", "url": BASE + "/?v=labtest#lab1", "settle": 3000},
        {"op": "reload", "settle": 3200},
        {"op": "eval", "label": "open", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            document.getElementById('lab-tab-data-lab1').click(); await w(300);
            document.getElementById('lab-edit-lab1').click(); await w(500);
            const rows=[...document.querySelectorAll('#rep-steps .rep-row')].map(r=>[...r.querySelectorAll('[data-k]')].map(i=>i.value));
            return JSON.stringify({name:(document.getElementById('f-name')||{}).value, step0:rows[0]||[]});})()"""},
        {"op": "eval", "label": "save", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
            document.getElementById('f-goal').value += '［编辑自检］';
            document.querySelector('[data-add=\"data\"]').click();
            const rows=[...document.querySelectorAll('#rep-data .rep-row')]; const r=rows[rows.length-1];
            r.querySelector('[data-k=\"name\"]').value='自检量'; r.querySelector('[data-k=\"value\"]').value='1.23'; r.querySelector('[data-k=\"unit\"]').value='mm';
            document.getElementById('lab-save').click(); await w(1800);
            const dp=document.getElementById('lab-pane-data-lab1'); const pp=document.getElementById('lab-pane-plan-lab1');
            return JSON.stringify({dataHas:dp.textContent.indexOf('自检量')>=0, goalHas:pp.textContent.indexOf('［编辑自检］')>=0});})()"""},
        {"op": "reload", "settle": 3200},
        {"op": "eval", "label": "persist", "await": True, "js": """(()=>{const dp=document.getElementById('lab-pane-data-lab1'); const pp=document.getElementById('lab-pane-plan-lab1');
            return JSON.stringify({dataHas:dp.textContent.indexOf('自检量')>=0, goalHas:pp.textContent.indexOf('［编辑自检］')>=0});})()"""},
        js_shot("after-标定-08-编辑保存.png"),
    ])
    note_errors(res)
    op = json.loads(ev(res, "open") or "{}")
    sv = json.loads(ev(res, "save") or "{}")
    ps = json.loads(ev(res, "persist") or "{}")
    c.add("编辑弹层能回填已有流程（不是空白）", bool(op.get("step0") and op["step0"][0]), str(op.get("step0")))
    c.add("保存后数据页出现新增数据、方案页显示修改的目标", sv.get("dataHas") is True and sv.get("goalHas") is True, str(sv))
    c.add("刷新后修改仍在（真保存，不是假编辑）", ps.get("dataHas") is True and ps.get("goalHas") is True, str(ps))
    d0 = api("/api/experiment/lab1/content")
    c.add("内容接口返回数据摘要与结论报告", d0.get("ok") is True and len(d0.get("summary") or "") > 10
          and len(d0.get("report") or "") > 200, "摘要=%d 字 报告=%d 字" % (len(d0.get("summary") or ""), len(d0.get("report") or "")))
    api("/api/experiment/lab1/content", "POST", {"report": '<div class="exp-report"><h2>自检改稿</h2></div>', "summary": "<p>自检摘要</p>"})
    d1 = api("/api/experiment/lab1/content")
    c.add("保存改稿后再次读取到的是改稿", d1.get("report_custom") is True and "自检改稿" in (d1.get("report") or "")
          and d1.get("summary_custom") is True and "自检摘要" in (d1.get("summary") or ""), "custom=True")
    api("/api/experiment/lab1/content/report", "DELETE")
    api("/api/experiment/lab1/content/summary", "DELETE")
    d2 = api("/api/experiment/lab1/content")
    c.add("恢复默认后回到默认稿", d2.get("report_custom") is False and d2.get("summary_custom") is False
          and "实验一" in (d2.get("report") or ""), "custom=False")
