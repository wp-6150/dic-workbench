"""F1 输入装配与同步校验。

权威来源只有 manifest.jsonl：文件名、配对、时间戳、哈希一律以它为准，
不按目录列表排序去猜配对（需求 §1.1）。

本模块只做结构与事实校验，不值得中断的问题一律收集成 issue 交给报告，
中断类问题抛 InputError（需求 §5「几何类的错误中断，质量类的问题标记」）。
"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .errors import InputError
from .imageio import sha256_file

SIDES = ("L", "R")


@dataclass
class SideRec:
    side: str
    rel_file: str
    abs_path: Path
    exists: bool
    file_size: int
    sha256: str
    width: int
    height: int
    sha_ok: bool = True
    sha_actual: str = ""


@dataclass
class PairFrame:
    pair_seq: int
    t_mono_ns: int
    t_wall_ns: int
    sync_delta_ms: float
    sides: dict = field(default_factory=dict)   # "L"/"R" -> SideRec
    dropped: bool = False

    def side(self, side):
        return self.sides.get(side)

    @property
    def both_present(self):
        return all(s in self.sides and self.sides[s].exists for s in SIDES)


@dataclass
class Inventory:
    run_dir: Path
    session_id: str
    pairs: list
    expected_pairs: int
    missing_seqs: list
    hash_mismatches: list
    trigger_mismatches: list
    size_mismatches: list
    missing_sides: list
    extra_files: list
    session: dict
    manifest_sha256: str
    manifest_count: int
    width: int
    height: int
    notes: list

    @property
    def actual_pairs(self):
        return len(self.pairs)

    @property
    def time_span_s(self):
        if not self.pairs:
            return 0.0
        return (self.pairs[-1].t_mono_ns - self.pairs[0].t_mono_ns) / 1e9


def _load_jsonl(path):
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise InputError(
                    f"manifest.jsonl 第 {lineno} 行不是合法 JSON",
                    hint=f"修复该行：{exc.msg}",
                    details=[str(path)],
                )
    return rows


def _read_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _sync_delta_ms(recs):
    """这一对左右两张照片的同步差（ms）。

    采集程序把 sync_delta_ms = 同一次触发里左右 grab() 返回时刻的极差写进同一对的两行（左右同值），
    直接读它。t_trigger_mono_ns 是触发那一刻同一个变量写给两行的（左右必然相等），
    拿它的差当同步差会恒为 0 —— SYNC_BAD 永远判不出来。
    旧 manifest 没写 sync_delta_ms 时，退回用两路 t_grab_done_mono_ns 的极差（定义相同）。
    """
    for side in SIDES:
        rec = recs.get(side)
        if rec is not None and rec.get("sync_delta_ms") is not None:
            return float(rec["sync_delta_ms"])
    gl = (recs.get("L") or {}).get("t_grab_done_mono_ns")
    gr = (recs.get("R") or {}).get("t_grab_done_mono_ns")
    if gl is not None and gr is not None:
        return abs(int(gl) - int(gr)) / 1e6
    return 0.0


def load_inventory(run_dir, cfg):
    run_dir = Path(run_dir).resolve()
    io_cfg = cfg["io"]

    if not run_dir.is_dir():
        raise InputError(f"run 目录不存在：{run_dir}",
                         hint="--run 指向的应是含 manifest.jsonl 与 raw/ 的那一层目录")
    manifest_path = run_dir / io_cfg["manifest_name"]
    if not manifest_path.is_file():
        raise InputError(f"缺少 manifest：{manifest_path}",
                         hint="确认 --run 指向 run 目录本身，而不是它的上一级或 raw/ 子目录")

    rows = _load_jsonl(manifest_path)
    if not rows:
        raise InputError(f"manifest 为空：{manifest_path}",
                         hint="该 run 没有任何采集记录，换一个 run 目录")

    session_path = run_dir / io_cfg["session_name"]
    session = _read_json(session_path) if session_path.is_file() else {}

    notes = []
    if not session:
        notes.append("session.json 缺失，会话级信息（时钟漂移、启动校验）无法记录")

    # ---- 按 pair_seq 归并 ----
    by_seq = {}
    for r in rows:
        seq = r.get("pair_seq")
        side = r.get("side")
        if seq is None or side is None:
            raise InputError("manifest 记录缺少 pair_seq 或 side 字段",
                             hint="该 run 的 manifest 与 schema 1.1 不符，请用配套采集程序重采",
                             details=[json.dumps(r, ensure_ascii=False)[:200]])
        if side not in SIDES:
            raise InputError(f"manifest 出现未知 side：{side!r}",
                             hint="side 只能是 L 或 R")
        by_seq.setdefault(int(seq), {})[side] = r

    if not by_seq:
        raise InputError("manifest 中没有任何可用记录", hint="换一个 run 目录")

    expected = max(by_seq)
    missing_seqs = [s for s in range(1, expected + 1) if s not in by_seq]

    # ---- 逐对构造，做存在性/尺寸/哈希校验 ----
    hash_mismatches, size_mismatches, missing_sides, trigger_mismatches = [], [], [], []
    pairs = []
    wh_seen = set()

    for seq in sorted(by_seq):
        recs = by_seq[seq]
        sides = {}
        for side in SIDES:
            rec = recs.get(side)
            if rec is None:
                missing_sides.append({"pair_seq": seq, "side": side, "reason": "manifest 无该侧记录"})
                continue
            rel = rec.get("file") or ""
            if not rel:
                raise InputError(f"manifest 记录缺少 file 字段：pair_seq={seq} side={side}",
                                 hint="用配套采集程序重采，或手工补 file 字段")
            abs_path = run_dir / rel
            exists = abs_path.is_file()
            fsize = abs_path.stat().st_size if exists else -1
            if not exists:
                missing_sides.append({"pair_seq": seq, "side": side, "reason": "文件不存在", "path": str(abs_path)})
            if exists and int(rec.get("file_size", fsize)) != fsize:
                size_mismatches.append({"path": str(abs_path), "manifest": rec.get("file_size"), "actual": fsize})

            sha_expected = str(rec.get("sha256") or "").lower()
            sha_actual = ""
            sha_ok = True
            if exists and sha_expected and bool(io_cfg["verify_sha256"]):
                sha_actual = sha256_file(abs_path)
                sha_ok = (sha_actual == sha_expected)
                if not sha_ok:
                    hash_mismatches.append({
                        "path": str(abs_path),
                        "manifest": sha_expected,
                        "actual": sha_actual,
                    })

            width = int(rec.get("width") or 0)
            height = int(rec.get("height") or 0)
            if width and height:
                wh_seen.add((width, height))

            sides[side] = SideRec(
                side=side, rel_file=rel, abs_path=abs_path, exists=exists,
                file_size=fsize, sha256=sha_expected, width=width, height=height,
                sha_ok=sha_ok, sha_actual=sha_actual,
            )

        if "L" not in sides:
            notes.append(f"pair_seq={seq} 缺左图，整对跳过")
            continue

        t_l = int(recs["L"].get("t_trigger_mono_ns") or 0)
        t_r = int(recs["R"].get("t_trigger_mono_ns") or 0) if "R" in recs else None
        dt_ms = _sync_delta_ms(recs)
        if t_r is None:
            t_mono = t_l
            missing_sides.append({"pair_seq": seq, "side": "R", "reason": "缺少右图触发时间"})
        else:
            t_mono = min(t_l, t_r)
            if (t_l - t_r) != 0:
                trigger_mismatches.append({"pair_seq": seq, "delta_ns": t_l - t_r,
                                           "delta_ms": (t_l - t_r) / 1e6})

        pairs.append(PairFrame(
            pair_seq=seq,
            t_mono_ns=t_mono,
            t_wall_ns=int(recs["L"].get("t_wall_ns") or 0),
            sync_delta_ms=dt_ms,
            sides=sides,
            dropped=bool(recs["L"].get("dropped", False)) or bool(recs.get("R", {}).get("dropped", False)),
        ))

    if not pairs:
        raise InputError("没有一对完整的左右记录可供处理",
                         hint="该 run 只有单侧图像；先用采集台补齐右路，或换一个 run")

    pairs.sort(key=lambda p: p.pair_seq)

    # ---- 时间戳单调性（重复或倒序即中断，轨迹横轴不可信）----
    tol = int(cfg["sync"]["trigger_tolerance_ns"])
    for i in range(1, len(pairs)):
        prev, cur = pairs[i - 1], pairs[i]
        if cur.t_mono_ns < prev.t_mono_ns - tol:
            raise InputError(
                f"t_trigger_mono_ns 出现倒序：pair_seq {prev.pair_seq}({prev.t_mono_ns}) → {cur.pair_seq}({cur.t_mono_ns})",
                hint="时间轴不可信，轨迹无法生成；检查采集机时钟源或 manifest 是否被手工改过",
            )
        if abs(cur.t_mono_ns - prev.t_mono_ns) <= tol:
            raise InputError(
                f"t_trigger_mono_ns 出现重复：pair_seq {prev.pair_seq} 与 {cur.pair_seq} 同为 {cur.t_mono_ns}",
                hint="重复时间戳会让轨迹横轴失真；检查采集程序是否复用了同一触发时刻",
            )

    if len(wh_seen) > 1:
        raise InputError("同一 run 内分辨率不一致：" + ", ".join(f"{w}x{h}" for w, h in sorted(wh_seen)),
                         hint="混入了不同分辨率的数据；分开跑，或重采该 run")

    width, height = next(iter(wh_seen)) if wh_seen else (0, 0)

    extra = _find_extra_files(run_dir, pairs, cfg)
    if extra:
        notes.append(f"raw/ 下有 {len(extra)} 个文件未被 manifest 登记（已忽略）")

    return Inventory(
        run_dir=run_dir,
        session_id=str(session.get("session_id") or run_dir.name),
        pairs=pairs,
        expected_pairs=expected,
        missing_seqs=missing_seqs,
        hash_mismatches=hash_mismatches,
        trigger_mismatches=trigger_mismatches,
        size_mismatches=size_mismatches,
        missing_sides=missing_sides,
        extra_files=extra,
        session=session,
        manifest_sha256=sha256_file(manifest_path),
        manifest_count=len(rows),
        width=width,
        height=height,
        notes=notes,
    )


def _find_extra_files(run_dir, pairs, cfg):
    """只读扫描：哪些图像文件没被 manifest 引用。不做任何删除或移动。"""
    io_cfg = cfg["io"]
    referenced = set()
    for p in pairs:
        for s in p.sides.values():
            referenced.add(os.path.normcase(str(s.abs_path.resolve())))
    extra = []
    for sub in (io_cfg["left_dir"], io_cfg["right_dir"]):
        d = run_dir / sub
        if not d.is_dir():
            continue
        for f in sorted(d.iterdir()):
            if not f.is_file():
                continue
            if os.path.normcase(str(f.resolve())) not in referenced:
                extra.append(str(f.relative_to(run_dir)))
    return extra


def enforce_fatal(inv):
    """把 F1 收集到的致命问题一次性抛出，附完整清单（需求 F1 要求列出哪些不符）。"""
    if inv.hash_mismatches:
        details = [f"{m['path']}：manifest={m['manifest'][:16]}… actual={m['actual'][:16]}…"
                   for m in inv.hash_mismatches]
        raise InputError(
            f"{len(inv.hash_mismatches)} 个文件的 sha256 与 manifest 不符",
            hint="说明文件被改动或拷贝出错；从备份恢复原文件后重跑，不要改 manifest",
            details=details,
        )
    if inv.size_mismatches:
        details = [f"{m['path']}：manifest={m['manifest']} actual={m['actual']} 字节" for m in inv.size_mismatches]
        raise InputError(f"{len(inv.size_mismatches)} 个文件大小与 manifest 不符",
                         hint="文件可能被截断；从备份恢复后重跑",
                         details=details)
