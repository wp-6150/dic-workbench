
import re, os
src = open(os.path.join(os.getcwd(), "采集台", "process_page.html"), encoding="utf-8").read()
m = re.search(r"<script>(.*)</script>", src, re.S)
out = os.path.join(os.getcwd(), "out", "迭代28-数据处理页重构", "分析", "page_script.js")
open(out, "w", encoding="utf-8").write(m.group(1))
print("ok")
