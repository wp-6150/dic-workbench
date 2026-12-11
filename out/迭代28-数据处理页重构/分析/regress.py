
import json, os, sys, time
os.chdir(r"D:\daxue\毕设\DIC课设工作台")
sys.path.insert(0, os.path.join(os.getcwd(), "采集台"))
import web_capture as W
app = W.create_app(None, require_auth=False)
c = app.test_client()
ok = True
def chk(name, cond, extra=""):
    global ok
    ok = ok and bool(cond)
    print(("  OK  " if cond else "  FAIL") + "  " + name + ("  " + str(extra) if extra else ""))

r = c.get("/process"); chk("GET /process 200", r.status_code == 200)
d = c.get("/api/process/sessions").get_json(); chk("sessions", d["ok"] and len(d["sessions"]) >= 7, len(d["sessions"]))
s = [x for x in d["sessions"] if x["name"] == "20261201T163418_R0L2"][0]
chk("sessions 老字段没改名", all(k in s for k in ("left", "right", "calibrated", "mode", "board", "rms", "shot_mode")))
chk("sessions 新增 board_source", "board_source" in s, s.get("board_source"))
d = c.get("/api/process/result?session=20261201T160953_5_R0L2").get_json()
chk("/result 结构不变", d["ok"] and "calibration" in d)
chk("/result 新增 stats/result_path", "stats" in d and "result_path" in d,
    "mean=%.3f max=%.3f" % (d["stats"]["mean"], d["stats"]["max"]))
chk("/result per_side", set(d["stats"]["per_side"]) == {"L", "R"})
d = c.get("/api/process/diagnostics?session=20261201T163418_R0L2").get_json()
chk("/diagnostics", d["ok"] and len(d["items"]) == 6, "items=%d" % len(d["items"]))
chk("每条都有中文原因+指标", all(i["reason"] and i["indicators"] for i in d["items"]))
d = c.get("/api/process/image?session=20261201T163418_R0L2&file=raw/right/P0003_R.png")
chk("/image 老接口", d.status_code == 200 and d.mimetype == "image/png")
d = c.get("/api/process/engine").get_json(); chk("/engine page_api", d.get("page_api") == 2)
d = c.get("/api/process/pair_candidates").get_json(); chk("/pair_candidates", d["ok"] and len(d["sessions"]) > 0, len(d["sessions"]))
# 错误路径
d = c.get("/api/process/result?session=../etc").get_json(); chk("越界会话被拒", not d["ok"], d.get("error"))
d = c.post("/api/process/stereo-from-mono", json={"left_session": "20261202T152429_L0R2", "right_session": "20261202T152913_L0R2"}).get_json()
chk("左右选错侧要报错", not d["ok"], d.get("error"))
print("\n结果:", "全部通过" if ok else "有失败项")
sys.exit(0 if ok else 1)
