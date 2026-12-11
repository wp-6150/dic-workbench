
import os, sys, json
os.chdir(r"D:\daxue\毕设\DIC课设工作台")
sys.path.insert(0, os.path.join(os.getcwd(), "采集台"))
sys.path.insert(0, os.path.join(os.getcwd(), "标定"))
import process_api as P
cal = json.load(open(os.path.join(os.getcwd(), "数据", "runs", "20261201T163418_R0L2", "calib", "calibration.json"), encoding="utf-8"))
print("source:", {k: (str(v)[:80]) for k, v in (cal.get("source") or {}).items() if k in ("left_dir", "right_dir", "session")})
fr = [f for f in cal["frames"] if f["frame_key"] == "P0003_R"][0]
print("frame.file:", fr["file"], "side:", fr["side"])
p = P._frame_image_path(fr, None, cal)
print("解析到:", p, "存在:", p.is_file() if p else None)
