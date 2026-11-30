
import re
for f, keys in [('content/讲义/02-单目相机成像模型.html', ['四个坐标系']),
                ('content/讲义/04-双目立体视觉.html', ['匹配窗口的尺寸']),
                ('content/讲义/03-单目标定方法.html', ['亮度足够且均匀']),
                ('content/讲义/01-相机与图像基础.html', ['相机是一条链'])]:
    s = open(f, encoding='utf-8').read()
    for k in keys:
        i = s.find(k)
        j = s.find('</ul>', i); j2 = s.find('</ol>', i)
        end = min([x for x in (j, j2) if x > 0] or [i+300])
        print('===', f.split('/')[-1], k)
        print(re.sub(r'\s+', ' ', s[max(0,i-40):end+5])[:520])
        print()
