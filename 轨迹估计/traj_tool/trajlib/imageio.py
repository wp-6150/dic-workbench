"""图像读写与哈希。Windows 中文路径必须走 np.fromfile + cv2.imdecode。

实测：cv2.imread 对本项目路径（含中文）返回 None，imdecode 正常。
"""

import hashlib
from pathlib import Path

import cv2
import numpy as np

from .errors import ImageError

_HASH_CHUNK = 1 << 20


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(_HASH_CHUNK)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def read_bgr(path):
    p = Path(path)
    if not p.is_file():
        raise ImageError(f"图像不存在：{p}", hint="检查 run 目录是否完整，或 manifest 是否指向了不存在的文件")
    buf = np.fromfile(str(p), dtype=np.uint8)
    if buf.size == 0:
        raise ImageError(f"图像文件为空（0 字节）：{p}", hint="重新采集该帧，或从备份恢复")
    img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if img is None:
        raise ImageError(f"图像无法解码：{p}", hint="确认文件是完整 PNG；文件头损坏时只能重采")
    if img.ndim != 3 or img.shape[2] != 3:
        raise ImageError(f"图像通道数异常：{p} shape={img.shape}",
                         hint="本程序期望 3 通道 BGR PNG；若为单通道请先确认采集设置")
    return img


def to_gray(img_bgr):
    return cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)


def write_png(path, image):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".png", image)
    if not ok:
        raise ImageError(f"PNG 编码失败：{p}")
    buf.tofile(str(p))
    return p
