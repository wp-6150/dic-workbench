# -*- coding: utf-8 -*-
"""轨迹追踪 · 千分表真值 ↔ 照片绑定（与实验五挠度对比、平板追踪 truth.json 分开）。

把《千分表测量数据_2026.12.24.xlsx》的每一列读数按行序钉到该会话现存照片对的先后顺序上：
  第 1~3 列 → 12*9 3mm 标定板（内角点 11×8=88 个，方格 3 mm）
  第 4~6 列 → 5*5 5mm 标定靶（内角点 4×4=16 个，方格 5 mm）
同时把这 6 个拍摄会话的双目标定来源也绑定进来：左目内参 20261216Tzuo、右目内参 20261216Tyou、
配对照片 20261224T171026_R0L2，以及用这三者合成的最新双目结果（产物/双目-*）。
写到 data/traj_gauge_binding.json。表头重复/写错时，按“时间顺序 + 照片对数”认到还没绑定的下一次会话，
并在 corrections 里记一笔（本表最后一列表头写成了 172349，实际是 172558）。

用法： .venv/Scripts/python.exe scripts/bind_traj_gauge_truth.py [--xlsx 路径] [--out 路径]
       [--calib-left 会话] [--calib-right 会话] [--calib-pair 会话]
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "采集台"))
import bridge_truth as bt   # noqa: E402  复用它的 .xlsx 只读解析（不引 openpyxl）
import traj_core as tc      # noqa: E402  复用采集台的左右照片配对

DEFAULT_XLSX = Path(r"C:\Users\admin\Desktop\千分表测量数据_2026.12.24.xlsx")
DEFAULT_OUT = ROOT / "data" / "traj_gauge_binding.json"
DEFAULT_LEFT = "20261216Tzuo"
DEFAULT_RIGHT = "20261216Tyou"
DEFAULT_PAIR = "20261224T171026_R0L2"
RUNS = ROOT / "数据" / "runs"
PRODUCTS = ROOT / "产物"
GROUPS = [
    {"key": "board_12x9_3mm", "label": "12*9 3mm 标定板", "squares": [12, 9], "cols": 11, "rows": 8, "square_mm": 3.0},
    {"key": "target_5x5_5mm", "label": "5*5 5mm 标定靶", "squares": [5, 5], "cols": 4, "rows": 4, "square_mm": 5.0},
]
_SID_RE = re.compile(r"^20\d{6}T\d{6}")


def _col_letter(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _parse_int(txt):
    try:
        return int(str(txt).strip())
    except (TypeError, ValueError):
        return None


def parse_gauge_xlsx(data: bytes):
    """读「Sheet: 千分表」版式：第 1 行标题，表头行有「序号」+ 会话名，下面每行一个序号和 6 列读数。"""
    try:
        z = zipfile.ZipFile(io.BytesIO(bytes(data)))
    except (zipfile.BadZipFile, OSError) as exc:
        raise ValueError("不是有效的 .xlsx 文件：%s" % exc)
    with z:
        shared = bt._load_shared(z)
        rows = bt._read_rows(z, bt._sheet_path(z), shared)
    header_row, seq_col = None, None
    for rn in sorted(rows):
        for ci, txt in rows[rn].items():
            if txt.strip() == "序号":
                header_row, seq_col = rn, ci
                break
        if header_row is not None:
            break
    if header_row is None:
        raise ValueError("表里找不到「序号」表头行，确认上传的是千分表读数表")
    cols = []
    for ci in sorted(rows[header_row]):
        txt = rows[header_row][ci].strip()
        if ci <= seq_col or not txt:
            continue
        if txt in ("序号", "类型"):
            continue
        cols.append({"col": ci, "col_letter": _col_letter(ci), "header": txt, "seq": [], "values": []})
    if not cols:
        raise ValueError("「序号」右边没有会话列（表头行里没有会话名）")
    for rn in sorted(rows):
        if rn <= header_row:
            continue
        cells = rows[rn]
        seq = _parse_int(cells.get(seq_col, ""))
        if seq is None:
            continue
        vals = []
        bad = None
        for c in cols:
            raw = cells.get(c["col"], "")
            try:
                v = float(raw)
            except (TypeError, ValueError):
                bad = (c["header"], raw)
                break
            vals.append(v)
        if bad is not None:
            raise ValueError("第 %d 行 %s 列的读数不是数字（%r）" % (rn, bad[0], bad[1]))
        for c, v in zip(cols, vals):
            c["seq"].append(seq)
            c["values"].append(v)
    for c in cols:
        if not c["values"]:
            raise ValueError("会话列 %s 下面没有读数" % c["header"])
    return cols


def _session_pairs():
    cli = tc._cli()
    out = {}
    if not RUNS.is_dir():
        return out
    for d in sorted(RUNS.iterdir(), key=lambda p: p.name):
        ld, rd = d / "raw" / "left", d / "raw" / "right"
        if not (ld.is_dir() and rd.is_dir()):
            continue
        try:
            pairs, _mode = cli.build_pairs(cli.list_images(str(ld)), cli.list_images(str(rd)), [])
        except Exception:
            pairs = []
        if pairs:
            out[d.name] = pairs
    return out


def find_calib_product(left, right, pair, products=PRODUCTS):
    """找「左目内参=left、右目内参=right、外参配对照片=pair」的最新合成双目结果（产物/双目-*）。"""
    best = None
    root = Path(products)
    if root.is_dir():
        for d in sorted(root.glob("双目-*")):
            cp = d / "calibration.json"
            if not cp.is_file():
                continue
            try:
                j = json.loads(cp.read_text(encoding="utf-8"))
            except Exception:
                continue
            q = j.get("quality") or {}
            intr = q.get("intrinsics_from") or {}
            src = j.get("source") or {}
            L = intr.get("L") or src.get("left_session")
            R = intr.get("R") or src.get("right_session")
            P = q.get("pairs_from") or Path(str(src.get("session") or "")).name
            if (L, R, P) != (left, right, pair):
                continue
            mt = cp.stat().st_mtime
            if best is None or mt > best[0]:
                st = j.get("stereo") or {}
                best = (mt, {"product": d.name, "product_id": "product:" + d.name,
                             "baseline_mm": st.get("baseline_mm"), "rms_px": st.get("rms_px"),
                             "created_at": j.get("created_at")})
    return best[1] if best else None


def build_binding(xlsx: Path, calib_left: str, calib_right: str, calib_pair: str, split: int = 3):
    if not xlsx.is_file():
        raise ValueError("千分表数据表找不到：%s" % xlsx)
    cols = parse_gauge_xlsx(xlsx.read_bytes())
    pairs_by = _session_pairs()
    sessions_all = sorted(pairs_by)
    used, last, sessions, corrections = set(), None, {}, []
    recipe = {"left_session": calib_left, "right_session": calib_right, "pair_session": calib_pair}
    prod = find_calib_product(calib_left, calib_right, calib_pair) or {}
    calib = dict(recipe)
    calib.update({"product": prod.get("product"), "product_id": prod.get("product_id"),
                  "baseline_mm": prod.get("baseline_mm"), "rms_px": prod.get("rms_px"),
                  "created_at": prod.get("created_at")})
    for i, c in enumerate(cols):
        header = c["header"]
        vals = c["values"]
        gi = 0 if i < split else 1
        g = GROUPS[gi]
        sid = header if header in sessions_all else None
        corrected = False
        if not sid or sid in used:
            day = header[:8] if _SID_RE.match(header) else ""
            cands = [s for s in sessions_all if s not in used and (last is None or s > last)
                     and len(pairs_by[s]) == len(vals)]
            pref = [s for s in cands if day and s.startswith(day)]
            pick = (pref or cands)
            if not pick:
                raise ValueError("第 %d 列表头 %s 找不到可绑定的会话（已有 %d 条读数，没有照片对数相同的未绑定会话）"
                                 % (i + 1, header, len(vals)))
            sid = pick[0]
            corrected = True
            corrections.append({"column": c["col_letter"], "excel_header": header, "bound_to": sid,
                                "reason": "表头 %s %s；按时间顺序与 %d 对照片对应到未绑定的下一次会话 %s"
                                          % (header, "与前面的列重复" if header in used else "不是现存会话", len(vals), sid)})
        used.add(sid)
        last = sid
        pairs = pairs_by[sid]
        n = min(len(pairs), len(vals))
        binds = []
        for k in range(n):
            key, lp, rp = pairs[k]
            binds.append({"no": k + 1, "pair": str(key),
                          "file": "raw/left/" + Path(lp).name, "file_r": "raw/right/" + Path(rp).name,
                          "dial": vals[k]})
        note = ""
        if corrected:
            note = ("Excel 表头 %s 重复，已按时间顺序 + 照片对数绑定到 %s（实际第 %d 列 %s）"
                    % (header, sid, i + 1, c["col_letter"]))
        sessions[sid] = {
            "session": sid, "group": gi, "label": g["label"], "squares": g["squares"],
            "cols": g["cols"], "rows": g["rows"], "square_mm": g["square_mm"],
            "source": xlsx.name, "column": c["col_letter"], "excel_header": header,
            "count_ok": len(pairs) == len(vals), "n_pairs": len(pairs), "n_values": len(vals),
            "values": vals, "bindings": binds, "note": note, "calib": dict(calib),
        }
    calib_bindings = {sid: dict(calib) for sid in sessions}
    if calib_pair:
        calib_bindings[calib_pair] = dict(calib)
    return {
        "schema": "dic-traj-gauge-truth/1", "ok": True, "source": xlsx.name,
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "calib_session": calib_left,
        "calib_recipe": recipe, "calib": calib, "calib_bindings": calib_bindings,
        "note": "轨迹追踪 · 千分表真值（与实验五挠度对比、平板追踪 truth.json 分开）：Excel 每一列读数按行序钉到该会话现存照片对的先后顺序；照片编号跳号不影响。标定来源绑定：左目内参 %s / 右目内参 %s / 配对照片 %s。" % (calib_left, calib_right, calib_pair),
        "groups": GROUPS, "sessions": sessions, "corrections": corrections,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", default=str(DEFAULT_XLSX))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--calib-left", default=DEFAULT_LEFT)
    ap.add_argument("--calib-right", default=DEFAULT_RIGHT)
    ap.add_argument("--calib-pair", default=DEFAULT_PAIR)
    ap.add_argument("--split", type=int, default=3, help="前几列是 12*9 3mm 板（默认 3）")
    a = ap.parse_args()
    b = build_binding(Path(a.xlsx), a.calib_left, a.calib_right, a.calib_pair, a.split)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")
    for sid, e in b["sessions"].items():
        print("%s | %s | 内角点 %d×%d 方格 %g mm | 照片 %d 对 / 读数 %d 条%s | 列 %s"
              % (sid, e["label"], e["cols"], e["rows"], e["square_mm"], e["n_pairs"], e["n_values"],
                 "" if e["count_ok"] else "（对不上！）", e["column"]))
        print("    " + " ".join("%s=%.3f" % (x["pair"], x["dial"]) for x in e["bindings"]))
    print("saved:", out)
    print("calib recipe:", b["calib_recipe"], "product:", b["calib"].get("product"))
    print("sessions=%d corrections=%s" % (len(b["sessions"]), b["corrections"]))


if __name__ == "__main__":
    main()