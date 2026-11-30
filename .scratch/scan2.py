
import re, glob, os
pat_li = re.compile(r'<li>([^<]{2,16})：')
for f in sorted(glob.glob('content/讲义/0*.html')):
    s = open(f, encoding='utf-8').read()
    hits = pat_li.findall(s)
    if hits:
        print('%-26s %2d 条  %s' % (os.path.basename(f)[:24], len(hits), hits[:6]))
# 1.4 段落原文
s = open('content/讲义/01-相机与图像基础.html', encoding='utf-8').read()
a = s.index('id="sec-1.4"'); b = s.index('id="sec-1.5"')
seg = s[a:b]
t = re.sub(r'<figure[\s\S]*?</figure>', '【图】', seg)
print('\n--- 1.4 结构 ---')
print(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' | ', t))[:1200])
