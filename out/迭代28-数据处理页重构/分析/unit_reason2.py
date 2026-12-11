
import os, sys, json
os.chdir(r"D:\daxue\毕设\DIC课设工作台")
sys.path.insert(0, os.path.join(os.getcwd(), "采集台"))
sys.path.insert(0, os.path.join(os.getcwd(), "标定"))
import process_api as P
cal = json.load(open(os.path.join(os.getcwd(), "数据", "runs", "20261201T163418_R0L2", "calib", "calibration.json"), encoding="utf-8"))
fr = [f for f in cal["frames"] if f["frame_key"] == "P0003_R"][0]
it = P.diagnose_frames([fr], None, cal, only_over=False)[0]
print("真实 P0003_R：误差 %.3f px" % it["err_px"])
print("  指标:", {k: (round(v, 3) if isinstance(v, float) else v) for k, v in it["indicators"].items()})
print("  原因A ->", it["reason"])
i2 = dict(it["indicators"]); i2["covmin"] = 0.12
print("  只把 covmin 改到 0.12 ->", P.why_high_error(i2))
i3 = dict(it["indicators"]); i3["tilt_deg"] = 5.0
print("  只把倾角改到 5 degrees ->", P.why_high_error(i3))
i4 = dict(it["indicators"]); i4["tilt_deg"] = 5.0; i4["border_px"] = 40.0
print("  倾角 5 + 贴边 40 ->", P.why_high_error(i4))
