
fn = 'scripts/test_reading.py'
s = open(fn, encoding='utf-8').read()
anchor = '            {"op": "eval", "label": "spy", "await": True, "js": JS_SPY},'
add = '''            # ②c 跨卷跳转 → 顶部出现「返回原文」→ 点了回到原来那一节
            {"op": "eval", "label": "ret", "await": True, "js": """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
                location.hash='#handout!sec-3.2'; await w(1400);
                window.scrollTo(0,900); await w(300);
                const j=[...document.querySelectorAll('#hd-main .hd-jump')].find(a=>/附录 E/.test(a.textContent));
                if(!j) return JSON.stringify({err:'no-jump'});
                j.click(); await w(1500);
                const bar=document.querySelector('#hd-main .hd-ret');
                const text=bar&&bar.textContent;
                if(bar) bar.click(); await w(1600);
                const el=document.getElementById('sec-3.1');
                const top=el?Math.round(el.getBoundingClientRect().top):null;
                return JSON.stringify({jumpHash:'#handout!sec-E3', barText:text, backHash:location.hash, secTop:top});})()"""},
'''
assert s.count(anchor) == 1
s = s.replace(anchor, add + anchor)
old = '        sp = json.loads(ev(res, "spy") or "{}")'
new = '''        rt = json.loads(ev(res, "ret") or "{}")
        c.add("从正文跳进附录后，顶部出现「返回原文」", bool(rt.get("barText")), "文字：%s" % rt.get("barText"))
        c.add("返回条写明从哪一节走的", "3." in (rt.get("barText") or ""), rt.get("barText") or "")
        c.add("点返回条回到原来那一节", rt.get("backHash") == "#handout!sec-3.1", "回到 %s" % rt.get("backHash"))
        c.add("回去后那一节在视口里（不是停在页顶或页底）",
              rt.get("secTop") is not None and -10 <= (rt.get("secTop") or -999) <= 400,
              "该节距顶 %s px" % rt.get("secTop"))

        sp = json.loads(ev(res, "spy") or "{}")'''
assert s.count(old) == 1
s = s.replace(old, new)
open(fn, 'w', encoding='utf-8').write(s)
print('ok')
