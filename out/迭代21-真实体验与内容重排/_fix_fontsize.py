"""一次性脚本：把手写层 handout.css 的硬编码字号收敛到 4 级变量。
放进文件跑，避免 Git Bash 把正则里的反斜杠当路径转换（实测会被改写成斜杠 s）。
"""
import re
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
p = os.path.join(ROOT, 'app', 'static', 'css', 'handout.css')
s = open(p, encoding='utf-8').read()

mp = {
    '20px': 'var(--hd-fs-h2)', '18px': 'var(--hd-fs-h2)',
    '15.5px': 'var(--hd-fs-h3)',
    '15px': 'var(--hd-fs-body)', '14.5px': 'var(--hd-fs-body)', '14px': 'var(--hd-fs-body)',
    '13.5px': 'var(--hd-fs-meta)', '13px': 'var(--hd-fs-meta)',
    '12.5px': 'var(--hd-fs-meta)', '12px': 'var(--hd-fs-meta)',
}


def repl(m):
    return 'font-size: ' + mp.get(m.group(1), m.group(1))


pat = re.compile(r'font-size: ([0-9]+(?:\.[0-9]+)?px)')
s, n = pat.subn(repl, s)
print('替换字号声明', n, '处')
print('残留硬编码 px 字号', len(re.findall(r'font-size: [0-9.]+px', s)))
print('变量引用', s.count('var(--hd-fs-'))
open(p, 'w', encoding='utf-8').write(s)
