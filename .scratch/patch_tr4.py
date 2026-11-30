
fn = 'scripts/test_reading.py'
s = open(fn, encoding='utf-8').read()
old = s[s.index('JS_APX = '):s.index('JS_LAST = ')]
new = '''JS_APX = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
location.hash='#handout!sec-1.1'; await w(1400);
const vol=()=>document.querySelector('#hd-tree .hd-vol[data-vol=\\'appendix\\']');
const box=()=>document.querySelector('#hd-tree .hd-vol[data-vol=\\'appendix\\'] + .hd-volbox');
const closed0=!!(box()&&box().classList.contains('closed'));
const v=vol(); if(!v) return JSON.stringify({err:'no-volume'});
v.click(); await w(500);
const closed1=!!(box()&&box().classList.contains('closed'));
const rows=box()?box().querySelectorAll('.hd-ch').length:0;
const vols=[...document.querySelectorAll('#hd-tree .hd-vol')].map(e=>e.getAttribute('data-vol')||e.getAttribute('data-vgo'));
return JSON.stringify({closed0, closed1, rows, vols});})()"""

'''
s = s.replace(old, new)
old2 = '''        ap = json.loads(ev(res, "appendix") or "{}")
        c.add("附录默认收起", ap.get("closed0") is True, "closed0=%s" % ap.get("closed0"))
        c.add("点分组头能展开，列出全部 7 篇", ap.get("closed1") is False and ap.get("rows") == 7,
              "rows=%s closed1=%s" % (ap.get("rows"), ap.get("closed1")))'''
new2 = '''        ap = json.loads(ev(res, "appendix") or "{}")
        vols = ap.get("vols") or []
        c.add("目录树分成六卷（全过程/正文/线代/附录/代码/算例）",
              vols[:2] == ["flow", "text"] and "appendix" in vols and "code" in vols
              and "case" in vols and "algebra" in vols, "实际：%s" % vols)
        c.add("附录卷默认收起", ap.get("closed0") is True, "closed0=%s" % ap.get("closed0"))
        c.add("点卷头能展开，露出附录各篇", ap.get("closed1") is False and (ap.get("rows") or 0) >= 4,
              "rows=%s closed1=%s" % (ap.get("rows"), ap.get("closed1")))'''
s = s.replace(old2, new2)
open(fn, 'w', encoding='utf-8').write(s)
print('ok')
