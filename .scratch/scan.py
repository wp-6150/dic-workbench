
import re, glob, os
def offenders(path):
    s = open(path, encoding='utf-8').read()
    out = []
    # 段落里「短术语：解释」开头的
    for m in re.finditer(r'<p>([^<]{0,30})：', s):
        out.append(('冒号定义', m.group(1)[-24:]))
    # <li> 里的「X：」或 ① ② ③ ④ 串
    for m in re.finditer(r'<li>([^<]{0,26})：', s):
        out.append(('列表定义', m.group(1)[-24:]))
    return out
tot = 0
for f in sorted(glob.glob('content/讲义/0*.html')):
    o = offenders(f)
    if o:
        tot += len(o)
        print('%-28s %2d 处  例：%s' % (os.path.basename(f)[:26], len(o), o[:3]))
print('合计', tot)
