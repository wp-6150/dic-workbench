
fn = 'scripts/test_reading.py'
s = open(fn, encoding='utf-8').read()
# 1) JS：把「滚轮跨章」改成「滚轮不换章 + 点按钮才换章」
old_down = s[s.index('JS_DOWN = '):s.index('JS_UP = ')]
new_down = '''JS_DOWN = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
window.scrollTo(0,document.documentElement.scrollHeight); await w(400);
const before=location.hash;
for(let i=0;i<4;i++){window.dispatchEvent(new WheelEvent('wheel',{deltaY:120,bubbles:true,cancelable:true}));await w(90);}
await w(1200);
const afterWheel=location.hash;
const b=document.querySelector('#hd-main .hd-next');
const btnText=b&&b.textContent;
if(b) b.click();
await w(1800);
return JSON.stringify({before, afterWheel, btnText, afterBtn:location.hash});})()"""

'''
s = s.replace(old_down, new_down)
old_up = s[s.index('JS_UP = '):s.index('JS_APX = ')]
new_up = '''JS_UP = """(async()=>{const w=ms=>new Promise(r=>setTimeout(r,ms));
window.scrollTo(0,0); await w(500);
const before=location.hash;
for(let i=0;i<4;i++){window.dispatchEvent(new WheelEvent('wheel',{deltaY:-140,bubbles:true,cancelable:true}));await w(90);}
await w(1200);
const afterWheel=location.hash;
const p=document.querySelector('#hd-main .hd-prev');
if(p) p.click();
await w(1800);
const firstPart=(document.querySelector('#hd-main .hd-part')||{}).id;
const chOn=document.querySelector('#hd-tree .hd-ch.on');
return JSON.stringify({before, afterWheel, afterBtn:location.hash, firstPart,
chOn:chOn&&chOn.textContent.trim()});})()"""

'''
s = s.replace(old_up, new_up)
# 2) 断言：换掉两条自动翻的判据
old_a = '''        dn = json.loads(ev(res, "down") or "{}")
        c.add("章末继续下滚 → 进下一章", dn.get("after") != dn.get("before"),
              "%s → %s" % (dn.get("before"), dn.get("after")))

        up = json.loads(ev(res, "up") or "{}")
        # 只比 hash 变没变是不够的：读错目标时也会「变」，只是变到了本章里的另一节。
        # 所以还要看页面上真正渲染的是哪一章、左侧高亮的是哪一章。
        c.add("章首继续上滚 → 回到上一章（页面换成第 3 章）",
              (up.get("firstPart") or "").startswith("sec-3.") or (up.get("firstPart") or "").startswith("intro-ch3"),
              "hash %s → %s；首段 %s" % (up.get("before"), up.get("after"), up.get("firstPart")))
        c.add("回上一章时左侧高亮的是第 3 章", "第3章" in (up.get("chOn") or ""), "高亮：%s" % up.get("chOn"))
        c.add("回上一章时落在章末（不是章首）", bool(up.get("atBottom")), "是否在底部：%s" % up.get("atBottom"))'''
new_a = '''        dn = json.loads(ev(res, "down") or "{}")
        # 2026-11-29 用户决策：取消自动翻章 —— 滚到底必须停住，只有按钮/目录能换章
        c.add("章末继续下滚不再自动换章（手动切换）",
              dn.get("afterWheel") == dn.get("before"),
              "滚轮后 hash 仍是 %s" % dn.get("afterWheel"))
        c.add("章末「下一章」按钮写了章名", "下一章" in (dn.get("btnText") or ""), "按钮：%s" % dn.get("btnText"))
        c.add("点「下一章」按钮才换章", dn.get("afterBtn") != dn.get("before"),
              "%s → %s" % (dn.get("before"), dn.get("afterBtn")))

        up = json.loads(ev(res, "up") or "{}")
        c.add("章首继续上滚也不自动换章", up.get("afterWheel") == up.get("before"),
              "滚轮后 hash 仍是 %s" % up.get("afterWheel"))
        c.add("点「上一节」按钮回到上一章（页面换成第 3 章）",
              (up.get("firstPart") or "").startswith("sec-3.") or (up.get("firstPart") or "").startswith("intro-ch3"),
              "hash %s → %s；首段 %s" % (up.get("before"), up.get("afterBtn"), up.get("firstPart")))
        c.add("回上一章时左侧高亮的是第 3 章", "第3章" in (up.get("chOn") or ""), "高亮：%s" % up.get("chOn"))'''
s = s.replace(old_a, new_a)
# 3) 章节初值：现在从 sec-3.1 开始，down 的前置状态要对
s = s.replace('url = "http://127.0.0.1:%d/?v=reading-test#handout!sec-2.1" % PORT_WEB',
              'url = "http://127.0.0.1:%d/?v=reading-test#handout!sec-3.1" % PORT_WEB')
open(fn, 'w', encoding='utf-8').write(s)
print('ok', len(s))
