
import re
s = open('content/讲义/01-相机与图像基础.html', encoding='utf-8').read()
for key in ['相机主要由以下几部分组成', '相机工作过程可以概括为四步', '如何获取一张好的图像']:
    i = s.find(key)
    j = s.find('</ul>', i)
    print('=== ', key)
    print(s[i-8:j+5][:900])
    print()
