# -*- coding: utf-8 -*-
"""生成仓库根目录的 version.json —— 「检测更新」读的就是这份清单。

为什么要脚本生成、而不是手写：版本号只有一个出处（app/version.py），文件大小和校验值
只能从打出来的 exe 上算。手写必然有一天忘记同步，同学点「检测更新」就会看到假版本。

用法（打包之后跑）：
    .venv\Scripts\python.exe 打包\make_version_json.py
    .venv\Scripts\python.exe 打包\make_version_json.py --notes "修了标定页张数不刷新"

做完它打印的那两步（上传 exe 到 Releases、提交 version.json），同学就能点按钮换新版了。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXE = os.path.join(HERE, "dist", "DIC工具.exe")
OUT = os.path.join(ROOT, "version.json")

sys.path.insert(0, os.path.join(ROOT, "app"))
import version  # noqa: E402


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="按当前 exe 生成 version.json")
    ap.add_argument("--notes", default="", help="给同学看的一句话（这次改了什么）")
    ap.add_argument("--download", default="", help="自定义下载地址；默认按 Releases 的规则拼")
    ap.add_argument("--asset-name", default="",
                    help="附件在 Releases 里实际叫的名字（默认用本地文件名）。"
                         "中文名经上传接口会被改成 ASCII，传完看一眼实际叫什么再填这里")
    args = ap.parse_args()

    if not os.path.isfile(EXE):
        print("还没打包：先跑 打包\\build_exe.py，再回来生成清单。")
        return 2
    ver = version.APP_VERSION
    name = os.path.basename(EXE)
    asset = args.asset_name or name
    github = ("https://github.com/%s/releases/download/v%s/%s"
              % (version.repo_name(), ver, quote(asset)))
    url = args.download or version.download_urls(github)[0]
    data = {
        "version": ver,
        "date": version.build_date()[:10] if version.build_date()[:1].isdigit() else "",
        "size": os.path.getsize(EXE),
        "sha256": sha256(EXE),
        "notes": args.notes or ("v%s" % ver),
        "download": url,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("已写入：%s" % OUT)
    print("  版本 %s · %.0f MB · sha256 %s…" % (ver, data["size"] / 1048576, data["sha256"][:12]))
    print("  下载地址（国内镜像优先）%s" % url)
    print("  原始 GitHub 地址 %s" % github)
    print("接着做两步：")
    print("  1  把 %s 传到仓库 Releases 里，Tag 写 v%s" % (name, ver))
    print("     （传完确认附件实际叫什么；中文名会被改成 ASCII，那就用 --asset-name 指回来）")
    print("  2  提交并推送 version.json（同学点「检测更新」就读它）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
