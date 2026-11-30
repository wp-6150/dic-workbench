
import json, re
p = 'content/讲义/_index.json'
d = json.load(open(p, encoding='utf-8'))
VOL = {'ch0': 'flow', 'ch1': 'text', 'ch2': 'text', 'ch3': 'text', 'ch4': 'text',
       'apA': 'appendix', 'apB': 'appendix', 'apC': 'appendix', 'apD': 'appendix',
       'apE': 'case', 'apF': 'appendix', 'apG': 'code'}
for ch in d['chapters']:
    ch['volume'] = VOL.get(ch['id'], 'text')
json.dump(d, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
print({c['id']: c['volume'] for c in d['chapters']})
