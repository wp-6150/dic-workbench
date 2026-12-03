# -*- coding: utf-8 -*-
"""API · 交付包导出（/api/export/dossier：实验记录 + 上传台账 + 交付说明，一个 zip 交上去）。
"""
from __future__ import annotations

import json
import os

import db
import seed as _seed

from common import UPLOADS, _read_json, lab_row, now, upload_row

def api_export_dossier():
    """一键导出交付包（zip）：实验记录 JSON + 上传台账 CSV + 自动生成的交付说明。
    赶工场景：点一个按钮，拿到一个能直接交上去、也能给老师看的文件。"""
    import csv
    import io
    import zipfile
    from fastapi.responses import Response

    conn = db.connect()
    labs = [lab_row(r) for r in conn.execute(
        "SELECT * FROM lab ORDER BY seq, created_at")]
    uploads = [upload_row(r) for r in conn.execute(
        "SELECT * FROM upload_log ORDER BY id DESC")]
    course = _read_json("course.json", _seed.DEFAULT_COURSE)
    steps = [dict(r) for r in conn.execute("SELECT * FROM step_progress")]
    state_of = {s["step_id"]: s["status"] for s in steps}

    # ---- 00 交付说明（自动汇总，Markdown）----
    done = sum(1 for s in steps if s["status"] == "done")
    total_steps = sum(len(v) for v in _seed.DEFAULT_FLOWS.values())
    buf = io.StringIO()
    buf.write(f"# {course.get('title', 'DIC 课设')} · 交付摘要\n\n")
    buf.write(f"- 导出时间：{now()}\n")
    buf.write(f"- 流程完成度：{done}/{total_steps} 步\n\n")
    buf.write("## 各部分流程状态\n\n")
    for pid in ("A", "B", "C"):
        flow = _read_json(f"pipeline-{pid.lower()}.json",
                          {"part": pid, "steps": _seed.DEFAULT_FLOWS[pid]})
        buf.write(f"### {'ABC'[ord(pid)-ord('A')]}. "
                  f"{course.get('parts', [{}])[ord(pid)-ord('A')].get('name', pid) if course.get('parts') else pid}\n\n")
        for st in flow.get("steps", []):
            mark = {"done": "x", "doing": "~"}.get(state_of.get(st["id"], "todo"), " ")
            buf.write(f"- [{mark}] {st['id']} {st.get('name', '')}\n")
        buf.write("\n")
    buf.write("## 包内文件\n\n")
    buf.write("- `labs.json` —— 实验记录（流程 / 数据 / 结果，结构化）\n")
    buf.write("- `uploads.csv` —— 结果上传台账（谁、何时、哪个版本、什么指标）\n")
    buf.write("- `uploads/` —— 已通过工作台归档的成果文件（如有）\n")
    md = buf.getvalue()

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("00-交付说明.md", md)
        z.writestr("labs.json", json.dumps(labs, ensure_ascii=False, indent=2))
        csvbuf = io.StringIO()
        w = csv.writer(csvbuf)
        w.writerow(["date", "member", "lab_type", "version", "archive_path",
                    "metrics", "params_ref", "summary", "files"])
        for u in uploads:
            w.writerow([u.get("date"), u.get("member"), u.get("lab_type"),
                        u.get("version"), u.get("archive_path"),
                        u.get("metrics"), u.get("params_ref"),
                        u.get("summary"), ";".join(u.get("files") or [])])
        z.writestr("uploads.csv", "\ufeff" + csvbuf.getvalue())
        for u in uploads:
            for f in (u.get("files") or []):
                fp = f.get("path") if isinstance(f, dict) else f
                if not fp:
                    continue
                full = os.path.join(UPLOADS, fp)
                if os.path.isfile(full):
                    z.write(full, os.path.join("uploads", fp))
    fname = f"DIC交付包_{now()[:10]}.zip"
    return Response(
        content=out.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition":
                 f"attachment; filename=dic-dossier-{now()[:10]}.zip"})


def register(app) -> None:
    """把本模块的接口挂到 app 上 —— server.py 里只调用一次。"""
    app.get("/api/export/dossier")(api_export_dossier)
