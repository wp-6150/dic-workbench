"""标定参数加载与自检（需求 §1.4）。

三种来源：OpenCV FileStorage 的 YAML / XML、numpy 的 .npz。
必备字段：image_width, image_height, K1(3x3), D1(5x1), K2(3x3), D2(5x1), R(3x3), T(3x1)。

两条自检不许静默：
  1. 单位——|T| > 1 判为毫米并换算成米，原始值与判定结果都写进报告。
     基线 90 mm 忘记除 1000，轨迹会整体放大 1000 倍，而所有残差看起来完全正常。
  2. 方向——T 是「相机1→相机2」还是反过来，必须显式给出；程序提供开关并记录实际取值。
"""

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .errors import CalibError

# 字段别名：兼容 MATLAB / OpenCV / 手工 YAML 的常见写法
ALIASES = {
    "image_width": ("image_width", "imageWidth", "width", "img_w", "image_w"),
    "image_height": ("image_height", "imageHeight", "height", "img_h", "image_h"),
    "K1": ("K1", "K_1", "K_left", "K_L", "Kl", "camera1_K", "M1", "K_cam1"),
    "D1": ("D1", "D_1", "D_left", "D_L", "Dl", "dist1", "distCoeffs1", "camera1_D"),
    "K2": ("K2", "K_2", "K_right", "K_R", "Kr", "camera2_K", "M2", "K_cam2"),
    "D2": ("D2", "D_2", "D_right", "D_R", "Dr", "dist2", "distCoeffs2", "camera2_D"),
    "R": ("R", "R12", "R_stereo", "rotation", "Rotation"),
    "T": ("T", "T12", "T_stereo", "translation", "Translation"),
    "rms": ("rms", "RMS", "stereo_rms", "reprojection_rms"),
    "baseline_mm": ("baseline_mm", "baseline", "baseline_mm_nominal"),
    "calib_date": ("calib_date", "date", "created", "calibrated_at"),
    "board": ("board", "target", "board_spec", "pattern"),
    "t_direction": ("T_direction", "t_direction", "T_convention", "t_convention", "direction"),
    "calib_kind": ("calib_kind", "kind", "source_kind"),
}

REQUIRED_FIELDS = ("image_width", "image_height", "K1", "D1", "K2", "D2", "R", "T")
MATRIX_SHAPES = {"K1": (3, 3), "K2": (3, 3), "R": (3, 3)}
VECTOR_LEN = {"T": 3}

DIRECTIONS = ("cam1_to_cam2", "cam2_to_cam1")


@dataclass
class Calib:
    path: Path
    sha256: str
    fmt: str
    image_width: int
    image_height: int
    K1: np.ndarray
    D1: np.ndarray
    K2: np.ndarray
    D2: np.ndarray
    R: np.ndarray
    T: np.ndarray                  # 已按 direction 归一化为「相机1→相机2」，单位米
    T_raw: np.ndarray
    T_direction: str
    T_direction_source: str
    unit_decision: dict
    baseline_m: float
    kind: str
    rms: float = None
    calib_date: str = None
    board: str = None
    baseline_mm_declared: float = None
    fields_found: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    def as_report(self):
        return {
            "path": str(self.path),
            "sha256": self.sha256,
            "format": self.fmt,
            "image_size": [self.image_width, self.image_height],
            "kind": self.kind,
            "T_raw": [float(x) for x in np.ravel(self.T_raw)],
            "T_used_m": [float(x) for x in np.ravel(self.T)],
            "unit_decision": self.unit_decision,
            "T_direction": self.T_direction,
            "T_direction_source": self.T_direction_source,
            "baseline_m": self.baseline_m,
            "baseline_mm_declared": self.baseline_mm_declared,
            "rms": self.rms,
            "calib_date": self.calib_date,
            "board": self.board,
            "fields_found": self.fields_found,
            "warnings": self.warnings,
        }


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _lookup(nodes, key):
    for alias in ALIASES[key]:
        if alias in nodes:
            return alias, nodes[alias]
    return None, None


# ---------------------------------------------------------------- 读取层

def _read_filestorage(path):
    fs = cv2.FileStorage(str(path), cv2.FILE_STORAGE_READ)
    if not fs.isOpened():
        return None
    out = {}
    try:
        root = fs.root()
        for alias in set(sum((list(v) for v in ALIASES.values()), [])):
            node = root.getNode(alias)
            if node is None or node.empty():
                continue
            if node.isString():
                out[alias] = node.string()
            elif node.isInt() or node.isReal():
                out[alias] = node.real()
            elif node.isMap() or node.isSeq():
                mat = node.mat()
                if mat is not None and mat.size:
                    out[alias] = mat
            else:
                continue
    finally:
        fs.release()
    return out


_LINE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*?)\s*$")


