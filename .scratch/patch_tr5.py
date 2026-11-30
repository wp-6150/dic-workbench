
fn = 'scripts/test_reading.py'
s = open(fn, encoding='utf-8').read()
i = s.index('JS_APX = ')
j = s.index('JS_LAST = ')
new = '''JS_APX = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
location.hash='#handout!sec-1.1'; await w(1400);
const sel="#hd-tree .hd-vol[data-vol='appendix']";
const box=()=>document.querySelector(sel+" + .hd-volbox");
const closed0=!!(box()&&box().classList.contains('closed'));
const v=document.querySelector(sel); if(!v) return JSON.stringify({err:'no-volume'});
v.click(); await w(600);
const b2=box();
const closed1=!!(b2&&b2.classList.contains('closed'));
const rows=b2?b2.querySelectorAll('.hd-ch').length:0;
const vols=[...document.querySelectorAll('#hd-tree .hd-vol')].map(e=>e.getAttribute('data-vol')||e.getAttribute('data-vgo'));
return JSON.stringify({closed0, closed1, rows, vols});})()"""

'''
s = s[:i] + new + s[j:]
open(fn, 'w', encoding='utf-8').write(s)
print('rewritten')
