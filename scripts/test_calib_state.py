# -*- coding: utf-8 -*-
"""数据处理页 · 标定状态保存 / 成对剔除 / 综合误差 / 导出内参 的后端回归（不靠浏览器）。

用 标定/make_synthetic_session.py 在 数据/runs 下临时造一个假会话（跑完删掉，产物里的历史也删掉），
走 process_api 的真实 Flask 路由：
  1. 开始标定 → 结果里有 excluded_frames / pairs / pair_stats；
  2. 剔一对（只写 _L，整对跟着走）→ 结果写回 会话/calib/calibration.json，重新打开还在；
  3. 恢复那一对 → 回到 n0 张；
  4. 先剔除再点「开始标定」→ 已删的仍然剔掉；
  5. 导出内参 200 且含 K/畸变/双目；不存在会话给 4xx；
  6. 综合误差口径：一对 = 左右两张误差的均方根。

跑法：.venv/Scripts/python.exe scripts/test_calib_state.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe")
if not os.path.isfile(PY):
    PY = sys.executable
DATA = os.path.join(ROOT, "数据", "runs")
PROD = os.path.join(ROOT, "产物")
SESS = "_selftest_calib_state"


def main() -> int:
    os.chdir(ROOT)
    d = os.path.join(DATA, SESS)
    if os.path.isdir(d):
        shutil.rmtree(d)
    before = set(os.listdir(PROD)) if os.path.isdir(PROD) else set()
    failed = []

    def chk(name, cond, extra=""):
        print(("PASS " if cond else "FAIL ") + name + ((" | " + str(extra)) if extra else ""))
        if not cond:
            failed.append(name)

    try:
        r = subprocess.run([PY, os.path.join(ROOT, "标定", "make_synthetic_session.py"),
                            "--out", d, "--pairs", "8", "--cols", "9", "--rows", "6",
                            "--square", "18", "--width", "1296", "--height", "972"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        chk("合成会话生成成功", r.returncode == 0 and os.path.isdir(d), (r.stderr or "")[-200:])
        sys.path.insert(0, os.path.join(ROOT, "采集台"))
        import process_api as P
        from flask import Flask
        app = Flask(__name__)
        app.register_blueprint(P.bp)
        c = app.test_client()

        def post(path, body):
            rr = c.post(path, json=body)
            return rr.get_json(silent=True) or {}

        def get(path):
            rr = c.get(path)
            return rr.status_code, (rr.get_json(silent=True) or {})

        # 0) 综合误差口径（纯函数）
        v = P._pair_view({"frames": [
            {"frame_key": "P0001_L", "pair_key": "P0001", "side": "L", "reproj_err_px": 0.3},
            {"frame_key": "P0001_R", "pair_key": "P0001", "side": "R", "reproj_err_px": 0.4}]})
        want = (0.09 + 0.16) / 2.0
        chk("一对的综合误差 = 左右误差的均方根",
            len(v["pairs"]) == 1 and abs(v["pairs"][0]["err"] ** 2 - want) < 1e-12,
            v["pairs"][0]["err"] if v["pairs"] else None)

        # 1) 开始标定
        j = post("/api/process/calibrate", {"session": SESS, "cols": 9, "rows": 6,
                                            "square": 18, "side": "auto"})
        chk("开始标定成功", j.get("ok"), (j.get("error") or "")[:120])
        st, j = get("/api/process/result?session=" + SESS)
        cal0 = j.get("calibration") or {}
        n0 = len(cal0.get("frames") or [])
        chk("结果带 pairs / pair_stats / excluded_frames",
            j.get("ok") and isinstance(j.get("pairs"), list) and isinstance(j.get("pair_stats"), dict)
            and isinstance(cal0.get("excluded_frames"), list), (n0, len(j.get("pairs") or [])))

        # 2) 剔一对（只写 _L）→ 整对走、写回会话
        fk = (cal0.get("frames") or [{}])[0].get("frame_key")
        j2 = post("/api/process/recalibrate", {"session": SESS, "excluded": [fk]})
        chk("剔除并重算成功", j2.get("ok"), (j2.get("error") or "")[:120])
        res = j2.get("result") or {}
        chk("只点左图也成对剔除（2 张进 excluded_frames）",
            len(res.get("excluded_frames") or []) == 2 and len(res.get("frames") or []) == n0 - 2,
            (len(res.get("excluded_frames") or []), len(res.get("frames") or []), n0))
        sess_cal = os.path.join(d, "calib", "calibration.json")
        chk("重算结果写回会话 calibration.json",
            j2.get("persisted") is True and os.path.abspath(j2.get("result_path", "")) == os.path.abspath(sess_cal),
            j2.get("result_path"))
        disk = json.load(open(sess_cal, encoding="utf-8"))
        chk("重新打开：会话结果里仍有 2 张已删除记录",
            len(disk.get("excluded_frames") or []) == 2
            and len((disk.get("quality") or {}).get("excluded") or []) == 2,
            (disk.get("quality") or {}).get("excluded"))
        st, jr = get("/api/process/result?session=" + SESS)
        chk("重新读结果仍保持删除状态",
            len((jr.get("calibration") or {}).get("excluded_frames") or []) == 2)

        # 3) 恢复那一对（excluded 传空清单 = 全部放回）
        j3 = post("/api/process/recalibrate", {"session": SESS, "excluded": []})
        chk("恢复成功", j3.get("ok"), (j3.get("error") or "")[:120])
        if j3.get("ok"):
            chk("恢复后拍数回到原样、excluded_frames 清空",
                len(j3["result"].get("frames") or []) == n0
                and len(j3["result"].get("excluded_frames") or []) == 0,
                (len(j3["result"].get("frames") or []), n0))

        # 4) 先剔一对，再点「开始标定」→ 剔除保持
        j4 = post("/api/process/recalibrate", {"session": SESS, "excluded": ["P0002_L"]})
        n_ex2 = len((j4.get("result") or {}).get("frames") or [])
        j5 = post("/api/process/calibrate", {"session": SESS, "cols": 9, "rows": 6,
                                             "square": 18, "side": "auto"})
        st, j6 = get("/api/process/result?session=" + SESS)
        cal6 = j6.get("calibration") or {}
        chk("重新开始标定不会把已删除的放回来",
            j5.get("ok") and len(cal6.get("frames") or []) == n_ex2
            and len(cal6.get("excluded_frames") or []) >= 2,
            (len(cal6.get("frames") or []), n_ex2, len(cal6.get("excluded_frames") or [])))

        # 5) 导出内参
        rr = c.get("/api/process/export-intrinsics?session=" + SESS)
        ex = rr.get_json(silent=True) or {}
        chk("导出内参 200 且是附件 JSON",
            rr.status_code == 200 and "attachment" in (rr.headers.get("Content-Disposition") or "")
            and ex.get("schema") == "dic-intrinsics/1", rr.status_code)
        chk("内参导出含左右相机 K/畸变 与双目 R/T/基线",
            "L" in (ex.get("cameras") or {}) and "R" in (ex.get("cameras") or {})
            and ex.get("stereo") and ex["stereo"].get("baseline_mm"), list(ex.keys()))
        rr2 = c.get("/api/process/export-intrinsics?session=_nope_xyz_")
        chk("没有这个会话 → 4xx 而不是 200", rr2.status_code in (400, 404), rr2.status_code)
    finally:
        shutil.rmtree(d, ignore_errors=True)
        if os.path.isdir(PROD):
            for name in set(os.listdir(PROD)) - before:
                if name.startswith("剔除-" + SESS):
                    shutil.rmtree(os.path.join(PROD, name), ignore_errors=True)
    print("共 %d 条失败" % len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())