"""配置加载：单一来源 + 快照。

优先级：内置 config/default.json < --config 指定的覆盖文件 < 命令行 --set k=v。
最终生效的完整配置写进输出目录的 config_used.json（需求 §3）。
"""

import copy
import hashlib
import json
from pathlib import Path

from .errors import ConfigError

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config" / "default.json"

REQUIRED_SECTIONS = (
    "io", "sync", "time", "detect", "track", "stereo", "illum", "output", "viz",
)


def _read_json(path):
    p = Path(path)
    if not p.is_file():
        raise ConfigError(f"配置文件不存在：{p}",
                          hint="用 --config 指向一个 JSON 文件，或删掉 --config 使用内置默认配置")
    try:
        with p.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"配置文件不是合法 JSON：{p}",
                          hint=f"第 {exc.lineno} 行第 {exc.colno} 列：{exc.msg}")
    if not isinstance(data, dict):
        raise ConfigError(f"配置文件顶层必须是对象：{p}",
                          hint="把顶层写成 {\"detect\": {...}} 形式")
    return data


def _deep_merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _infer(text):
    low = text.strip().lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("null", "none"):
        return None
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    if low.startswith("[") or low.startswith("{"):
        return json.loads(text)
    return text


def _apply_set(cfg, expr):
    if "=" not in expr:
        raise ConfigError(f"--set 参数格式错误：{expr}",
                          hint="写法：--set detect.threshold_sigma=4.0")
    path, raw = expr.split("=", 1)
    keys = [k for k in path.strip().split(".") if k]
    if not keys:
        raise ConfigError(f"--set 参数缺少键名：{expr}",
                          hint="写法：--set detect.threshold_sigma=4.0")
    node = cfg
    for k in keys[:-1]:
        if k not in node or not isinstance(node[k], dict):
            node[k] = {}
        node = node[k]
    node[keys[-1]] = _infer(raw)


def load_config(config_path=None, set_exprs=None):
    cfg = _read_json(DEFAULT_PATH)
    if config_path:
        cfg = _deep_merge(cfg, _read_json(config_path))
    for expr in (set_exprs or []):
        _apply_set(cfg, expr)

    missing = [s for s in REQUIRED_SECTIONS if s not in cfg]
    if missing:
        raise ConfigError("配置缺少必需小节：" + ", ".join(missing),
                          hint="对照 config/default.json 补齐这些小节")
    return cfg


def get(cfg, dotted, default=None):
    node = cfg
    for k in dotted.split("."):
        if not isinstance(node, dict) or k not in node:
            return default
        node = node[k]
    return node


def canonical_json(cfg):
    """稳定序列化：键排序、UTF-8、无空格差异，用于哈希与 diff。"""
    return json.dumps(cfg, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def config_sha256(cfg):
    return hashlib.sha256(canonical_json(cfg).encode("utf-8")).hexdigest()


def flat_scalars(cfg, prefix=""):
    """把嵌套配置摊平成 {a.b.c: value}，供报告逐条列出阈值出处。"""
    out = {}
    for k in sorted(cfg):
        if k.startswith("_"):
            continue
        v = cfg[k]
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flat_scalars(v, key + "."))
        else:
            out[key] = v
    return out
