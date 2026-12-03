#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""布局回归 · 判定（把测量到的几何折成 PASS/FAIL，阈值都在这一个文件里）。

三族判定：高度断点与公式几何（evaluate）、改前/改后对照用的差值摘要
（frac_summary / nav_bad / guide_bad）、P2-4 内容列对齐（evaluate_p2_4），
外加不启动浏览器的静态样式契约（style_contract）。
"""
from __future__ import annotations

import os
import re

# ------------------------------------------------------------------ 判定
def evaluate(meas: dict, frac_tol: float) -> tuple[list, dict]:
    """返回 (断言列表, 汇总)。断言 = (视口, 项目, 是否通过, 细节)。"""
    checks = []
    summary = {"navBad": {}, "fracMax": 0.0, "fracBad": [], "docOverBad": []}
    for label, m in meas["viewports"].items():
        if not isinstance(m, dict) or "error" in m:
            checks.append((label, "测量", False, str(m)))
            continue
        vw, vh = m["vw"], m["vh"]

        over = m["docOver"]
        ok = over <= 0
        checks.append((label, f"横向不溢出 (docOver={over})", ok, ""))
        if not ok:
            summary["docOverBad"].append(label)

        # 侧栏只在宽屏（>880px）是竖排；≤880 变顶排、≤700 变抽屉，命中测试口径不同
        if vw > 880 and m.get("nav"):
            nv = m["nav"]
            over = nv["scrollHeight"] - nv["clientHeight"]
            if over > 1:
                checks.append((label, f"侧栏内容 {nv['scrollHeight']}px 超出 {nv['clientHeight']}px 时可滚 "
                                      f"(overflow-y={nv['overflowY']})", bool(nv["scrollable"]), "溢出却不可滚"))
                if not nv["scrollable"]:
                    summary["navBad"][label] = ["<不可滚>"]
        if vw > 880 and m.get("navItems"):
            bad = [it for it in m["navItems"] if not (it["inView"] and it["hitSelf"])]
            checks.append((label, f"侧栏 {len(m['navItems'])} 项逐项滚进视野后可达", not bad,
                           "; ".join(f"{b['key']}(inView={b['inView']},hit={b['hitSelf']})" for b in bad)))
            if bad:
                summary["navBad"][label] = [b["key"] for b in bad]

        for fr in m.get("fracs", []):
            if not fr.get("hasText") or fr.get("delta") is None:
                continue
            summary["fracMax"] = max(summary["fracMax"], fr["delta"])
            if fr["delta"] > frac_tol:
                summary["fracBad"].append((label, fr))
    if summary["fracBad"]:
        for label, fr in summary["fracBad"]:
            checks.append((label, f"分式中心偏移 (wrap{fr['wrap']}#{fr['idx']} Δ={fr['delta']}px)", False,
                           f"frac cy={fr['fcy']} vs text cy={fr['tcy']}，阈值 {frac_tol}"))
    else:
        checks.append(("全局", f"分式中心偏移 ≤ {frac_tol}px（最大 {summary['fracMax']}px）", True, ""))
    return checks, summary


def frac_summary(meas: dict) -> dict:
    mx, cnt = 0.0, 0
    for m in meas["viewports"].values():
        if not isinstance(m, dict) or "error" in m:
            continue
        for fr in m.get("fracs", []):
            if fr.get("delta") is None:
                continue
            cnt += 1
            mx = max(mx, fr["delta"])
    return {"max": mx, "n": cnt}


def nav_bad(meas: dict) -> dict:
    out = {}
    for label, m in meas["viewports"].items():
        if not isinstance(m, dict) or "error" in m or not m.get("navItems"):
            continue
        bad = [it["key"] for it in m["navItems"] if not (it["inView"] and it["hitSelf"])]
        out[label] = len(bad)
    return out


# 静态样式契约：这几条属性的取值**必须**来自 token，不允许出现裸长度/时长。
# 白名单式的登记，不是"所有数字都要变成变量" —— 唯一来源指的是设计决定只有一个出处。
# 豁免（在 spec 里显式列出，不靠"看不出来就不报"）：
#   - 画布高度 .anim-cv / 灯箱与图片固有尺寸 .figthumb,.doc-pdf,#lb-img,.lb-arrow
#   - `1px solid var(--line)` 这类描边：值域由 --bw-* 管，属免检形态
#   - `em` 相对字号（公式上下标 .fx-wrap sub/sup 等）：相对量本身就是正确写法
#   - vh/vw 视口单位、`min(var(--x), Nvw)` 这类视口驱动几何


def _css_layer_files(root: str) -> list:
    """components 层要扫的文件清单。

    components.css 2026-12-02 按 20 KB 上限拆成 components.css / components-guide.css /
    components-panels.css 三片；规则原本只读第一片，等于把覆盖面砍掉三分之二。
    这里改成「同族文件全收」，将来再加片自动纳入，不用再改这行。
    """
    css_dir = os.path.join(root, "app", "static", "css")
    names = sorted(n for n in os.listdir(css_dir)
                   if n.startswith("components") and n.endswith(".css"))
    return ["app/static/css/" + n for n in names] + ["app/static/css/theme.css"]


def style_contract(root: str) -> tuple:
    """读样式表文本，找登记属性里的裸长度/时长。不启动浏览器。

    这是「进程外复核」：断言读的是最终样式表，不是生成它的规则，
    所以它能看到"某次改动绕过了 token 直接写了个 132px"这件事。
    """
    # 登记：这些属性出现裸值就是违反契约
    REGISTERED = {
        "height", "min-height", "max-height", "width", "min-width", "max-width",
        "padding", "padding-top", "padding-right", "padding-bottom", "padding-left",
        "padding-inline", "padding-inline-start", "padding-inline-end",
        "margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
        "margin-inline", "margin-inline-start", "margin-inline-end",
        "gap", "row-gap", "column-gap", "border-radius",
        "font-size", "letter-spacing",
        "transition", "transition-duration",
        "grid-template-columns", "grid-auto-columns", "flex-basis", "text-indent",
    }
    # 豁免选择器：内容驱动的几何，不是设计数值
    EXEMPT_SELECTORS = (
        ".anim-", "::-webkit-slider-thumb", "::-moz-range-thumb",
        ".figthumb", ".figgrid", ".figbox", ".figstrip", ".doc-pdf", ".doc-img",
        ".lb-", "#lb-", ".md-img", ".nav-scrim", ".skill-",
    )
    BARE = re.compile(r"(?<![\w.\-#])(\d*\.?\d+)(px|rem|ch|s|ms|em|vw|vh)\b")
    # 免检形态：1px/2px/3px 描边（值本身来自 --bw-*）、em 相对字号、视口单位
    BORDER_OK = re.compile(r"^[1-3]px$")
    # 免检值形态 —— spec 里显式登记的四类，不靠"看不出来就不报"：
    #   ① 1px/2px/3px 描边     → BORDER_OK，值域由 --bw-* 管
    #   ② em 相对字号          → 公式渲染器内部（.fx-wrap 的 sub/sup/.rad/.op/.lims/.hat）
    #                            必须相对父级字号，写成绝对 px 反而会在不同字阶下失调
    #   ③ vh/vw 视口单位       → 视口驱动几何（.shell 撑满一屏、.lightbox 留边）
    #   ④ min(var(--x), Nvw)   → 上界由 token 给，只有视口那一侧是相对的（抽屉宽度）
    EXEMPT_FORMS = (
        (re.compile(r"^\d*\.?\d+em$"), "em 相对字号"),
        (re.compile(r"^\d*\.?\d+v[hw]$"), "vh/vw 视口单位"),
    )

    def exempt_form(v: str):
        for rx, why in EXEMPT_FORMS:
            if rx.match(v):
                return why
        return ""

    out = []
    for rel in _css_layer_files(root):
        path = os.path.join(root, rel)
        if not os.path.isfile(path):
            continue
        raw = open(path, encoding="utf-8").read()
        # 注释换等长空格：保住行号，又不让注释里的数值被扫到
        text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), raw, flags=re.S)
        # 逐条声明地走：切出选择器块 → 切声明 → 只看登记属性
        lineno = 1
        sel = ""
        buf = ""
        in_media = 0
        for ch in text:
            if ch == "\n":
                lineno += 1
            if ch == "{":
                sel = buf.strip()
                buf = ""
                if sel.startswith("@media"):
                    in_media += 1
                continue
            if ch == "}":
                buf = ""
                if in_media:
                    in_media -= 1
                continue
            if ch == ";":
                decl = buf.strip()
                buf = ""
                if ":" not in decl:
                    continue
                prop, _, val = decl.partition(":")
                prop = prop.strip().lower()
                if prop not in REGISTERED:
                    continue
                if any(x in sel for x in EXEMPT_SELECTORS):
                    continue
                # 去掉变量调用后再找裸值
                stripped = re.sub(r"var\([^()]*\)", "", val)
                hits = [h.group(0) for h in BARE.finditer(stripped)]
                hits = [h for h in hits if not BORDER_OK.match(h) and not exempt_form(h)]
                if hits:
                    out.append({
                        "file": rel, "line": lineno, "sel": sel[-60:],
                        "prop": prop, "value": val.strip()[:60], "bare": hits,
                    })
                continue
            buf += ch

    # 裸色值：token 层之外的组件/主题层不许出现 #hex 与 rgba()
    color_hits = []
    for rel in _css_layer_files(root):
        path = os.path.join(root, rel)
        if not os.path.isfile(path):
            continue
        raw = open(path, encoding="utf-8").read()
        text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), raw, flags=re.S)
        for m in re.finditer(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", text):
            color_hits.append({"file": rel, "line": text[:m.start()].count("\n") + 1, "hit": m.group(0)})
    return out, color_hits


def guide_bad(meas: dict) -> dict:
    """给差异表用：每个视口的内容列右边缘差。"""
    out = {}
    for label, m in meas["viewports"].items():
        if not isinstance(m, dict) or "error" in m:
            continue
        c = m.get("col") or {}
        t, b = c.get("top"), c.get("body")
        if not t or not b:
            continue
        out[label] = max(abs(t["left"] - b["left"]), abs(t["right"] - b["right"]))
    return out


def evaluate_p2_4(meas: dict, tol: float = 1.0) -> tuple[list, dict]:
    """断言 = (视口, 项目, 是否通过, 细节)。四组：内容列 / 右轨 / 分段控件 / 页头。"""
    checks = []
    summary = {"colBad": {}, "tailBad": {}, "segBad": [], "headBad": {}, "colMax": 0.0}
    for label, m in meas["viewports"].items():
        if not isinstance(m, dict) or "error" in m:
            checks.append((label, "P2-4 测量", False, str(m)))
            continue

        # (1) 内容列：顶栏内容盒与正文内容盒的左右边缘都该在同一条线上
        c = m.get("col") or {}
        t, b = c.get("top"), c.get("body")
        if not t or not b:
            checks.append((label, "内容列：找得到顶栏 / 正文", False, "缺 .top > .col 或 .body"))
        else:
            dl = round(abs(t["left"] - b["left"]), 1)
            dr = round(abs(t["right"] - b["right"]), 1)
            worst = max(dl, dr)
            summary["colMax"] = max(summary["colMax"], worst)
            ok = worst <= tol
            checks.append((label,
                           f"内容列边线：顶栏 vs 正文 左差 {dl}px 右差 {dr}px（容差 {tol}px）",
                           ok,
                           f"顶栏 l={t['left']} r={t['right']} / 正文 l={b['left']} r={b['right']}"))
            if not ok:
                summary["colBad"][label] = worst

        # (2) 右轨：所有行型的尾巴右边缘落在同一条竖线上
        tails = m.get("tails") or []
        if tails:
            rights = [x["tailRight"] for x in tails]
            spread = round(max(rights) - min(rights), 1)
            ok = spread <= tol
            checks.append((label, f"右轨尾巴列右边缘一致（{len(tails)} 行，散布 {spread}px）", ok,
                           "; ".join(f"{x['kind']}:{x['tailRight']}" for x in tails[:6])))
            if not ok:
                summary["tailBad"][label] = spread
            # 徽章右对齐到固定尾巴列：同一行型里，**自右往左第 N 个**徽章的右边缘必须固定。
            # 不能拿一行内部「左徽章 vs 右徽章」比 —— 并排两个徽章的右边缘天然不同，
            # 那条断言永远红。真正的不变量是「右端被钉住、徽章变宽只往左长」。
            groups = {}
            for x in tails:
                for i, br in enumerate(reversed(x["badgeRights"])):
                    groups.setdefault((x["kind"], i), []).append(br)
            for (kind, idx), vals in sorted(groups.items()):
                if len(vals) < 2:
                    continue
                gspread = round(max(vals) - min(vals), 1)
                if gspread > tol:
                    checks.append((label, f"右轨：{kind} 行自右第 {idx + 1} 个徽章右边缘散布 {gspread}px",
                                   False, f"{len(vals)} 行 → {sorted(set(vals))}"))
                else:
                    checks.append((label, f"右轨：{kind} 行自右第 {idx + 1} 个徽章右边缘钉住"
                                          f"（{len(vals)} 行，散布 {gspread}px）", True, ""))
        else:
            checks.append((label, "右轨：找得到尾巴列 .g-tail", False, "0 行（页面没渲染出来？）"))

        # (3) 分段控件：缝必须为 0，选中前后段宽不许变
        segs = m.get("seg") or []
        if segs:
            worst_gap = max((max(s["gaps"]) if s["gaps"] else 0) for s in segs)
            worst_w = max(s["widthDelta"] for s in segs)
            ok = worst_gap <= 0.5 and worst_w <= 0.5
            checks.append((label,
                           f"阅读状态尺子：{len(segs)} 组，最大段间缝 {worst_gap}px、选中前后段宽最大变化 {worst_w}px",
                           ok, str([s["gaps"] for s in segs[:3]])))
            if not ok:
                summary["segBad"].append((label, worst_gap, worst_w))
        else:
            checks.append((label, "分段控件：找得到 .gstat", False, "0 组"))

        # (4) 页头：入口标记底边 == 章节堆叠底边
        # 只在两列的页头成立（>700px）。≤700px 时 .guide-head 变单列，标记压在堆叠**上面**，
        # 底边对齐本来就不该成立 —— 那时标记用自己的 --h-mark-narrow 高度，几何是另一回事。
        h = m.get("head")
        if h:
            if h.get("stacked"):
                checks.append((label, f"页头：单列堆叠（标记 {h['mark']['h']}px 在堆叠上方），"
                                      f"底边对齐不适用", True, ""))
            else:
                dl = h["delta"]
                ok = dl <= tol
                checks.append((label, f"页头：标记底边 vs 章节堆叠底边 差 {dl}px（容差 {tol}px）", ok,
                               f"mark h={h['mark']['h']} stack h={h['stack']['h']}"))
                if not ok:
                    summary["headBad"][label] = dl
    return checks, summary
