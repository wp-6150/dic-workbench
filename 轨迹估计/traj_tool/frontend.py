"""轨迹估计台 —— traj_estimate 的本地前端（只用标准库，不引前端框架、不联网）。

设计取向与采集台一致：
  - 单文件页面，内联 CSS/JS，零外部资源，断网可用；
  - 只监听 127.0.0.1（可用 --host 显式放开）；
  - 标定是入口不是附件：选标定即做自检，缺标定就直接告诉你「跑不了」以及为什么。

启动：
    py -3.11 frontend.py            # 默认 http://127.0.0.1:8788
    py -3.11 frontend.py --port 9000 --no-open
"""

import argparse
import csv
import html
import json
import re
import socket
import sys
import threading
import time
import traceback
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from trajlib import __version__                     # noqa: E402
from trajlib import pipeline                        # noqa: E402
from trajlib.calib import load_calib                # noqa: E402
from trajlib.config import load_config              # noqa: E402
from trajlib.errors import TrajError                # noqa: E402

CALIB_DIR = ROOT / "calib"
OUT_ROOT = ROOT.parent / "traj"
RUN_ROOTS = [ROOT.parent / "data" / "runs", ROOT.parent.parent / "data" / "runs"]
CALIB_EXT = {".yml", ".yaml", ".xml", ".npz"}
MAX_ROWS = 400


# ---------------------------------------------------------------- 小工具

def _iso(ts):
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def _human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} GB"


