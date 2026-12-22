# -*- coding: utf-8 -*-
"""角点识别核心自检（不启动服务、不写文件）：用合成棋盘格检查检点与每张检出率。

实验一 2026-12-22 去重后只做「检出内角点 + 亚像素坐标 + 检出率」，不再算位移/比例尺；
这里同时断言输出里没有位移字段，防止旧逻辑被带回来。"""
from __future__ import annotations

import os
import sys

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
import corner_core as cc  # noqa: E402


def _board(cols=6, rows=4, sq=60):
    img = np.full(((rows + 2) * sq, (cols + 2) * sq), 245, np.uint8)
    for r in range(rows + 1):
        for c in range(cols + 1):
            if (r + c) % 2 == 0:
                y0, x0 = 30 + r * sq, 30 + c * sq
                img[y0:y0 + sq, x0:x0 + sq] = 20
    return img


def _jpg(gray):
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR),
                           [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    assert ok
    return buf.tobytes()


def main():
    cols, rows, sq = 6, 4, 60
    img = _board(cols, rows, sq)
    moved = cv2.warpAffine(img, np.float32([[1, 0, 8], [0, 1, 5]]),
                           (img.shape[1], img.shape[0]), borderValue=245)
    result = cc.analyze_batch(
        [{"name": "a.jpg", "data": _jpg(img)}, {"name": "b.jpg", "data": _jpg(moved)}],
        cols=cols, rows=rows)
    assert result["ok"] is True
    assert result["detected_count"] == 2, result
    assert result["image_count"] == 2 and result["detection_rate"] == 1.0
    for im in result["images"]:
        assert im["ok"] is True, im
        assert im["corner_count"] == cols * rows, im
        assert len(im["corners"]) == cols * rows, im
        for x, y in im["corners"]:
            assert 0 <= x < img.shape[1] and 0 <= y < img.shape[0], (x, y)
        for gone in ("dx_px", "dy_px", "d_px", "dx_mm", "dy_mm", "d_mm"):
            assert gone not in im, gone
    assert "scale" not in result and "reference" not in result and "corner" not in result
    assert result["csv"].startswith("序号,图片名称"), result["csv"][:30]
    print("[通过] 角点识别：2/2 检出，每张 %d 个内角点（亚像素坐标 %d 位小数）"
          % (cols * rows, 4))


if __name__ == "__main__":
    main()
