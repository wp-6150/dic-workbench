# -*- coding: utf-8 -*-
"""迭代34 验证：tablet.html 三块板改成整毫米（14/18/10 mm）后的真浏览器检查。"""
import json
import os
import pathlib
import sys
import time

ROOT = r"D:\daxue\毕设\DIC课设工作台"
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from _browser import Checks, ensure_browser, run_ops, ev  # noqa: E402

EV = os.path.join(ROOT, "out", "迭代34-平板整毫米棋盘格", "evidence")
PAGE = pathlib.Path(ROOT) / "标定" / "board" / "tablet.html"

def main():
    browser = ensure_browser()
    c = Checks()
    try:
        res = run_ops([
            {"op": "viewport", "width": 1280, "height": 900},
            {"op": "goto", "url": PAGE.as_uri(), "settle": 1500},
            {"op": "eval", "label": "s_calib", "js": "JSON.stringify(window.__tablet.snapshot())"},
            {"op": "eval", "label": "info_calib", "js": "document.getElementById('info').innerText"},
            {"op": "eval", "label": "btns", "js": "JSON.stringify([...document.querySelectorAll('#boardBtns button')].map(b=>b.textContent))"},
            {"op": "shot", "path": os.path.join(EV, "01-面板-标定板10mm.png")},
            {"op": "click", "sel": "#btnRun", "settle": 500},
            {"op": "eval", "label": "px_calib", "js": "(()=>{const c=document.getElementById('cv').getContext('2d');const p=(x,y)=>{const d=c.getImageData(x,y,1,1).data;return d[0]+','+d[1]+','+d[2]};return JSON.stringify({black:p(795,465),whiteR:p(930,465),whiteD:p(795,600),margin:p(10,10)})})()"},
            {"op": "eval", "label": "click_track", "js": "document.querySelectorAll('#boardBtns button')[1].click();'ok'"},
            {"op": "wait", "ms": 300},
            {"op": "eval", "label": "s_track", "js": "JSON.stringify(window.__tablet.snapshot())"},
            {"op": "eval", "label": "px_track", "js": "(()=>{const c=document.getElementById('cv').getContext('2d');const p=(x,y)=>{const d=c.getImageData(x,y,1,1).data;return d[0]+','+d[1]+','+d[2]};return JSON.stringify({black:p(248,465),whiteR:p(491,465),whiteD:p(248,708),margin:p(10,10)})})()"},
            {"op": "eval", "label": "rows_track", "js": "JSON.stringify([...document.querySelectorAll('#ctable tbody tr')].map(t=>t.innerText).filter((_,i)=>i===0||i===27))"},
            {"op": "click", "sel": "#btnNext", "settle": 300},
            {"op": "eval", "label": "s_pos2", "js": "JSON.stringify(window.__tablet.snapshot())"},
            {"op": "click", "sel": "#btnNext", "settle": 200},
            {"op": "click", "sel": "#btnNext", "settle": 200},
            {"op": "click", "sel": "#btnNext", "settle": 300},
            {"op": "eval", "label": "s_pos5", "js": "JSON.stringify(window.__tablet.snapshot())"},
            {"op": "eval", "label": "doc_track", "js": "JSON.stringify(window.__tablet.doc())"},
            {"op": "click", "sel": "#btnMeasure", "settle": 400},
            {"op": "eval", "label": "ruler_txt", "js": "document.getElementById('measure').innerText"},
            {"op": "eval", "label": "ruler_mm", "js": "document.getElementById('mNomMm').textContent"},
            {"op": "shot", "path": os.path.join(EV, "02-直尺校验-标称74.1mm.png")},
            {"op": "eval", "label": "click_apply", "js": "document.getElementById('mInput').value='73.5';document.getElementById('btnApply').click();'ok'"},
            {"op": "wait", "ms": 400},
            {"op": "eval", "label": "s_meas", "js": "JSON.stringify(window.__tablet.snapshot())"},
            {"op": "eval", "label": "info_meas", "js": "document.getElementById('info').innerText"},
            {"op": "eval", "label": "click_reset", "js": "document.getElementById('btnReset').click();'ok'"},
            {"op": "wait", "ms": 300},
            {"op": "eval", "label": "s_reset", "js": "JSON.stringify(window.__tablet.snapshot())"},
            {"op": "eval", "label": "click_sweep", "js": "document.querySelectorAll('#boardBtns button')[2].click();'ok'"},
            {"op": "click", "sel": "#btnRun", "settle": 400},
            {"op": "eval", "label": "s_sweep", "js": "JSON.stringify(window.__tablet.snapshot())"},
            {"op": "eval", "label": "px_sweep", "js": "(()=>{const c=document.getElementById('cv').getContext('2d');const p=(x,y)=>{const d=c.getImageData(x,y,1,1).data;return d[0]+','+d[1]+','+d[2]};return JSON.stringify({black:p(862,533),whiteR:p(997,533),whiteD:p(862,668),margin:p(10,10)})})()"},
            {"op": "eval", "label": "esc", "js": "document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));'ok'"},
            {"op": "wait", "ms": 300},
            {"op": "eval", "label": "back_track", "js": "document.querySelectorAll('#boardBtns button')[1].click();for(let i=0;i<6;i++)document.getElementById('btnPrev').click();'ok'"},
            {"op": "wait", "ms": 300},
            {"op": "eval", "label": "nums_off", "js": "document.getElementById('btnShowNums').click();document.getElementById('btnShowNums').textContent"},
            {"op": "eval", "label": "nums_on", "js": "document.getElementById('btnShowNums').click();document.getElementById('btnShowNums').textContent"},
            {"op": "wait", "ms": 300},
            {"op": "shot", "path": os.path.join(EV, "03-面板-追踪板18mm.png"), "full": True},
            {"op": "console"},
        ])
        errs = res.get("pageErrors") or []
        c.add("控制台零报错", not errs, str(errs[:2]))
        for r in res["results"]:
            if r["op"] == "eval" and not r.get("ok"):
                c.add("eval " + r.get("label", ""), False, str(r.get("error")))

        s_calib = json.loads(ev(res, "s_calib"))
        s_track = json.loads(ev(res, "s_track"))
        s_pos2 = json.loads(ev(res, "s_pos2"))
        s_pos5 = json.loads(ev(res, "s_pos5"))
        s_meas = json.loads(ev(res, "s_meas"))
        s_reset = json.loads(ev(res, "s_reset"))
        s_sweep = json.loads(ev(res, "s_sweep"))
        doc = json.loads(ev(res, "doc_track"))

        c.add("标定板 10.00 mm / 135 px / 12×9 格", abs(s_calib["squareMm"] - 10) < 1e-9 and s_calib["geom"]["sq"] == 135 and s_calib["geom"]["sw"] == 12 and s_calib["geom"]["sh"] == 9, str((s_calib["squareMm"], s_calib["geom"])))
        c.add("追踪板 18.00 mm / 243 px / 8×5 格", abs(s_track["squareMm"] - 18) < 1e-9 and s_track["geom"]["sq"] == 243 and s_track["geom"]["sw"] == 8 and s_track["geom"]["sh"] == 5, str((s_track["squareMm"], s_track["geom"])))
        c.add("扫掠板 10.00 mm / 135 px / 11×8 格", abs(s_sweep["squareMm"] - 10) < 1e-9 and s_sweep["geom"]["sq"] == 135 and s_sweep["geom"]["sw"] == 11 and s_sweep["geom"]["sh"] == 8, str((s_sweep["squareMm"], s_sweep["geom"])))
        c.add("标定板格网左上角 (790,460)", s_calib["geom"]["x0"] == 790 and s_calib["geom"]["y0"] == 460, str((s_calib["geom"]["x0"], s_calib["geom"]["y0"])))
        c.add("追踪板位置1格网左上角 (左边缘 243,460)", s_track["geom"]["x0"] == 243 and s_track["geom"]["y0"] == 460, str((s_track["geom"]["x0"], s_track["geom"]["y0"])))
        c.add("扫掠板格网左上角 (857,528)", s_sweep["geom"]["x0"] == 857 and s_sweep["geom"]["y0"] == 528, str((s_sweep["geom"]["x0"], s_sweep["geom"]["y0"])))
        c.add("画布像素 标定板 黑白正确", ev(res, "px_calib") == '{"black":"0,0,0","whiteR":"255,255,255","whiteD":"255,255,255","margin":"255,255,255"}', str(ev(res, "px_calib")))
        c.add("画布像素 追踪板 黑白正确", ev(res, "px_track") == '{"black":"0,0,0","whiteR":"255,255,255","whiteD":"255,255,255","margin":"255,255,255"}', str(ev(res, "px_track")))
        c.add("画布像素 扫掠板 黑白正确", ev(res, "px_sweep") == '{"black":"0,0,0","whiteR":"255,255,255","whiteD":"255,255,255","margin":"255,255,255"}', str(ev(res, "px_sweep")))
        rows = json.loads(ev(res, "rows_track"))
        c.add("角点表 28 行，0 号板面 0.00, 0.00，27 号 108.00, 54.00",
              s_track["rowsShown"] == 28 and len(rows) == 2 and "0.00, 0.00" in rows[0] and "108.00, 54.00" in rows[1] and "485.5, 702.5" in rows[0] and "1943.5, 1431.5" in rows[1], str(rows))
        c.add("角点编号按钮可切换", ev(res, "nums_off") == "角点编号：隐藏" and ev(res, "nums_on") == "角点编号：显示", str((ev(res, "nums_off"), ev(res, "nums_on"))))
        c.add("位置 1 x0=243 → 位置 2 x0=436 → 位置 5 x0=1013",
              s_track["pos"] == 1 and s_track["geom"]["x0"] == 243 and s_pos2["geom"]["x0"] == 436 and s_pos5["pos"] == 5 and s_pos5["geom"]["x0"] == 1013,
              str((s_track["geom"]["x0"], s_pos2["geom"]["x0"], s_pos5["geom"]["x0"])))
        c.add("导出 JSON：schema/平方像素/平方毫米/格网/步距/行程",
              doc["schema"] == "dic-tablet-track/1" and doc["square_px"] == 243 and doc["square_mm"] == 18
              and doc["grid_px"] == [1944, 1215] and doc["step_px"] == 192.5 and doc["travel_px"] == 770
              and len(doc["files"]) == 5 and all(len(f["corner_px"]) == 28 for f in doc["files"])
              and doc["files"][0]["grid_origin_px"] == [243, 460] and doc["files"][4]["grid_origin_px"] == [1013, 460]
              and doc["files"][0]["corner_px"][0] == [485.5, 702.5] and doc["files"][0]["corner_board_mm"][1] == [18, 0]
              and abs(doc["step_mm"] - 192.5 / 13.5) < 1e-9 and doc["mm_per_px_source"] == "nominal",
              json.dumps({k: doc[k] for k in ("square_px", "square_mm", "grid_px", "step_px", "step_mm", "travel_px")}, ensure_ascii=False))
        c.add("直尺页标称 1000 px = 74.1 mm",
              ev(res, "ruler_mm") == "74.1" and "1000" in ev(res, "ruler_txt") and "74.1" in ev(res, "ruler_txt"), str((ev(res, "ruler_mm"), ev(res, "ruler_txt")[:80])))
        c.add("填 73.5 mm 后追踪板每格 17.86 mm", abs(s_meas["squareMm"] - 243 * 0.0735) < 1e-9 and "17.86" in ev(res, "info_meas"), str(s_meas["squareMm"]))
        c.add("按 R 恢复名义 18.00 mm", abs(s_reset["squareMm"] - 18) < 1e-9 and abs(s_reset["mmPerPx"] - 1 / 13.5) < 1e-12, str(s_reset["squareMm"]))
        info = ev(res, "info_calib")
        c.add("面板文案写明整毫米与 13.5 px/mm", "10.00 mm" in info and "13.5 px/mm" in info, info[:120])
        btns = json.loads(ev(res, "btns"))
        c.add("三块板按钮都带整毫米数", ("标定板（11×8 · 10 mm）" in btns) and ("追踪板（7×4 · 18 mm）" in btns) and ("扫掠板（10×7 · 10 mm）" in btns), str(btns))
    finally:
        if browser:
            browser.terminate()
    return c.summary()


if __name__ == "__main__":
    sys.exit(main())
