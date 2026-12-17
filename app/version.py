# -*- coding: utf-8 -*-
"""程序版本号 —— 「检测更新」拿它跟仓库里的版本清单比对。

**发新版时只改下面这一行**（APP_VERSION）；打包日期由 打包/build_exe.py 写进
app/_build_stamp.py，不要手改，改了就骗人。

版本清单放在一个**公开**的 GitHub 仓库里（同学那台电脑匿名就能读）：
    https://raw.githubusercontent.com/<仓库>/main/version.json
GitHub 在国内时通时不通，所以清单地址是**一串**，按顺序试，第一个通的就用。
换仓库不用重新打包：在 exe 旁边放一个 data/update.json，写 {"repo": "账号/仓库名"}。
"""
from __future__ import annotations

import json
import os

import paths

APP_VERSION = "1.3.0"

DEFAULT_REPO = "wp-6150/dic-workbench"   # 公开仓库：同学那台电脑匿名就能读

# 同一个清单的三个入口，按「快 → 慢 → 镜像」排：raw 直连最快，镜像兜住被墙的情况。
_URLS = (
    "https://raw.githubusercontent.com/{repo}/main/version.json",
    "https://gh-proxy.com/https://raw.githubusercontent.com/{repo}/main/version.json",
    "https://cdn.jsdelivr.net/gh/{repo}@main/version.json",
)

# 新版 exe 下载镜像：同一个 GitHub Releases 地址前拼这些前缀就走进国内中转；
# 按实测可用性与速度排序，镜像全失败时再回源 GitHub 直连。
_DOWNLOAD_MIRRORS = (
    "https://gp.871201.xyz/",
    "https://github.tianrld.top/",
    "https://gh.acmsz.top/",
    "https://gh.catmak.name/",
    "https://github.tbap.top/",
    "https://proxy.baguoyuyan.com/",
    "https://ghproxy.monkeyray.net/",
    "https://gh-proxy.org/",
    "https://gh-proxy.com/",
)


def build_date() -> str:
    """打包日期：打包脚本生成的 _build_stamp.py 里有；源码形态则明说没打包。"""
    try:
        from _build_stamp import BUILD_DATE  # noqa: F401  （生成物，可能不存在）
        return str(BUILD_DATE)
    except Exception:
        return "源码运行（不是 exe）"


def repo_name() -> str:
    """账号/仓库名。data/update.json 里有就用它 —— 换仓库不必重新打包。"""
    path = os.path.join(paths.DATA, "update.json")
    try:
        with open(path, encoding="utf-8") as f:
            repo = str((json.load(f) or {}).get("repo") or "").strip()
        if repo:
            return repo
    except FileNotFoundError:
        pass
    except Exception as e:
        print("[更新] data/update.json 读不出来，改用默认仓库：%s" % e)
    return DEFAULT_REPO


def manifest_urls() -> list:
    """按顺序要试的清单地址。环境变量 DIC_UPDATE_MANIFEST 可整串覆盖（自检脚本用）。"""
    override = os.environ.get("DIC_UPDATE_MANIFEST")
    if override:
        return [u.strip() for u in override.split("|") if u.strip()]
    repo = repo_name()
    return [u.format(repo=repo) for u in _URLS]


def download_mirrors() -> list:
    """镜像前缀列表。环境变量 DIC_UPDATE_MIRRORS 可整串覆盖（自检脚本用）。"""
    override = os.environ.get("DIC_UPDATE_MIRRORS")
    if override:
        raw = [p.strip() for p in override.split("|") if p.strip()]
    else:
        raw = list(_DOWNLOAD_MIRRORS)
    return [p if p.endswith("/") else p + "/" for p in raw]


def download_urls(url: str) -> list:
    """新版 exe 的候选下载地址：清单里写的是镜像就先用它，再换别的镜像，最后回源 GitHub。

    非 GitHub 地址（自检用的本机假仓库）不套镜像，原样返回。
    """
    url = str(url or "").strip()
    if not url:
        return []
    at = url.find("https://github.com/")
    if at < 0:
        at = url.find("http://github.com/")
    if at < 0:
        return [url]
    origin = url[at:]
    out = []
    if url != origin and url not in out:
        out.append(url)                 # 清单里已经是镜像：优先用它
    for prefix in download_mirrors():
        u = prefix + origin
        if u not in out:
            out.append(u)
    if origin not in out:
        out.append(origin)              # 最后的兜底：GitHub 直连
    return out


def as_tuple(v: str) -> tuple:
    """"1.2.3" → (1, 2, 3)："v" 前缀、多余后缀都不算错，比不出来就当 0。"""
    parts = []
    for seg in str(v or "").strip().lstrip("vV").split(".")[:3]:
        digits = "".join(c for c in seg if c.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer(remote: str, local: str) -> bool:
    return as_tuple(remote) > as_tuple(local)