def scan_runs(roots=None):
    out = []
    for root in (roots or RUN_ROOTS):
        if not root.is_dir():
            continue
        for d in sorted(root.iterdir()):
            mf = d / "manifest.jsonl"
            if not (d.is_dir() and mf.is_file()):
                continue
            item = {"path": str(d), "name": d.name, "root": root.name,
                    "pairs": 0, "span_s": 0.0, "size": 0, "ok": True, "why": ""}
            try:
                seqs, ts, size = set(), [], 0
                with open(mf, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        rec = json.loads(line)
                        seqs.add(int(rec.get("pair_seq") or 0))
                        t = rec.get("t_trigger_mono_ns")
                        if t:
                            ts.append(int(t))
                raw = d / "raw"
                if raw.is_dir():
                    for sub in raw.iterdir():
                        if sub.is_dir():
                            for p in sub.iterdir():
                                if p.is_file():
                                    size += p.stat().st_size
                item["pairs"] = len(seqs)
                item["span_s"] = (max(ts) - min(ts)) / 1e9 if len(ts) >= 2 else 0.0
                item["size"] = size
            except Exception as exc:  # noqa: BLE001
                item["ok"] = False
                item["why"] = f"manifest 解析失败：{exc}"
            out.append(item)
    return out


def scan_calibs():
    out = []
    if not CALIB_DIR.is_dir():
        return out
    for p in sorted(CALIB_DIR.iterdir()):
        if p.is_file() and p.suffix.lower() in CALIB_EXT:
            st = p.stat()
            out.append({"path": str(p), "name": p.name, "size": st.st_size,
                        "mtime": _iso(st.st_mtime)})
    return out


def _run_size(path):
    mf = Path(path) / "manifest.jsonl"
    if not mf.is_file():
        return None
    w = h = None
    try:
        with open(mf, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rec = json.loads(line)
                    w, h = rec.get("width"), rec.get("height")
                    if w and h:
                        break
    except Exception:  # noqa: BLE001
        pass
    return (int(w), int(h)) if w and h else None


def check_calib(calib_path, run_path=None):
    p = Path(str(calib_path)).expanduser()
    info = {"ok": False, "path": str(p), "exists": p.is_file()}
    if not info["exists"]:
        info["error"] = "文件不存在"
        info["hint"] = "把标定文件放进 traj_tool/calib/ 目录，或填写绝对路径"
        return info
    size = _run_size(run_path) if run_path else None
    try:
        calib = load_calib(p, size[0] if size else None, size[1] if size else None,
                           allow_synthetic=True)
    except TrajError as exc:
        info["error"] = exc.message
        info["hint"] = exc.hint
        info["details"] = exc.details
        return info
    ud = calib.unit_decision
    info.update({
        "ok": True,
        "image_size": [calib.image_width, calib.image_height],
        "baseline_mm": calib.baseline_m * 1000.0,
        "unit": ud["decided_unit"],
        "scale": ud["scale_applied"],
        "raw_norm": ud["raw_norm"],
        "t_direction": calib.T_direction,
        "t_source": calib.T_direction_source,
        "kind": calib.kind,
        "synthetic": calib.kind == "synthetic",
        "rms": calib.rms,
        "date": calib.calib_date,
        "board": calib.board,
        "sha8": calib.sha256[:8],
        "fmt": calib.fmt,
        "warnings": calib.warnings,
        "resolution_match": (size is None) or (size == (calib.image_width, calib.image_height)),
        "run_size": list(size) if size else None,
    })
    return info


# ---------------------------------------------------------------- Markdown（够用就好）

def _inline(s):
    s = html.escape(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    return s


def md_to_html(text):
    lines = text.replace("\r\n", "\n").split("\n")
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            buf, i = [], i + 1
            while i < len(lines) and not lines[i].startswith("```"):
                buf.append(lines[i])
                i += 1
            out.append("<pre class='code'>" + html.escape("\n".join(buf)) + "</pre>")
            i += 1
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", line)
        if m:
            lvl = min(6, len(m.group(1)) + 1)
            out.append(f"<h{lvl}>{_inline(m.group(2))}</h{lvl}>")
            i += 1
            continue
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[i + 1]):
            head = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2
            body = []
            while i < len(lines) and lines[i].startswith("|"):
                body.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            out.append("<table class='md'><thead><tr>" +
                       "".join(f"<th>{_inline(c)}</th>" for c in head) + "</tr></thead><tbody>")
            for r in body:
                out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>")
            out.append("</tbody></table>")
            continue
        if line.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(lines[i][2:])
                i += 1
            out.append("<ul>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + "</ul>")
            continue
        if line.startswith(">"):
            out.append("<blockquote>" + _inline(line.lstrip("> ")) + "</blockquote>")
            i += 1
            continue
        if not line.strip():
            i += 1
            continue
        out.append("<p>" + _inline(line) + "</p>")
        i += 1
    return "\n".join(out)


# ---------------------------------------------------------------- 任务

class Job:
    _seq = 0
    _lock = threading.Lock()

    def __init__(self, req):
        with Job._lock:
            Job._seq += 1
            self.id = Job._seq
        self.req = req
        self.status = "running"
        self.stage = "准备"
        self.done = 0
        self.total = 0
        self.log = []
        self.result = None
        self.error = None
        self.t0 = time.time()
        self.t1 = None
        self.out_dir = None
        self.lock = threading.Lock()

    def add_log(self, msg):
        with self.lock:
            self.log.append(f"{time.strftime('%H:%M:%S')}  {msg}")
            if len(self.log) > 600:
                del self.log[:-600]

    def snapshot(self):
        with self.lock:
            return {
                "id": self.id, "status": self.status, "stage": self.stage,
                "done": self.done, "total": self.total,
                "log": list(self.log), "error": self.error,
                "result": self.result, "elapsed": round((self.t1 or time.time()) - self.t0, 2),
                "req": self.req,
            }


JOBS = {}
CUR = {"id": None}
JOBS_LOCK = threading.Lock()


def _unique_out(model_dir):
    p = Path(model_dir)
    if not p.exists():
        return p
    for k in range(2, 100):
        q = p.with_name(f"{p.name}-{k}")
        if not q.exists():
            return q
    return p.with_name(f"{p.name}-{int(time.time())}")


def _read_csv(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        rd = csv.DictReader(f)
        for i, r in enumerate(rd):
            if i >= MAX_ROWS:
                break
            rows.append(r)
    return rows


def _collect_result(out_dir):
    out_dir = Path(out_dir)
    summ = {}
    sp = out_dir / "summary.json"
    if sp.is_file():
        summ = json.loads(sp.read_text(encoding="utf-8"))
    rows = _read_csv(out_dir / "trajectory.csv") if (out_dir / "trajectory.csv").is_file() else []
    res = summ.get("result", {})
    imgs = [f"quality/{n}" for n in ("traj_views.png", "time_series.png", "quality.png")
            if (out_dir / "quality" / n).is_file()]
    files = sorted(p.name for p in out_dir.iterdir() if p.is_file())
    return {
        "out_dir": str(out_dir),
        "verdict": summ.get("verdict", {}),
        "kpis": {
            "frames": res.get("frames"),
            "valid": res.get("valid_frames"),
            "span_s": (summ.get("input") or {}).get("time_span_s"),
            "segments": res.get("segment_count"),
            "x": res.get("x_range_m"),
            "y": res.get("y_range_m"),
            "z": res.get("z_range_m"),
            "jitter": res.get("jitter"),
            "epi": res.get("epi_err_px"),
            "reproj_L": res.get("reproj_L_px"),
            "disp": res.get("disp_px"),
            "status": res.get("status_counts"),
        },
        "images": imgs,
        "rows": rows,
        "files": files,
        "calib": summ.get("calibration", {}),
        "input": summ.get("input", {}),
    }


def _run_job(job, cfg):
    req = job.req
    try:
        job.stage = "读入"
        run_dir = Path(req["run"])
        out_dir = _unique_out(OUT_ROOT / run_dir.name)
        job.out_dir = out_dir
        job.add_log(f"run  = {run_dir}")
        job.add_log(f"calib= {req['calib']}")
        job.add_log(f"out  = {out_dir}" + ("（已存在同名目录，自动加后缀，不覆盖）" if out_dir != OUT_ROOT / run_dir.name else ""))

        def on_progress(stage, done, total, rec=None):
            names = {"input": "装配输入", "calib": "加载标定", "frame": "逐帧处理",
                     "output": "写输出", "done": "完成"}
            with job.lock:
                job.stage = names.get(stage, stage)
                job.done, job.total = done, total
            if stage == "frame" and rec is not None:
                job.add_log(f"帧 {rec.pair_seq:04d}  {rec.status_str}"
                            + (f"  Z={rec.Z_m:.4f} m" if rec.Z_m is not None else ""))

        outputs = pipeline.run(
            run_dir, req["calib"], out_dir, cfg,
            pair_order=req.get("pair_order", "LR"),
            t_direction=req.get("t_direction") or None,
            allow_synthetic=bool(req.get("allow_synthetic")),
            write_overlay=bool(req.get("overlay")),
            log=job.add_log,
            progress=on_progress,
        )
        job.out_dir = Path(outputs["out_dir"])
        job.result = _collect_result(outputs["out_dir"])
        with job.lock:
            job.status = "done"
            job.stage = "完成"
        job.add_log("完成，输出已写入 " + str(outputs["out_dir"]))
    except TrajError as exc:
        with job.lock:
            job.status = "error"
            job.error = {"message": exc.message, "hint": exc.hint,
                         "details": exc.details, "code": exc.code}
        job.add_log("失败：" + exc.message)
    except Exception as exc:  # noqa: BLE001
        tb = traceback.format_exc()
        with job.lock:
            job.status = "error"
            job.error = {"message": f"{type(exc).__name__}: {exc}",
                         "hint": "这是未预期的异常，请把这段堆栈发给维护者",
                         "details": tb.strip().splitlines()[-6:], "code": 1}
        job.add_log("异常：" + str(exc))
    finally:
        job.t1 = time.time()


# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    server_version = "traj-ui/" + __version__
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # 静音：控制台只留自己的输出
        return

    # ---- 响应助手
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        data = body if isinstance(body, bytes) else str(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    # ---- GET
    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif u.path == "/api/state":
                self._json({
                    "version": __version__,
                    "runs": scan_runs(),
                    "calibs": scan_calibs(),
                    "calib_dir": str(CALIB_DIR),
                    "out_root": str(OUT_ROOT),
                    "current": CUR["id"],
                })
            elif u.path == "/api/calib":
                self._json(check_calib(q.get("path", [""])[0], q.get("run", [None])[0]))
            elif u.path == "/api/job":
                jid = int(q.get("id", [CUR["id"] or 0])[0] or 0)
                job = JOBS.get(jid)
                if job is None:
                    self._json({"status": "idle", "log": [], "result": None})
                else:
                    self._json(job.snapshot())
            elif u.path == "/api/report":
                jid = int(q.get("id", [CUR["id"] or 0])[0] or 0)
                job = JOBS.get(jid)
                if job is None or not job.out_dir:
                    self._send(404, "no such job", "text/plain; charset=utf-8")
                else:
                    rp = Path(job.out_dir) / "report.md"
                    if not rp.is_file():
                        self._send(404, "report.md 尚未生成", "text/plain; charset=utf-8")
                    else:
                        self._send(200, md_to_html(rp.read_text(encoding="utf-8")),
                                   "text/html; charset=utf-8")
            elif u.path == "/file":
                self._serve_file(q)
            else:
                self._send(404, "not found", "text/plain; charset=utf-8")
        except BrokenPipeError:
            pass
        except Exception as exc:  # noqa: BLE001
            self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def _serve_file(self, q):
        jid = int(q.get("id", [CUR["id"] or 0])[0] or 0)
        rel = q.get("path", [""])[0]
        job = JOBS.get(jid)
        if job is None or not job.out_dir:
            self._send(404, "no such job", "text/plain; charset=utf-8")
            return
        base = Path(job.out_dir).resolve()
        target = (base / rel).resolve()
        if not str(target).startswith(str(base)) or not target.is_file():
            self._send(404, "forbidden or missing", "text/plain; charset=utf-8")
            return
        ctype = {".png": "image/png", ".csv": "text/csv; charset=utf-8",
                 ".md": "text/markdown; charset=utf-8",
                 ".json": "application/json; charset=utf-8"}.get(target.suffix.lower(),
                                                                 "application/octet-stream")
        self._send(200, target.read_bytes(), ctype)

    # ---- POST
    def do_POST(self):
        u = urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        except Exception:  # noqa: BLE001
            self._json({"error": "请求体不是合法 JSON"}, 400)
            return

        if u.path != "/api/run":
            self._json({"error": "not found"}, 404)
            return

        run = str(body.get("run") or "")
        calib = str(body.get("calib") or "")
        if not run or not calib:
            self._json({"error": "必须同时选择 run 与标定文件"}, 400)
            return
        if not Path(calib).is_file():
            self._json({"error": "标定文件不存在：" + calib,
                        "hint": "本程序不做标定，缺了就停，不会用标称参数顶替"}, 400)
            return
        with JOBS_LOCK:
            busy = [j for j in JOBS.values() if j.status == "running"]
            if busy:
                self._json({"error": "已有任务在跑，等它结束"}, 409)
                return
            job = Job({"run": run, "calib": calib,
                       "pair_order": body.get("pair_order", "LR"),
                       "t_direction": body.get("t_direction", ""),
                       "allow_synthetic": bool(body.get("allow_synthetic")),
                       "overlay": bool(body.get("overlay"))})
            JOBS[job.id] = job
            CUR["id"] = job.id
        cfg = load_config(body.get("config") or None)
        threading.Thread(target=_run_job, args=(job, cfg), daemon=True).start()
        self._json({"job": job.id})


PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>轨迹估计台</title>
<style>
:root{--bg:#f5f6f8;--card:#fff;--line:#e2e5ea;--ink:#1c2028;--dim:#6b7280;--accent:#2f6feb;
      --warn:#b45309;--bad:#b42318;--ok:#067647;}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
     font-family:-apple-system,"Segoe UI","Microsoft YaHei",system-ui,sans-serif;font-size:14px;}
header{background:var(--card);border-bottom:1px solid var(--line);padding:12px 20px;
       display:flex;align-items:center;gap:14px;position:sticky;top:0;z-index:9;}
h1{font-size:16px;margin:0;font-weight:600;letter-spacing:.02em}
.tag{font-size:12px;color:var(--dim);border:1px solid var(--line);border-radius:999px;padding:2px 10px}
.dot{width:8px;height:8px;border-radius:50%;background:#c9ced6;display:inline-block;margin-right:6px}
.dot.run{background:#d92d20;animation:pulse 1.2s infinite}
.dot.done{background:#12a150}
.dot.err{background:#d92d20}
@keyframes pulse{50%{opacity:.35}}
main{padding:16px 20px 40px;max-width:1440px;margin:0 auto}
.grid{display:grid;grid-template-columns:minmax(300px,370px) minmax(0,1fr);gap:14px;align-items:start}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;
      box-shadow:0 1px 2px rgba(16,24,40,.04);padding:14px 16px;margin-bottom:14px}
.card h2{font-size:13px;color:var(--dim);font-weight:500;margin:0 0 10px;letter-spacing:.02em}
label.f{display:block;font-size:12px;color:var(--dim);margin:10px 0 4px}
select,input[type=text]{width:100%;font:inherit;padding:7px 10px;border:1px solid var(--line);
      border-radius:8px;background:#fff;color:var(--ink)}
select:focus,input:focus{outline:2px solid #dbe6ff;border-color:var(--accent)}
button{font:inherit;border:1px solid var(--line);background:#fff;color:var(--ink);
       border-radius:8px;padding:8px 16px;cursor:pointer;transition:.15s}
button:hover{border-color:#c3c9d2;background:#fbfcfe}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
button.primary:hover{background:#2a61d0}
button:disabled{opacity:.45;cursor:not-allowed}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.mono{font-family:ui-monospace,Consolas,monospace;font-size:12px}
.meta{font-size:12px;color:var(--dim);line-height:1.7;margin-top:8px}
.banner{display:none;margin-bottom:14px;padding:12px 16px;border-radius:10px;
        background:#fffbeb;border:1px solid #fde68a;color:#92400e;font-size:13px;line-height:1.7}
.banner.show{display:block}
.banner b{font-weight:600}
.kv{width:100%;border-collapse:collapse;font-size:13px;margin-top:6px}
.kv td{padding:5px 0;border-bottom:1px dashed #eef0f3;vertical-align:top}
.kv td:first-child{color:var(--dim);width:96px;white-space:nowrap}
.kv td:last-child{font-variant-numeric:tabular-nums}
.badge{display:inline-block;font-size:12px;padding:3px 10px;border-radius:999px;border:1px solid}
.badge.yes{color:var(--ok);border-color:#abefc6;background:#ecfdf3}
.badge.cond{color:var(--warn);border-color:#fde68a;background:#fffbeb}
.badge.no{color:var(--bad);border-color:#fecdca;background:#fef3f2}
.badge.idle{color:var(--dim);border-color:var(--line);background:#fafbfc}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin-top:4px}
.kpi{border:1px solid var(--line);border-radius:9px;padding:10px 12px;background:#fcfcfd;min-width:0}
.kpi .k{font-size:11px;color:var(--dim)}
.kpi .v{font-size:17px;font-weight:600;margin-top:3px;font-variant-numeric:tabular-nums;
        overflow-wrap:anywhere}
.kpi .v small{font-size:11px;font-weight:400;color:var(--dim);margin-left:2px}
.kpi .v.small{font-size:12px;font-weight:500;line-height:1.6;white-space:normal;word-break:break-word}
pre.log{margin:0;height:190px;overflow:auto;background:#0f1216;color:#d6dee8;border-radius:8px;
        padding:10px 12px;font-family:ui-monospace,Consolas,monospace;font-size:12px;line-height:1.65;
        white-space:pre-wrap;word-break:break-all}
.thumbs{display:flex;flex-direction:column;gap:10px;margin-top:4px;align-items:center}
.thumbs figure{margin:0;border:1px solid var(--line);border-radius:8px;overflow:hidden;
       background:#fff;max-width:100%}
.thumbs img{display:block;max-width:100%;max-height:520px;width:auto;height:auto;
       cursor:zoom-in;background:#fbfcfd}
.thumbs figcaption{font-size:12px;color:var(--dim);padding:6px 10px;border-top:1px solid var(--line)}
table.data{width:100%;border-collapse:collapse;font-size:12px}
table.data th,table.data td{padding:6px 8px;border-bottom:1px solid var(--line);white-space:nowrap;
       font-variant-numeric:tabular-nums}
table.data th{color:var(--dim);font-weight:500;background:#fafbfc;position:sticky;top:0}
.scroll{max-height:340px;overflow:auto;border:1px solid var(--line);border-radius:8px}
.rep{max-height:520px;overflow:auto;border:1px solid var(--line);border-radius:8px;padding:4px 16px}
.rep h2{font-size:15px;color:var(--ink);margin:16px 0 6px;font-weight:600}
.rep h3{font-size:14px;margin:14px 0 6px}
.rep p,.rep li{line-height:1.75;font-size:13px}
.rep table.md{width:100%;border-collapse:collapse;font-size:12px;margin:8px 0}
.rep table.md th,.rep table.md td{border:1px solid var(--line);padding:5px 8px;text-align:left}
.rep code{background:#f3f4f6;padding:1px 5px;border-radius:4px;font-size:12px}
.rep pre.code{background:#f8f9fb;border:1px solid var(--line);border-radius:8px;padding:10px;
       overflow:auto;font-size:12px}
.rep blockquote{margin:8px 0;padding:6px 12px;border-left:3px solid #dbe6ff;color:var(--dim);font-size:13px}
.empty{color:var(--dim);font-size:13px;padding:14px 0;line-height:1.8}
.errbox{border:1px solid #fecdca;background:#fef3f2;border-radius:9px;padding:12px 14px;font-size:13px;
        color:#912018;line-height:1.7;display:none}
.errbox.show{display:block}
.errbox .hint{color:#b42318;margin-top:6px}
.errbox ul{margin:6px 0 0;padding-left:18px;font-family:ui-monospace,Consolas,monospace;font-size:12px}
@media(max-width:980px){.grid{grid-template-columns:1fr}.kpis{grid-template-columns:repeat(2,1fr)}}
</style>
</head>
<body>
<header>
  <h1>轨迹估计台</h1>
  <span class="tag"><span class="dot" id="dot"></span><span id="stat">就绪</span></span>
  <span class="tag mono" id="ver">v—</span>
  <span style="flex:1"></span>
  <span class="tag mono" id="outtag">输出：交付/traj/&lt;run&gt;</span>
</header>

<main>
  <div class="banner" id="banner"></div>

  <div class="grid">
    <!-- 左列：配置 -->
    <section>
      <div class="card">
        <h2>1 数据（run）</h2>
        <label class="f">选择 run 目录</label>
        <select id="run"></select>
        <div class="meta" id="runmeta">—</div>
        <div class="row" style="margin-top:10px">
          <button id="refresh">刷新列表</button>
        </div>
      </div>

      <div class="card">
        <h2>2 标定（外部输入，程序不自标定）</h2>
        <label class="f">标定文件</label>
        <select id="calib"></select>
        <label class="f">或填路径</label>
        <input type="text" id="calibpath" placeholder="D:\...\stereo.yml">
        <div class="row" style="margin-top:10px">
          <button id="check">检查标定</button>
          <span class="meta" id="calibdir" style="margin:0"></span>
        </div>
        <div id="calibinfo" class="meta">—</div>
      </div>

      <div class="card">
        <h2>3 参数与运行</h2>
        <label class="f">左右与相机的对应</label>
        <select id="order">
          <option value="LR">LR —— raw/left 是相机1（默认）</option>
          <option value="RL">RL —— raw/left 是相机2（预检报负视差时改这个）</option>
        </select>
        <label class="f">T 的方向（标定文件未声明时才用）</label>
        <select id="tdir">
          <option value="">按标定文件（缺省 cam1_to_cam2）</option>
          <option value="cam1_to_cam2">cam1_to_cam2</option>
          <option value="cam2_to_cam1">cam2_to_cam1</option>
        </select>
        <div class="row" style="margin-top:12px">
          <label class="row" style="gap:6px;font-size:13px;color:var(--ink)">
            <input type="checkbox" id="overlay"> 输出逐帧标注图
          </label>
          <label class="row" style="gap:6px;font-size:13px;color:var(--ink)">
            <input type="checkbox" id="synthetic"> 允许合成标定（隔离）
          </label>
        </div>
        <div class="row" style="margin-top:14px">
          <button class="primary" id="runbtn">开始估计</button>
          <span class="meta" id="runhint" style="margin:0"></span>
        </div>
      </div>
    </section>

    <!-- 右列：结果 -->
    <section>
      <div class="card">
        <h2>判读结论</h2>
        <div class="row"><span class="badge idle" id="verdict">未运行</span>
          <span id="verdicttext" class="meta" style="margin:0">选好 run 与标定后点「开始估计」。</span></div>
        <div id="reasons" class="meta"></div>
        <div class="kpis" id="kpis" style="margin-top:12px"></div>
      </div>

      <div class="card">
        <h2>运行日志</h2>
        <pre class="log" id="log">（尚未开始）</pre>
        <div class="errbox" id="errbox"></div>
      </div>

      <div class="card" id="imgcard" style="display:none">
        <h2>质量图（点击看原图）</h2>
        <div class="thumbs" id="thumbs"></div>
      </div>

      <div class="card" id="tablecard" style="display:none">
        <h2>轨迹表（trajectory.csv）</h2>
        <div class="scroll"><table class="data" id="tbl"></table></div>
        <div class="meta" id="tblmeta"></div>
      </div>

      <div class="card" id="repcard" style="display:none">
        <h2>报告（report.md）</h2>
        <div class="rep" id="rep"></div>
      </div>

      <div class="card" id="filecard" style="display:none">
        <h2>输出文件</h2>
        <div class="meta" id="files"></div>
      </div>
    </section>
  </div>
</main>

<script>
const $ = s => document.querySelector(s);
let STATE = {runs: [], calibs: []};
let JOB = null, TIMER = null;

function el(tag, cls, txt){ const e=document.createElement(tag); if(cls) e.className=cls;
  if(txt!==undefined) e.textContent=txt; return e; }

function fmt(v, nd){
  if(v===null||v===undefined||v==="") return "—";
  const x = Number(v);
  if(!isFinite(x)) return "—";
  return x.toFixed(nd===undefined?3:nd);
}
function setStat(text, cls){
  $("#stat").textContent = text;
  $("#dot").className = "dot" + (cls?(" "+cls):"");
}

async function loadState(){
  const r = await fetch("/api/state"); STATE = await r.json();
  $("#ver").textContent = "v" + STATE.version;
  $("#calibdir").textContent = "标定目录：" + STATE.calib_dir;

  const rs = $("#run"); rs.innerHTML = "";
  if(!STATE.runs.length){ rs.appendChild(el("option", "", "（没找到 run 目录）")); }
  STATE.runs.forEach((x,i)=>{
    const o = el("option", "", `${x.name}   ${x.pairs} 对 / ${fmt(x.span_s,1)} s / ${(x.size/1048576).toFixed(0)} MB`);
    o.value = x.path; rs.appendChild(o);
  });

  const cs = $("#calib"); cs.innerHTML = "";
  if(!STATE.calibs.length){ cs.appendChild(el("option", "", "（calib 目录里没有标定文件）")); }
  STATE.calibs.forEach(c=>{ const o=el("option","",c.name); o.value=c.path; cs.appendChild(o); });

  $("#banner").className = "banner" + (STATE.calibs.length? "" : " show");
  if(!STATE.calibs.length){
    $("#banner").innerHTML = "<b>还没有标定文件。</b>轨迹估计不自己做标定——缺标定会直接退出，"
      + "不会用镜头标称焦距或估算基线顶替。把 MATLAB / cv2 产出的 stereo.yml 放进 "
      + "<span class='mono'>traj_tool\\calib\\</span>，再点「刷新列表」。"
      + "<br>格式与示例见 <span class='mono'>calib\\README.md</span>。";
  }
  showRunMeta();
  if(STATE.current){ JOB = {id: STATE.current}; poll(); }
}

function showRunMeta(){
  const p = $("#run").value;
  const x = STATE.runs.find(r=>r.path===p);
  $("#runmeta").innerHTML = x
    ? `期望对数 ${x.pairs}　时间跨度 ${fmt(x.span_s,3)} s　体积 ${(x.size/1048576).toFixed(1)} MB`
    : "—";
}

async function checkCalib(){
  const path = $("#calibpath").value.trim() || $("#calib").value;
  if(!path){ $("#calibinfo").textContent = "先选一个标定文件"; return; }
  $("#calibinfo").textContent = "检查中…";
  const r = await fetch(`/api/calib?path=${encodeURIComponent(path)}&run=${encodeURIComponent($("#run").value||"")}`);
  const c = await r.json();
  if(!c.ok){
    $("#calibinfo").innerHTML = `<span style="color:var(--bad)">✕ ${c.error||"无法解析"}</span>`
      + (c.hint? `<br><span style="color:var(--bad)">${c.hint}</span>`:"");
    return;
  }
  const warn = (c.warnings||[]).map(w=>`<div style="color:var(--warn)">⚠ ${w}</div>`).join("");
  const res = c.resolution_match ? "与图像一致" :
      `<span style="color:var(--bad)">与 run 图像不符（run=${c.run_size.join("×")}，标定=${c.image_size.join("×")}）</span>`;
  $("#calibinfo").innerHTML = `
    <table class="kv">
      <tr><td>分辨率</td><td>${c.image_size[0]}×${c.image_size[1]}　${res}</td></tr>
      <tr><td>基线</td><td>${fmt(c.baseline_mm,3)} mm（|T|=${fmt(c.raw_norm,6)} → 判为 ${c.unit}，×${c.scale}）</td></tr>
      <tr><td>T 方向</td><td>${c.t_direction}　<span style="color:var(--dim)">${c.t_source}</span></td></tr>
      <tr><td>标定 RMS</td><td>${c.rms===null?"未提供":fmt(c.rms,4)+" px"}</td></tr>
      <tr><td>类型</td><td>${c.synthetic? "<span style='color:var(--bad)'>synthetic（仅链路自测）</span>" : c.kind}</td></tr>
      <tr><td>sha256</td><td class="mono">${c.sha8}…</td></tr>
    </table>${warn}`;
}

function renderResult(res){
  const v = res.verdict || {};
  const map = {yes:["yes","可用"], conditional:["cond","有条件可用"], no:["no","不可用"]};
  const b = map[v.usable] || ["idle","未判定"];
  const badge = $("#verdict"); badge.className = "badge " + b[0]; badge.textContent = b[1];
  $("#verdicttext").textContent = v.sentence || "";
  $("#reasons").innerHTML = (v.reasons||[]).length ? "原因码：" + v.reasons.map(x=>`<span class="mono">${x}</span>`).join("、") : "";

  const k = res.kpis || {};
  const j = k.jitter || {};
  const cells = [
    ["有效帧 / 总帧", `${k.valid ?? "—"} / ${k.frames ?? "—"}`],
    ["时间跨度", `${fmt(k.span_s,3)}<small>s</small>`],
    ["分段数", `${k.segments ?? "—"}`],
    ["视差中位", `${fmt(k.disp && k.disp.median,2)}<small>px</small>`],
    ["X 量程", `${fmt(k.x&&k.x[0],4)} … ${fmt(k.x&&k.x[1],4)}<small>m</small>`],
    ["Y 量程", `${fmt(k.y&&k.y[0],4)} … ${fmt(k.y&&k.y[1],4)}<small>m</small>`],
    ["Z 量程", `${fmt(k.z&&k.z[0],4)} … ${fmt(k.z&&k.z[1],4)}<small>m</small>`],
    ["抖动 X/Y/Z", `${fmt(j.X_m&&j.X_m.rms_jitter!==undefined&&j.X_m.rms_jitter*1000,2)} / ${fmt(j.Y_m&&j.Y_m.rms_jitter!==undefined&&j.Y_m.rms_jitter*1000,2)} / ${fmt(j.Z_m&&j.Z_m.rms_jitter!==undefined&&j.Z_m.rms_jitter*1000,2)}<small>mm</small>`],
    ["极线残差 中位", `${fmt(k.epi&&k.epi.median,3)}<small>px</small>`],
    ["重投影 中位", `${fmt(k.reproj_L&&k.reproj_L.median,3)}<small>px</small>`],
    ["异常帧", (()=>{const n=(k.status&&k.status.OK)||0; return `${(k.frames||0)-n} / ${k.frames||0}`;})(), "small"],
    ["输出目录", `<span class="mono" style="font-size:11px">${res.out_dir.split("\\").pop()}</span>`],
  ];
  const box = $("#kpis"); box.innerHTML = "";
  cells.forEach(([a,b,cls])=>{ const d=el("div","kpi"); d.appendChild(el("div","k",a));
    const vv=el("div","v"+(cls?" "+cls:"")); vv.innerHTML=b; d.appendChild(vv); box.appendChild(d); });

  $("#outtag").textContent = "输出：" + res.out_dir.split("\\").slice(-2).join("\\");
  const th = $("#thumbs"); th.innerHTML = "";
  (res.images||[]).forEach(p=>{
    const f = document.createElement("figure");
    const a = document.createElement("a");
    a.href = `/file?id=${JOB.id}&path=${encodeURIComponent(p)}`; a.target = "_blank";
    const img = document.createElement("img");
    img.src = a.href + "&t=" + Date.now(); img.loading = "lazy";
    a.appendChild(img); f.appendChild(a);
    f.appendChild(el("figcaption","",p));
    th.appendChild(f);
  });
  $("#imgcard").style.display = (res.images||[]).length? "block":"none";

  const cols = ["pair_seq","status","segment_id","t_rel_s","u_L","v_L","u_R","v_R",
                "disp_px","X_m","Y_m","Z_m","epi_err_px"];
  const t = $("#tbl"); t.innerHTML = "";
  const thead = document.createElement("thead"), tr = document.createElement("tr");
  cols.forEach(c=>tr.appendChild(el("th","",c))); thead.appendChild(tr); t.appendChild(thead);
  const tb = document.createElement("tbody");
  (res.rows||[]).forEach(r=>{
    const row = document.createElement("tr");
    cols.forEach(c=>{ const td=el("td","",r[c]===undefined?"":r[c]);
      if(c==="status" && r[c]!=="OK") td.style.color = "var(--warn)";
      row.appendChild(td); });
    tb.appendChild(row);
  });
  t.appendChild(tb);
  $("#tblmeta").textContent = `共 ${(res.rows||[]).length} 行（最多显示 400 行）`;
  $("#tablecard").style.display = (res.rows||[]).length? "block":"none";

  $("#files").innerHTML = (res.files||[]).map(f=>`<div>· <span class="mono">${f}</span></div>`).join("")
    + `<div style="margin-top:6px">· 路径：<span class="mono">${res.out_dir}</span></div>`;
  $("#filecard").style.display = "block";

  fetch(`/api/report?id=${JOB.id}`).then(r=> r.ok ? r.text() : "").then(h=>{
    if(h){ $("#rep").innerHTML = h; $("#repcard").style.display = "block"; }
  });
}

async function poll(){
  if(!JOB) return;
  const r = await fetch(`/api/job?id=${JOB.id}`); JOB = await r.json();
  $("#log").textContent = (JOB.log||[]).join("\n") || "（等待输出…）";
  $("#log").scrollTop = $("#log").scrollHeight;

  if(JOB.status === "running"){
    setStat(`运行中 · ${JOB.stage} ${JOB.done}/${JOB.total}`, "run");
    $("#runbtn").disabled = true;
  } else {
    clearInterval(TIMER); TIMER = null;
    $("#runbtn").disabled = false;
    if(JOB.status === "done"){
      setStat("完成", "done");
      renderResult(JOB.result);
    } else if(JOB.status === "error"){
      setStat("失败", "err");
      $("#verdict").className = "badge no"; $("#verdict").textContent = "失败";
      $("#verdicttext").textContent = "这次没有产出结果，原因见下方红框；改完参数可以直接重跑。";
      const e = JOB.error || {};
      const box = $("#errbox"); box.className = "errbox show";
      box.innerHTML = `<b>${e.message||"未知错误"}</b>`
        + (e.hint? `<div class="hint">处置：${e.hint}<br>
            界面上可直接改左侧「左右与相机的对应」或「T 的方向」后重跑。</div>`:"")
        + ((e.details||[]).length? `<ul>${e.details.map(d=>`<li>${d}</li>`).join("")}</ul>`:"");
    }
  }
}

$("#runbtn").onclick = async ()=>{
  const calib = $("#calibpath").value.trim() || $("#calib").value;
  if(!calib){ alert("先选择或填写标定文件"); return; }
  const body = {run: $("#run").value, calib,
    pair_order: $("#order").value, t_direction: $("#tdir").value || "",
    overlay: $("#overlay").checked, allow_synthetic: $("#synthetic").checked};
  $("#errbox").className = "errbox"; $("#errbox").innerHTML = "";
  $("#verdict").className = "badge idle"; $("#verdict").textContent = "运行中";
  $("#verdicttext").textContent = "正在处理，明细见下方日志。";
  ["#imgcard","#tablecard","#repcard","#filecard"].forEach(s=>$(s).style.display="none");
  $("#kpis").innerHTML = "";
  setStat("启动中…", "run");
  $("#outtag").textContent = "输出：交付/traj/" + ($("#run").value.split("\\").pop() || "");
  const r = await fetch("/api/run", {method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify(body)});
  const j = await r.json();
  if(j.error){ setStat("未启动", "err"); $("#errbox").className="errbox show";
    $("#errbox").innerHTML = `<b>${j.error}</b>` + (j.hint?`<div class="hint">${j.hint}</div>`:"");
    return; }
  JOB = {id:j.job};
  TIMER = setInterval(poll, 700);
  poll();
};
$("#check").onclick = checkCalib;
$("#refresh").onclick = ()=>loadState();
$("#run").onchange = ()=>{ showRunMeta(); checkCalib(); };
$("#calib").onchange = ()=>{ $("#calibpath").value = ""; checkCalib(); };
$("#calibpath").onchange = checkCalib;

loadState().then(checkCalib);
</script>
</body>
</html>
"""


def _free_port(host, base, tries=20):
    for k in range(tries):
        port = base + k
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    raise SystemExit(f"端口 {base}-{base + tries - 1} 都被占用，用 --port 另指定")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="frontend", description="轨迹估计台本地前端")
    ap.add_argument("--host", default="127.0.0.1", help="监听地址，默认只本机")
    ap.add_argument("--port", type=int, default=8788)
    ap.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    args = ap.parse_args(argv)

    port = _free_port(args.host, args.port)
    url = f"http://{args.host}:{port}/"
    srv = ThreadingHTTPServer((args.host, port), Handler)
    srv.daemon_threads = True

    print(f"轨迹估计台 v{__version__}")
    print(f"  地址   {url}")
    print(f"  run 根 {', '.join(str(r) for r in RUN_ROOTS)}")
    print(f"  标定   {CALIB_DIR}")
    print(f"  输出   {OUT_ROOT}")
    print("  Ctrl+C 结束")
    if not args.no_open:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
