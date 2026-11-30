
import re, glob, os

TERM = re.compile(r'^(?:\d+[.、)]\s*|[①②③④⑤⑥⑦⑧⑨]\s*)?([^：<]{2,18})：(.+)$')

def merge_lists(html):
    """把「术语：解释」式的 <ul>/<ol> 合成一段连贯文字。"""
    def repl(m):
        inner = m.group(2)
        items = re.findall(r'<li>([\s\S]*?)</li>', inner)
        if len(items) < 2:
            return m.group(0)
        parsed = []
        for it in items:
            t = re.sub(r'<[^>]+>', '', it).strip()
            mm = TERM.match(t)
            if not mm:
                return m.group(0)          # 有一项不是定义式，就别动它
            parsed.append((mm.group(1).strip(), mm.group(2).strip()))
        parts = []
        for i, (k, v) in enumerate(parsed):
            if i == 0:
                parts.append('%s —— %s' % (k, v))
            else:
                parts.append('%s —— %s' % (k, v))
        return '<p>' + '；'.join(parts) + '。</p>'
    return re.sub(r'<p>([^<]{0,40})</p>\s*(<(ul|ol)>)([\s\S]*?)(</\3>)', lambda m: m.group(1).rstrip('：:') + '。' + repl(m) if False else repl(m), html)

# 上面的正则在 repl 里拿不到 ul 内容，改成两段式处理
def convert(html):
    out, pos = [], 0
    pat = re.compile(r'<(ul|ol)>([\s\S]*?)</\1>')
    for m in pat.finditer(html):
        items = re.findall(r'<li>([\s\S]*?)</li>', m.group(2))
        parsed = []
        for it in items:
            t = re.sub(r'<[^>]+>', '', it).strip()
            mm = TERM.match(t)
            if not mm:
                break
            parsed.append((mm.group(1).strip(), mm.group(2).strip()))
        if len(parsed) < 2 or len(parsed) != len(items):
            continue
        # 前面紧邻的引导句：把结尾的「：」改成「。」
        pre = html[pos:m.start()]
        lead = re.search(r'<p>([^<]{0,60})</p>\s*$', pre)
        if lead and lead.group(1).rstrip().endswith(('：', ':')):
            fixed = lead.group(1).rstrip().rstrip('：:') + '。'
            pre = pre[:lead.start(1)] + fixed + pre[lead.end(1):]
        out.append(pre)
        body = '；'.join('%s —— %s' % (k, v) for k, v in parsed)
        out.append('<p>' + body + '。</p>')
        pos = m.end()
    out.append(html[pos:])
    return ''.join(out)

for f in ['content/讲义/02-单目相机成像模型.html', 'content/讲义/03-单目标定方法.html', 'content/讲义/04-双目立体视觉.html']:
    s = open(f, encoding='utf-8').read()
    n0 = len(re.findall(r'<li>', s))
    s2 = convert(s)
    n1 = len(re.findall(r'<li>', s2))
    open(f, 'w', encoding='utf-8').write(s2)
    print('%s：<li> %d → %d' % (os.path.basename(f), n0, n1))
