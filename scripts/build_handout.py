#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""讲义正文重建：docx → `handouts/<日期>/*.md`，再把 markdown 灌进 `dic.db` 当缓存。

为什么要有这个脚本
------------------
`dic.db` 被 `.gitignore` 排除（它是**记录层**：三台机器各有一份，靠共享目录拷）。
如果把讲义正文只存在库里，那么**换一台机器 clone 下来，讲义页就是空的** ——
而讲义恰恰是全班都要看的那份内容。所以正文的真源必须是仓库里的一个文件：

    handouts/<日期>/<讲义名>.md      ← 真源（手写层之上、可进 Git）
    dic.db 的 handout 表             ← 缓存，本脚本按 markdown 覆盖它

跑完这个脚本，`handouts/*.md` 与网页上看到的是同一份东西；库里删了也能一条命令重建。

为什么不手工复制粘贴那段 markdown
--------------------------------
讲义 658 段 / 346 个公式 / 41 处插图，手工贴必然漏东西，而且**下次老师改了讲义就没人敢动**。
转换走 `app/docx_ingest.docx_to_markdown()` —— 与老师从讲课台导入时**完全同一条代码路径**，
所以「手工重建」与「网页导入」的结果逐字节一致。

用法
----
    .venv/Scripts/python.exe scripts/build_handout.py            # 用 docx 默认路径重建
    .venv/Scripts/python.exe scripts/build_handout.py --docx <路径> --date 2026-10-07
    .venv/Scripts/python.exe scripts/build_handout.py --dry-run  # 只报告，不写文件

退出码：0 成功 / 1 失败（源文件缺失、解析不出标题、写盘失败）。
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

import db          # noqa: E402
import docx_ingest  # noqa: E402

# 默认源：**必须是没有 `(1)` 的那一份**（另一份的图与图注对不上，见 extract_figures.py）
DEFAULT_DOCX = r"D:\1119106656\文件\机器视觉-讲义01-重排版-加图注-代码对照版.docx"
DEFAULT_DATE = "2026-10-07"
OUT_NAME = "机器视觉-讲义01.md"
HANDOUT_ID = "ho-0001"          # 章节一（学生 A）的唯一一份讲义
PART = "A"
CHAPTER_TITLE = "章节一 · 立体视觉标定与三维重建"

# 正文里必须存在的四个讲义章标题（少一个就说明源文件选错了 / 内容被裁了）
EXPECT_CHAPTERS = ("第1章 相机与图像基础", "第2章 单目相机成像模型",
                   "第3章 单目标定方法", "第4章 双目立体视觉")


