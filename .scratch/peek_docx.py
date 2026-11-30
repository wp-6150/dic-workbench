
import zipfile, re, os, sys, json
D = r'D:\1119106656\文件'
want = ['三角化算例_无畸变 (1).docx','重投影误差算例 (1).docx','三角化算例_畸变与校正 (1).docx',
        '第1点完整手算过程 (1).docx','第1点完整手算过程-习题版.docx','第1点完整手算过程-MATLAB代码版.docx']
def text(p):
    with zipfile.ZipFile(p) as z:
        xml = z.read('word/document.xml').decode('utf-8', 'ignore')
    xml = xml.replace('</w:p>', '\n')
    xml = re.sub(r'<w:tab[^>]*/>', '\t', xml)
    txt = re.sub(r'<[^>]+>', '', xml)
    txt = txt.replace('&amp;','&').replace('&lt;','<').replace('&gt;','>').replace('&quot;','"')
    return re.sub(r'\n{3,}', '\n\n', txt)
out = {}
for n in want:
    p = os.path.join(D, n)
    if not os.path.isfile(p):
        out[n] = 'MISSING'; continue
    t = text(p)
    out[n] = {'chars': len(t), 'head': t[:260]}
for k, v in out.items():
    print('###', k)
    print(v if isinstance(v,str) else ('%d 字 | 开头: %s' % (v['chars'], v['head'].replace('\n',' / '))))
