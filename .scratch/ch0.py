
import json
p = 'content/讲义/_index.json'
d = json.load(open(p, encoding='utf-8'))
for ch in d['chapters']:
    if ch['id'] == 'ch0':
        ch['title'] = '总路线：从像素到三维点'
        ch['no'] = None
json.dump(d, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print('ch0 ->', [c for c in d['chapters'] if c['id']=='ch0'])
