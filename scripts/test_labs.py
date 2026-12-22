# -*- coding: utf-8 -*-
"""实验页的端到端验收（2026-12-19：四个独立实验；本脚本重点验单目标定页 + 方案/工具/数据/结论四页签 + 三步可撤销 + 分组带棋盘格规格）。

为什么要真浏览器跑：这一层的事全在「点了之后后端有没有真动手」——
建目录、递归数张数、写 board.json、真删掉某一段、归档、恢复。
cURL 打得通不代表页面上的按钮接上了（「实验页没有编辑入口」就是这么来的）。

守的是用户能看见的七件事：
  1. 侧栏「实验」下四个独立入口（lab1 / lab2 / lab3 / lab4），四个实验页都不空白、旧地址 #calib 落到实验二；
  2. 标定三步的徽标跟后端 done 一致：没做就是灰「未完成」，不许一直绿；
  3. 「清除本步」真的删掉那一段、徽标立刻变（不是整页重载）、别的段不被连带；
  4. 清掉上游再记录下游会被顺序守卫拦住（409），页面上给中文提示；
  5. 建照片分组必须先填棋盘格三样；建完两边各有 board.json；
     张数递归数到 raw\left / raw\right；打开左/右分别打对应目录；删组只删记录不动磁盘；
  6. 实验页四个真 Tab（方案/工具/数据/结论）、方案上传、乱格式与 50 MB 会被拒；
  7. 删除＝归档且能在页面上恢复。

跑完把自检造的目录、文件、标定段全部还原（真库，不能留垃圾）。
用法：.venv/Scripts/python.exe scripts/test_labs.py
拆分后：取数层 scripts/labs_api.py、第 1～5 组 scripts/labs_calib_steps.py、
第 6～9 组 scripts/labs_capture_files.py；本文件只留命令行入口 main()、
清场与还原（finally）、结论汇总与退出码。
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import sys

from _browser import ROOT, Checks, api, ensure_browser, ensure_server, say
from labs_api import DB, SHOTS, _post_file_status, status_of
from labs_calib_steps import (clear_stereo, entry_and_landing,
                              guard_and_invalidate, record_all_steps,
                              steps_start_all_gray)
from labs_capture_files import board_group_and_counts, edit_roundtrip, tabs_upload_archive


def main():
    os.makedirs(SHOTS, exist_ok=True)
    server = ensure_server()
    browser = ensure_browser()
    c = Checks()
    made_dirs = []
    lab_id = None
    stage_backup = []
    cap_backup = []
    lab_backup = None
    try:
        labs = api("/api/labs")
        hit = ([x for x in labs if "lab2" in (x.get("tags") or [])]
               or [x for x in labs if "calib" in (x.get("tags") or [])]
               or [x for x in labs if "lab1" in (x.get("tags") or [])])
        if not hit:
            raise SystemExit("[失败] 库里没有 tag=lab2 的单目标定实验，先确认 data/labs.json 已迁移")
        lab_id = hit[0]["id"]

        # 起点必须是干净的：把这一实验的标定段先备份再清空（跑完原样还回去）
        conn = sqlite3.connect(DB)
        conn.row_factory = sqlite3.Row
        cur = conn.execute("SELECT * FROM calib_stage WHERE lab_id=?", (lab_id,))
        stage_backup = [dict(r) for r in cur.fetchall()]
        # 照片分组也先备份再清：自检会自己建一组、自己删，但不该顺手把用户原有的组抹掉
        cap_backup = [dict(r) for r in conn.execute(
            "SELECT * FROM lab_capture WHERE lab_id=?", (lab_id,)).fetchall()]
        row = conn.execute("SELECT * FROM lab WHERE id=?", (lab_id,)).fetchone()
        lab_backup = dict(row) if row else None
        conn.execute("DELETE FROM calib_stage WHERE lab_id=?", (lab_id,))
        conn.execute("DELETE FROM lab_capture WHERE lab_id=?", (lab_id,))
        conn.commit()
        conn.close()
        say("[起点] %s 的标定段已清空（备份 %d 条，照片分组备份 %d 条，跑完都还原）"
            % (lab_id, len(stage_backup), len(cap_backup)))

        page_errors = []
        guard_409 = []

        def note_errors(r):
            """记页面的网络/日志错误。唯一例外：顺序守卫那一次是我们故意点出来的 409 ——
            浏览器会把它记成一条「network 失败」，而且后续每个 CDP 连接都可能重播一次。
            那不是「控制台报错」，单独记账，最后单独断言。"""
            for e in (r.get("pageErrors") or []):
                if "409" in e:
                    if e not in guard_409:
                        guard_409.append(e)
                else:
                    page_errors.append(e)

        entry_and_landing(c, note_errors)
        steps_start_all_gray(c, lab_id, note_errors)
        record_all_steps(c, lab_id, note_errors)
        clear_stereo(c, lab_id, note_errors)
        guard_and_invalidate(c, lab_id, note_errors, guard_409)
        board_group_and_counts(c, lab_id, made_dirs, note_errors)
        tabs_upload_archive(c, lab_id, note_errors)
        edit_roundtrip(c, lab_id, note_errors)

        # ---------------- 10. 格式白名单与 50 MB 上限 ----------------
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
        c.add("控制台零脚本报错（唯一的网络日志是顺序守卫那一次 409）",
              not page_errors, "报错：%s / 409=%s" % (str(page_errors)[:160], guard_409))
        say("[截图] %s" % SHOTS)
        return c.summary()
    finally:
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
                for r in stage_backup:
                    keys = list(r.keys())
                    conn.execute("INSERT INTO calib_stage(%s) VALUES(%s)"
                                 % (",".join(keys), ",".join("?" * len(keys))),
                                 [r[k] for k in keys])
                for r in cap_backup:
                    keys = list(r.keys())
                    conn.execute("INSERT INTO lab_capture(%s) VALUES(%s)"
                                 % (",".join(keys), ",".join("?" * len(keys))),
                                 [r[k] for k in keys])
                if lab_backup:
                    cols = ('part', 'name', 'goal', 'method', 'steps', 'data', 'results', 'status', 'owner', 'tags')
                    conn.execute("UPDATE lab SET " + ", ".join(c + "=?" for c in cols) + ", deleted_at=NULL WHERE id=?",
                                 [lab_backup.get(c) for c in cols] + [lab_id])
                else:
                    conn.execute("UPDATE lab SET deleted_at=NULL WHERE id=?", (lab_id,))
                conn.commit()
                try:
                    api("/api/experiment/lab2/content/report", "DELETE")
                    api("/api/experiment/lab2/content/summary", "DELETE")
                except Exception:
                    pass
            conn.close()
            for d in made_dirs:
                if not (d and os.path.isdir(d)):
                    continue
                shutil.rmtree(d, ignore_errors=True)
            sample = os.path.join(ROOT, ".scratch", "方案自检.md")
            if os.path.isfile(sample):
                os.remove(sample)
            say("[清理] 自检造的目录与记录已删，标定段与照片分组已还原，实验已恢复在册")
        except Exception as e:  # 清理失败要说出来，不能假装干净
            say("[警告] 清理没做完：%s" % e)
        if browser is not None:
            browser.terminate()
        if server is not None:
            server.terminate()


if __name__ == "__main__":
    sys.exit(main())