def _parse_scalar(text):
    t = text.strip()
    if t.startswith("[") and t.endswith("]"):
        body = t[1:-1].strip()
        if not body:
            return np.zeros((0,), dtype=np.float64)
        rows = []
        depth = 0
        cur = ""
        for ch in body:
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
            if ch == "," and depth == 0:
                rows.append(cur)
                cur = ""
            else:
                cur += ch
        rows.append(cur)
        vals = [_parse_scalar(r) for r in rows if r.strip()]
        if vals and isinstance(vals[0], np.ndarray):
            n = max(v.size for v in vals)
            mat = np.zeros((len(vals), n), dtype=np.float64)
            for i, v in enumerate(vals):
                mat[i, :v.size] = np.ravel(v)
            return mat
        return np.array([float(v) for v in vals], dtype=np.float64)
    try:
        return float(t)
    except ValueError:
        return t.strip('"\'')


def _read_yaml_lite(path):
    """兜底：解析 `key: value` 的扁平 YAML，兼容 opencv-matrix 的分块写法。"""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    out, pending = {}, None
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("%") or s == "---":
            continue
        m = _LINE.match(line)
        if not m:
            continue
        key, val = m.group(1), m.group(2)
        if val.startswith("!!") or val == "":
            pending = key
            continue
        if pending is not None and key in ("rows", "cols", "dt"):
            continue
        if pending is not None and key == "data":
            out[pending] = _parse_scalar(val)
            pending = None
            continue
        out[key] = _parse_scalar(val)
    return out


def _read_npz(path):
    z = np.load(str(path), allow_pickle=False)
    return {k: z[k] for k in z.files}