def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def frontmatter(meta: dict) -> str:
    """极简 frontmatter：`---` 之间一行一个 `key: value`。

    不用 YAML —— 项目**不允许引新依赖**（换台机器 clone 下来要能直接跑，
    而 `wheels/` 里没有 PyYAML 轮子）。

    读这份 frontmatter 的有三处，格式就这一种：
      · `app/server.py` 的 `_parse_frontmatter()` —— 启动期把 md 灌进 handout 表
      · `scripts/build_handout_content.py` 的 `strip_tags()` —— 装配讲义目录树
      · `scripts/check_content.py` —— 格式闸，解析失败会**大声报错**而不是静默返回空
    """
    lines = ["---"]
    for k, v in meta.items():
        lines.append(f"{k}: {v}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def body_stats(md: str) -> dict:
    """零丢失对账用的计数：非空行数 / 标题数 / 插图数 / 公式数。"""
    lines = md.split("\n")
    nonempty = [ln for ln in lines if ln.strip()]
    return {
        "lines": len(lines),
        "nonempty": len(nonempty),
        "headings": sum(1 for ln in lines if re.match(r"^#{2,6}\s", ln)),
        "images": len(re.findall(r"!\[[^\]]*\]\([^)]*\)", md)),
        "math": len(re.findall(r"\$\$[^$]+\$\$|\$[^$\n]+\$", md)),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="讲义正文重建（docx → handouts/*.md → dic.db）")
    ap.add_argument("--docx", default=DEFAULT_DOCX, help="讲义 docx 路径")
    ap.add_argument("--date", default=DEFAULT_DATE, help="落盘日期目录名，如 2026-10-07")
    ap.add_argument("--dry-run", action="store_true", help="只报告，不写文件也不碰库")
    args = ap.parse_args()

    if not os.path.isfile(args.docx):
        print(f"[x] 找不到讲义源文件：{args.docx}")
        print("    这份 docx 不在仓库里（6 MB 二进制，.gitignore 排除），需要手工放到本机。")
        return 1

    out = docx_ingest.docx_to_markdown(args.docx)
    md = out["markdown"]
    st = out["stats"]

    # —— 源文件体检：选错 docx 或内容被裁，必须在写盘前就发现 ——
    missing = [c for c in EXPECT_CHAPTERS if c not in md]
    if missing:
        print(f"[x] 正文里找不到这些章标题：{missing}")
        print("    说明源文件不是完整讲义（常见原因：拿了只含部分章节的版本）。")
        return 1
    if st["images"] != 41:
        print(f"[!] 插图数 {st['images']} != 41 —— 正常讲义有 41 处。")
        print("    若你换了讲义版本，请同步复核 data/figures.json 与 scripts/extract_figures.py。")

    sha = sha256_of(args.docx)
    meta = {
        "title": "机器视觉-讲义01",
        "part": PART,
        "chapter": CHAPTER_TITLE,
        "source": os.path.basename(args.docx),
        "source_sha256": sha,
        "paras": st["paras"],
        "math": st["math"],
        "images": st["images"],
        "generated_at": _dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "generator": "scripts/build_handout.py",
    }
    full = frontmatter(meta) + "\n" + md
    bs = body_stats(md)

    print(f"[解析] 段落 {st['paras']} · 标题 {st['headings']} · 公式 {st['math']} · 插图 {st['images']}")
    print(f"[正文] {bs['lines']} 行（非空 {bs['nonempty']}）· 标题 {bs['headings']} · "
          f"插图 {bs['images']} · 公式 {bs['math']}")
    for k, v in meta.items():
        print(f"       {k}: {v}")

    if args.dry_run:
        print("[dry-run] 没有写任何文件，也没碰 dic.db。")
        return 0

    folder = os.path.join(ROOT, "handouts", args.date)
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, OUT_NAME)
    with open(dest, "w", encoding="utf-8", newline="\n") as f:
        f.write(full)
    rel = os.path.relpath(dest, ROOT).replace("\\", "/")
    print(f"[写出] {rel}（{len(full)} 字符）")

    # —— 灌进 dic.db 当缓存。库里是旧的就更新，没有就插一条 ——
    db.init_db()
    with db.tx() as conn:
        row = conn.execute("SELECT id FROM handout WHERE id=?", (HANDOUT_ID,)).fetchone()
        files = json.dumps([{"name": os.path.basename(args.docx), "rel": rel, "size": os.path.getsize(args.docx)}],
                           ensure_ascii=False)
        if row:
            conn.execute(
                "UPDATE handout SET title=?,part=?,body=?,files=?,updated_at=datetime('now') WHERE id=?",
                (meta["title"], PART, md, files, HANDOUT_ID))
            action = "更新"
        else:
            seq = (conn.execute("SELECT COALESCE(MAX(seq),0)+1 s FROM handout").fetchone()["s"])
            conn.execute(
                "INSERT INTO handout(id,seq,title,part,body,files,author,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,datetime('now'),datetime('now'))",
                (HANDOUT_ID, seq, meta["title"], PART, md, files, "指导教师"))
            action = "新建"
    print(f"[缓存] dic.db handout/{HANDOUT_ID} 已{action}（正文 {len(md)} 字符）")
    print("[ok] 讲义正文重建完成。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
