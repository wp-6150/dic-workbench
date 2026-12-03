"""F4/F5 极线校验与三角化。

坐标系约定（需求 §2 F5）：
  主输出 = 校正后相机1系：原点在相机1光心，X 右、Y 下、Z 沿光轴向前，右手系。
  副输出 = 原始相机1系（经 R1 逆变换）。
  两套都输出，字段名 X_m/Y_m/Z_m 与 X0_m/Y0_m/Z0_m 区分。

注意：不做整幅图像重映射。检测在原始图上完成后，只把像素坐标用
undistortPoints(R=R1, P=P1) 映射到校正坐标 —— 避免一次插值，保住亚像素精度。
"""

import cv2
import numpy as np

from .errors import CalibError


class StereoModel:
    def __init__(self, calib, alpha):
        self.calib = calib
        size = (calib.image_width, calib.image_height)
        try:
            R1, R2, P1, P2, Q, roi1, roi2 = cv2.stereoRectify(
                calib.K1, calib.D1, calib.K2, calib.D2, size,
                calib.R, calib.T.reshape(3, 1),
                flags=cv2.CALIB_ZERO_DISPARITY, alpha=float(alpha),
            )
        except cv2.error as exc:
            raise CalibError("stereoRectify 失败，标定参数无法构成有效双目模型",
                             hint="检查 R/T 是否与 K1/K2 同源，D 的长度是否与标定一致",
                             details=[str(exc).splitlines()[-1]])
        if Q is None or R1 is None:
            raise CalibError("stereoRectify 返回空结果", hint="标定文件可能不完整")
        self.R1 = np.asarray(R1, dtype=np.float64)
        self.R2 = np.asarray(R2, dtype=np.float64)
        self.P1 = np.asarray(P1, dtype=np.float64)
        self.P2 = np.asarray(P2, dtype=np.float64)
        self.Q = np.asarray(Q, dtype=np.float64)
        self.roi1 = roi1
        self.roi2 = roi2
        # 校正后相机1系下的基线长度，用于报告与预检
        self.baseline_rect = float(abs(self.P2[0, 3] / self.P2[0, 0])) if self.P2[0, 0] else float("nan")

    # ------------------------------------------------------------ 点映射

    def rectify_cam1(self, pts_raw):
        return self._rectify(pts_raw, self.calib.K1, self.calib.D1, self.R1, self.P1)

    def rectify_cam2(self, pts_raw):
        return self._rectify(pts_raw, self.calib.K2, self.calib.D2, self.R2, self.P2)

    @staticmethod
    def _rectify(pts, K, D, R, P):
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        out = cv2.undistortPoints(pts.reshape(-1, 1, 2), K, D, R=R, P=P)
        return out.reshape(-1, 2).astype(np.float64)

    # ------------------------------------------------------------ 三角化

    def triangulate(self, pts1, pts2):
        """输入：相机1、相机2 的校正后像素坐标 (N,2)。输出：校正系三维点 (N,3)。"""
        p1 = np.asarray(pts1, dtype=np.float64).reshape(-1, 2)
        p2 = np.asarray(pts2, dtype=np.float64).reshape(-1, 2)
        if p1.shape[0] != p2.shape[0]:
            raise ValueError("triangulate: 两侧点数不一致")
        Xh = cv2.triangulatePoints(self.P1, self.P2, p1.T, p2.T)
        w = Xh[3, :]
        bad = np.abs(w) < np.finfo(np.float64).eps
        w = np.where(bad, np.nan, w)
        return (Xh[:3, :] / w).T

    def reproject(self, X_rect, which=1):
        P = self.P1 if which == 1 else self.P2
        X = np.asarray(X_rect, dtype=np.float64).reshape(-1, 3)
        Xh = np.hstack([X, np.ones((X.shape[0], 1))])
        proj = Xh @ P.T
        z = proj[:, 2:3]
        z = np.where(np.abs(z) < np.finfo(np.float64).eps, np.nan, z)
        return proj[:, :2] / z

    def to_original_cam1(self, X_rect):
        """校正系 → 原始相机1系：x_rect = R1 · x_orig  ⇒  x_orig = R1ᵀ · x_rect。"""
        X = np.asarray(X_rect, dtype=np.float64).reshape(-1, 3)
        return X @ self.R1  # 等价于 (R1ᵀ Xᵀ)ᵀ


def epipolar_residual(uv1, uv2):
    """校正后极线残差：同一极线行的 v 差。"""
    return np.asarray(uv1)[:, 1] - np.asarray(uv2)[:, 1]
