
import os, sys, json
os.chdir(r"D:\daxue\毕设\DIC课设工作台")
sys.path.insert(0, os.path.join(os.getcwd(), "采集台"))
import process_api as P

base = {"lap": 30.0, "cov_avg": 0.55, "covmin": 0.55, "area_frac": 0.09, "border_px": 400.0, "tilt_deg": 10.0}
print("阈值常量:", {"over": P.DIAG_OVER_PX, "tilt": P.DIAG_TILT_DEG, "covmin": P.DIAG_COVMIN,
                    "border": P.DIAG_BORDER_PX, "area": P.DIAG_AREA, "stereo_rms": P.MAX_STEREO_RMS})
print("都正常      ->", P.why_high_error(base))
cases = [
    ("倾角 36°", dict(base, tilt_deg=36.0)),
    ("covmin 0.18", dict(base, covmin=0.18)),
    ("贴边 120px", dict(base, border_px=120.0)),
    ("面积 0.015", dict(base, area_frac=0.015)),
    ("倾角36+covmin0.2", dict(base, tilt_deg=36.0, covmin=0.20)),
]
for name, ind in cases:
    print("%-18s ->" % name, P.why_high_error(ind))
# 真实数据里的一张：只把 covmin 改小，文案必须跟着变
d = P.diagnose_frames
import calib_cli as C
cal = json.load(open(os.path.join(os.getcwd(), "数据", "runs", "20261201T163418_R0L2", "calib", "calibration.json"), encoding="utf-8"))
fr = [f for f in cal["frames"] if f["frame_key"] == "P0003_R"][0]
items = P.diagnose_frames([fr], None, cal, only_over=False)
it = items[0]
print("\n真实 P0003_R 误差 %.3f px 指标 %s" % (it["err_px"], {k: (round(v,3) if isinstance(v,float) else v) for k,v in (it["indicators"] or {}).items()}))
print("  原因A ->", it["reason"])
ind2 = dict(it["indicators"]); ind2["covmin"] = 0.12
print("  只把 covmin 改到 0.12 后 ->", P.why_high_error(ind2))
ind3 = dict(it["indicators"]); ind3["tilt_deg"] = 5.0
print("  只把倾角改到 5° 后      ->", P.why_high_error(ind3))
