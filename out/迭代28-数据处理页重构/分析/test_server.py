
import os, sys
os.chdir(r"DIC课设工作台")
sys.path.insert(0, os.path.join(os.getcwd(), "采集台"))
import web_capture as W
app = W.create_app(None, require_auth=False)
app.run(host="127.0.0.1", port=8399, threaded=True, debug=False)