def load_calib(path, image_width=None, image_height=None, t_direction_cli=None,
               allow_synthetic=False, unit_threshold=1.0):
    p = Path(path).resolve()
    if not p.is_file():
        raise CalibError(
            f"标定文件不存在：{p}",
            hint="先用 MATLAB Camera Calibrator 或 cv2.stereoCalibrate 产出标定文件，再用 --calib 指向它",
            details=["必备字段：" + ", ".join(REQUIRED_FIELDS)],
        )

    suffix = p.suffix.lower()
    if suffix == ".npz":
        nodes, fmt = _read_npz(p), "npz"
    elif suffix in (".yml", ".yaml"):
        nodes = _read_filestorage(p)
        fmt = "yaml"
        if not nodes:
            nodes = _read_yaml_lite(p)
            fmt = "yaml-lite"
    elif suffix == ".xml":
        nodes, fmt = _read_filestorage(p), "xml"
    else:
        raise CalibError(f"不支持的标定文件格式：{p.suffix}",
                         hint="支持 .yml/.yaml（OpenCV FileStorage）、.xml、.npz")

    if not nodes:
        raise CalibError(f"标定文件无法解析或为空：{p}",
                         hint="确认是 cv2.FileStorage 写出的 YAML/XML，或 numpy 保存的 .npz")

    found, values = {}, {}
    missing = []
    for key in REQUIRED_FIELDS:
        alias, val = _lookup(nodes, key)
        if alias is None:
            missing.append(key)
        else:
            found[key] = alias
            values[key] = val
    if missing:
        raise CalibError(
            f"标定文件缺少必备字段：{', '.join(missing)}",
            hint=f"在 {p.name} 中补齐这些键（OpenCV FileStorage 键名）；别名兼容见 trajlib/calib.py 的 ALIASES",
            details=[f"已识别：{found}"],
        )

    def as_matrix(key, shape):
        v = np.asarray(values[key], dtype=np.float64)
        v = np.squeeze(v)
        if v.size != shape[0] * shape[1]:
            raise CalibError(f"字段 {found[key]} 尺寸不对：期望 {shape}，实际 {v.shape}",
                             hint="检查标定文件是否把矩阵存成了行向量或转置")
        return v.reshape(shape)

    def as_vector(key, n):
        v = np.asarray(values[key], dtype=np.float64).ravel()
        if v.size != n:
            raise CalibError(f"字段 {found[key]} 长度不对：期望 {n}，实际 {v.size}",
                             hint="T 应是 3×1 平移向量（单位米或毫米）")
        return v

    K1 = as_matrix("K1", MATRIX_SHAPES["K1"])
    K2 = as_matrix("K2", MATRIX_SHAPES["K2"])
    R = as_matrix("R", MATRIX_SHAPES["R"])
    T_raw = as_vector("T", VECTOR_LEN["T"])
    D1 = np.asarray(values["D1"], dtype=np.float64).ravel()
    D2 = np.asarray(values["D2"], dtype=np.float64).ravel()
    if D1.size < 4 or D2.size < 4:
        raise CalibError(f"畸变系数长度不足：D1={D1.size}, D2={D2.size}",
                         hint="至少需要 k1,k2,p1,p2（4 个），建议 5 个")
    D1 = D1.reshape(-1, 1)
    D2 = D2.reshape(-1, 1)

    width = int(round(float(np.ravel(values["image_width"])[0])))
    height = int(round(float(np.ravel(values["image_height"])[0])))
    if width <= 0 or height <= 0:
        raise CalibError(f"标定文件中的 image_width/image_height 非法：{width}x{height}",
                         hint="填入实际标定所用图像尺寸")

    warnings = []
    det = float(np.linalg.det(R))
    if abs(det - 1.0) > 1e-2:
        warnings.append(f"R 的行列式为 {det:.6f}，偏离 1 较大，标定文件可能不规范")

    # ---- 单位判定 ----
    norm_raw = float(np.linalg.norm(T_raw))
    threshold = float(unit_threshold)
    if norm_raw > threshold:
        scale, unit = 0.001, "mm"
    else:
        scale, unit = 1.0, "m"
    T_m = T_raw * scale
    baseline_m = float(np.linalg.norm(T_m))
    if baseline_m <= 0:
        raise CalibError("标定文件中的 T 为零向量，无法构成双目基线",
                         hint="检查标定输出是否把平移向量写成了 0")

    # ---- 方向判定 ----
    alias_dir, val_dir = _lookup(nodes, "t_direction")
    if alias_dir is not None and isinstance(val_dir, str):
        direction = val_dir.strip()
        direction_source = f"标定文件字段 {alias_dir}"
        if direction not in DIRECTIONS:
            raise CalibError(f"标定文件的 T_direction 取值非法：{direction!r}",
                             hint="只能是 cam1_to_cam2 或 cam2_to_cam1")
    elif t_direction_cli:
        direction = t_direction_cli
        direction_source = "命令行 --t-direction"
        warnings.append("标定文件未声明 T 的方向，采用命令行指定值；该约定尚未被标定输出证实")
    else:
        direction = "cam1_to_cam2"
        direction_source = "默认值（未声明）"
        warnings.append("标定文件未声明 T 的方向，按 cam1_to_cam2 处理；"
                        "若轨迹整体反号或深度为负，用 --t-direction cam2_to_cam1 重跑")

    if direction == "cam2_to_cam1":
        # 已知 X1 = R' X2 + T'，求 X2 = R X1 + T
        R = R.T
        T_m = -R @ T_m

    # ---- 分辨率校验（不缩放凑合）----
    if image_width is not None and image_height is not None:
        if (int(image_width), int(image_height)) != (width, height):
            raise CalibError(
                f"标定分辨率与图像不符：标定 {width}x{height}，图像 {image_width}x{image_height}",
                hint="用与本次采集同分辨率的标定结果；不允许缩放图像去凑标定参数",
            )

    # ---- 可选元数据 ----
    alias_ms, val_ms = _lookup(nodes, "baseline_mm")
    baseline_mm_declared = float(np.ravel(val_ms)[0]) if alias_ms is not None else None
    if baseline_mm_declared is not None:
        if abs(baseline_mm_declared / 1000.0 - baseline_m) > 0.05 * max(baseline_m, 1e-9):
            warnings.append(
                f"声明基线 {baseline_mm_declared:.3f} mm 与 |T|={baseline_m*1000:.3f} mm 相差超过 5%")

    alias_rms, val_rms = _lookup(nodes, "rms")
    rms = float(np.ravel(val_rms)[0]) if alias_rms is not None else None
    alias_date, val_date = _lookup(nodes, "calib_date")
    calib_date = str(val_date) if alias_date is not None else None
    alias_board, val_board = _lookup(nodes, "board")
    board = str(val_board) if alias_board is not None else None
    alias_kind, val_kind = _lookup(nodes, "calib_kind")
    kind = str(val_kind).strip().lower() if alias_kind is not None else "real"

    if kind == "synthetic" and not allow_synthetic:
        raise CalibError(
            "该标定文件标记为 synthetic（合成/占位），默认拒绝使用",
            hint="真实交付必须用实拍标定；仅链路自测时可加 --allow-synthetic-calib，"
                 "输出会被隔离到 _SYNTHETIC 目录且每行状态带 SYNTHETIC_CALIB",
        )

    return Calib(
        path=p, sha256=_sha256(p), fmt=fmt,
        image_width=width, image_height=height,
        K1=K1, D1=D1, K2=K2, D2=D2, R=R, T=T_m,
        T_raw=T_raw, T_direction=direction, T_direction_source=direction_source,
        unit_decision={
            "raw_norm": norm_raw,
            "raw_values": [float(x) for x in T_raw],
            "threshold": threshold,
            "decided_unit": unit,
            "scale_applied": scale,
            "used_values_m": [float(x) for x in T_m],
            "baseline_m": baseline_m,
        },
        baseline_m=baseline_m, kind=kind,
        rms=rms, calib_date=calib_date, board=board,
        baseline_mm_declared=baseline_mm_declared,
        fields_found=found, warnings=warnings,
    )
