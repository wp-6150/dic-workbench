
import re
fn = 'app/static/js/chapter-nav.js'
s = open(fn, encoding='utf-8').read()

# 1) 头部契约改成「手动翻章」
s = s.replace("""   2026-11-29 再修三条（真浏览器 CDP 实测）：""",
"""   2026-11-29 晚：**取消自动翻章**（用户决策 5）——整章连续读之后，节与节之间不再断，
   当初做「滚到底自动翻」的理由（小标题之间不连续）已经不成立。现在换章只有两个入口：
   点节尾的「下一章」按钮、点左侧目录。滚到底就停住。

   2026-11-29 再修三条（真浏览器 CDP 实测）：""")
s = s.replace("""     4) 翻一节的延迟 1.2 s，实测量到 1413 ms，像卡住。现在 260 ms。
     5) 短节会连翻：一次滚轮惯性可以一路翻好几节。翻完给 700 ms 静默期，
        并记住「这一节刚从 fromId 自动翻过来」，同一次动作只翻一节。""",
"""     4) 翻一节的延迟 1.2 s，实测量到 1413 ms，像卡住 —— 已随「取消自动翻章」一并删掉。
     5) 短节会连翻 —— 同上，不再有自动翻，就没有连翻。""")

# 2) 删掉自动翻页的整套状态与函数
s = re.sub(r"  var timer = null, io = null, watched = \[\], watchedStart = null;\n.*?  function cancel\(\) \{[^\n]*\n  \}\n", """  var io = null, watched = [], watchedStart = null, spyRaf = 0;
""", s, flags=re.S)

# atBottom/atTop 只被自动翻用到，删掉
s = re.sub(r"  function atBottom\(\) \{.*?\n  \}\n  function atTop\(\) \{[^\n]*\}\n", "", s, flags=re.S)

# go() 里的静默期与锁
s = s.replace("""    if (lockFor === fromId + dir) return;
    cancel();
    lockFor = fromId + dir;
    quietUntil = Date.now() + QUIET_MS;
    n.go(v, t.id, { end: dir === 'prev' });""",
"""    n.go(v, t.id, { end: dir === 'prev' });""")

# tryGo / arm 整段删掉
s = re.sub(r"  function tryGo\(dir\) \{.*?\n  \}\n\n  /\* 只在「已经在边界上」.*?\n  \}\n", "", s, flags=re.S)

# 事件监听：轮滚 / 键盘 / 触屏 自动翻，全部删掉；只留滚动联动
s = re.sub(r"  /\* 侧栏自己会滚.*?\n  \}, \{ passive: true \}\);\n\n  window.addEventListener\('keydown'.*?\n  \}\);\n\n  window.addEventListener\('touchend'[^\n]*\n",
           "", s, flags=re.S)
# bind() 里对 io/atStart/atEnd 的处理整段替换
s = re.sub(r"    var s = startEl\(v\), e = endEl\(v\);\n.*?    if \(s\) io\.observe\(s\);\n    spyTick\(\);\n  \}",
"""    var s = startEl(v);
    /* 2026-11-29：自动翻章取消后，节首/节尾不再需要「是否进视口」的判定，
       观察器只留一个用途 —— 目录树上的当前节高亮（spyTick）。 */
    if (s !== watchedStart) watchedStart = s;
    spyTick();
  }""", s, flags=re.S)

# state() 里去掉 atStart/atEnd/lockFor/quiet
s = s.replace("""      return { atStart: atStart, atEnd: atEnd, y: Math.round(window.scrollY || 0),
        lockFor: lockFor, quiet: Date.now() < quietUntil, first: firstSec(view()) };""",
"""      return { y: Math.round(window.scrollY || 0), first: firstSec(view()) };""")
s = s.replace("  window.CHAPTER_NAV = { bind: bind, arm: arm,", "  window.CHAPTER_NAV = { bind: bind,")
open(fn, 'w', encoding='utf-8').write(s)
print('chapter-nav 改写，长度', len(s))
