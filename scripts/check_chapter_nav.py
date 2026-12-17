#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""章节切换硬检查：把 2026-11-28 实测复现的两个真错拦在提交前。

事故 1：route() 默认视图写 '#handout'，自动翻节写 (location.hash || '')。
        用户直接打开根 URL 时页面显示讲义，翻节却判「不在讲义页」永久不翻。
事故 2：自动翻节只挂在 window 的 scroll 事件上。短节没有滚动条、滚到底后停住
        再滚也不产生事件，判定只跑一次就被停留闸挡掉，之后再没人叫醒它。
事故 3：route() 里 `const v` 又被赋值，点 #sub- 锚点必现
        Assignment to constant variable，页面卡在「读取中…」。

这些都是「页面看着正常、核心交互却不动」的静默失效，肉眼点一遍很难发现，
所以用静态结构检查守住，并配真浏览器回归（evidence/复核-final2.json）。
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, 'app', 'static')
JS = os.path.join(STATIC, 'js')
HTML = os.path.join(STATIC, 'index.html')


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def main() -> int:
    bad = []
    app = read(os.path.join(JS, 'app.js'))
    nav = read(os.path.join(JS, 'chapter-nav.js'))
    arch = read(os.path.join(JS, 'archify.js'))
    html = read(HTML)

    # 1) 默认视图只有一处真源，翻节必须走它
    if 'window.currentView = currentView' not in app:
        bad.append('app.js 没有把 currentView 挂到 window —— 翻节模块读不到统一视图名')
    if 'window.currentView' not in nav:
        bad.append('chapter-nav.js 没有走 window.currentView()，会退回各自猜默认值')
    # 只扫代码，注释里记录事故原因不算
    nav_code = re.sub(r'/\*[\s\S]*?\*/', '', nav)
    nav_code = re.sub(r'^\s*//.*$', '', nav_code, flags=re.M)
    if re.search(r"\(location\.hash \|\| ''\)", nav_code):
        bad.append('chapter-nav.js 代码里又出现 (location.hash || \'\')：根 URL 下视图名为空，翻节会永久失效')

    # 2) 换章必须有显式可点入口（2026-11-29 取消自动翻之后，这条就是唯一出口了；
    #    原来的 IntersectionObserver 是给自动翻判边界的，已随自动翻一并删掉）
    if 'hd-prev' not in nav:
        bad.append('chapter-nav.js 缺少节首「上一节」按钮')
    if 'hd-next' not in nav or '下一节：' not in nav:
        bad.append('chapter-nav.js 缺少节尾「下一节」按钮：键盘/触屏用户没有兜底入口')
    if '.hd-end' not in nav:
        bad.append('chapter-nav.js 没有盯节尾 .hd-end：判据会退回猜测页面高度')
    if 'window.toast = toast' not in app:
        bad.append('app.js 没有暴露 toast：翻页后用户看不到任何提示')

    # 2b) 2026-11-29 实测的三条：只下不上、章节点击不跳、翻页慢到像卡住
    hand = read(os.path.join(JS, 'handout.js'))
    if "'hd-prev'" not in nav or '上一节：' not in nav:
        bad.append('chapter-nav.js 缺少节首「上一节」入口：只能往下翻，向上无从下手')
    if 'prev: function' not in hand:
        bad.append('handout.js 没暴露 chapterNav.prev：翻节模块拿不到上一节是谁')
    # 2026-11-29：自动翻章已按用户决策取消，换章只留按钮与目录两个入口。
    # 这里改成守「别再偷偷加回滚轮自动翻」——加回来就会让读到一半的人被翻走。
    if "addEventListener('wheel'" in nav or 'addEventListener("wheel"' in nav:
        bad.append('chapter-nav.js 里又有滚轮监听：章节切换已改为手动点击，滚轮不该翻章')
    if '下一章：' not in nav:
        bad.append('chapter-nav.js 缺少「下一章」按钮：取消自动翻之后跨章只剩目录一个入口')
    chk = hand[hand.find("closest('.hd-ch')"):hand.find("closest('.hd-ch')") + 1200]
    if 'location.hash' not in chk:
        bad.append('handout.js 点章名只展开目录、不跳转 —— 正是「章节切换失效」的原样')

    # 3) route() 不能对 const 变量再赋值
    block = app[app.find('function route()'):app.find('function route()') + 1200]
    decl = re.search(r'\b(const|let)\s+v\s*=\s*raw', block)
    if not decl:
        bad.append('route() 里找不到视图变量声明，路由可能被改坏')
    elif decl.group(1) == 'const':
        # 赋值可能藏在 if 里（if (!VIEWS[v]) v = ...），所以扫声明之后的整段，
        # 不能只按行首匹配 —— 那样真实事故会漏过去（负向验证实测过）。
        rest = block[decl.end():]
        if re.search(r'\bv\s*=[^=]', rest):
            bad.append('route() 里 v 是 const 却又被赋值 —— 点 #sub- 锚点会抛 TypeError')

    # 4) 三个前端模块都要真的被页面加载
    for name in ('handout.js', 'chapter-nav.js', 'archify.js'):
        if name not in html:
            bad.append('index.html 没有引入 %s' % name)

    # 5) D1–D4 已确认删除：这些入口/区块不能复活（用户 2026-11-28 圈定）
    gone = [
        ('data-v="tools"', '侧栏「交付与自检」入口'),
        ('id="v-tools"', '工具页视图'),
        ('id="export-btn"', '顶栏「导出实验」按钮'),
        ('id="import-btn"', '顶栏「导入」按钮'),
        ('id="ov-status"', '「现在什么状态」状态卡墙'),
        ('renderOverviewStatus', '状态卡渲染函数'),
        ('单人使用已删除（决策 D10）', '工具页那句元话语'),
    ]
    for token, label in gone:
        if token in html or token in app or token in nav:
            bad.append('D1–D4 已删除的「%s」又出现了' % label)

    # 6) 交互图资产与链接：断网可用、不能留 404 的相对路径
    figdir = os.path.join(ROOT, 'handouts', '图示')
    want = ['全书知识链-交互版.html', '单目标定五步流程-交互版.html', '单目标定调用链-交互版.html']
    for name in want:
        if not os.path.isfile(os.path.join(figdir, name)):
            bad.append('交互图资产缺失：handouts/图示/%s' % name)
    if 'getAttribute(\'data-src\')' not in arch or 'IntersectionObserver' not in arch:
        bad.append('archify.js 没有按 data-src 懒加载交互图')
    # 2026-12-17：第0章「使用说明与阅读准备」已删（迭代40），交互图占位的检查对象
    # 换成同样带 data-src 的代码卷 100 与第3章。
    for f in ('100-代码-本软件算法.html', '03-单目标定方法.html'):
        if 'data-src="/handouts/' not in read(os.path.join(ROOT, 'content', '讲义', f)):
            bad.append('%s 的交互图占位没有 data-src=/handouts/...' % f)
    for f in ('100-代码-本软件算法.html', '03-单目标定方法.html'):
        t = read(os.path.join(ROOT, 'content', '讲义', f))
        if 'href="图示/' in t:
            bad.append('%s 还留着 图示/ 相对死链（实测 404）' % f)

    if bad:
        print('[章节导航自检] %d 处问题：' % len(bad))
        for p in bad:
            print('  - ' + p)
        return 1
    print('[章节导航自检] 默认视图单一真源 / 节尾观察 + 显式按钮 / toast / 交互图资产与链接 全部在位')
    return 0


if __name__ == '__main__':
    sys.exit(main())
