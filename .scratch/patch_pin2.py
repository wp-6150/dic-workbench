
fn = 'scripts/test_reading.py'
s = open(fn, encoding='utf-8').read()
anchor = '            {"op": "eval", "label": "spy", "await": True, "js": JS_SPY},'
add = '''            {"op": "eval", "label": "pinned", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                const t=document.getElementById('hd-tree');
                const a=Math.round(t.getBoundingClientRect().top);
                window.scrollTo(0,2400); await w(500);
                const b=Math.round(t.getBoundingClientRect().top);
                location.hash='#handout!sec-4.6'; await w(1500);
                const on=document.querySelector('#hd-tree .hd-sec.on');
                const nb=on&&on.getBoundingClientRect(), tb=t.getBoundingClientRect();
                const vis=!!(nb && nb.top>=tb.top-2 && nb.bottom<=tb.bottom+2);
                return JSON.stringify({a,b,vis,bar:parseInt(getComputedStyle(document.documentElement).getPropertyValue('--top-h'))});})()"""},
'''
assert s.count(anchor) == 1
s = s.replace(anchor, add + anchor)
old = '        sp = json.loads(ev(res, "spy") or "{}")'
new = '''        pin = json.loads(ev(res, "pinned") or "{}")
        c.add("滚页面时左侧目录不动（固定）", pin.get("a") == pin.get("b") and pin.get("a") is not None,
              "滚动前 y=%s 滚动后 y=%s" % (pin.get("a"), pin.get("b")))
        c.add("目录不压在顶栏下面", (pin.get("a") or 0) >= (pin.get("bar") or 0),
              "目录 y=%s 顶栏=%s" % (pin.get("a"), pin.get("bar")))
        c.add("换到远处那一节后，当前节仍留在目录框内", pin.get("vis") is True, "可见=%s" % pin.get("vis"))

        sp = json.loads(ev(res, "spy") or "{}")'''
assert s.count(old) == 1
s = s.replace(old, new)
open(fn, 'w', encoding='utf-8').write(s)
print('ok')
