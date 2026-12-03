# 标定文件格式（traj_estimate 的外部输入）

本程序不做标定。标定参数必须由外部文件提供，缺了就退出（退出码 2），
不会用镜头标称焦距或估算基线顶替。

## 1. 必备字段

| 键 | 形状 | 说明 |
| --- | --- | --- |
| `image_width` | 标量 | 标定时所用图像宽（像素），必须与 run 内图像一致 |
| `image_height` | 标量 | 同上，高 |
| `K1` | 3×3 | 相机1内参 |
| `D1` | 5×1 | 相机1畸变（k1,k2,p1,p2,k3） |
| `K2` | 3×3 | 相机2内参 |
| `D2` | 5×1 | 相机2畸变 |
| `R` | 3×3 | 相机1→相机2 的旋转 |
| `T` | 3×1 | 相机1→相机2 的平移 |

## 2. 可选但建议提供

| 键 | 说明 |
| --- | --- |
| `rms` | 标定重投影 RMS（像素），只写进报告，不参与计算 |
| `calib_date` | 标定日期 |
| `board` | 标靶规格，如 `9x6x25mm` |
| `baseline_mm` | 声明的基线。若与 `|T|` 相差 5% 以上会写告警 |
| `T_direction` | `cam1_to_cam2` 或 `cam2_to_cam1`；缺省时按 `cam1_to_cam2` 处理并写告警 |
| `calib_kind` | `real`（默认）/ `synthetic`。标为 synthetic 的文件默认被拒绝 |

键名兼容常见别名（`K_left`、`K_L`、`camera1_K`、`M1`、`D1`、`dist1` 等），
完整列表见 `trajlib/calib.py` 的 `ALIASES`。

## 3. 单位与方向自检

- **单位**：`|T| > 1` 判为毫米，自动除以 1000；原始值、阈值、判定结果、缩放系数
  全部写进 `report.md` 与 `summary.json`。基线 90 mm 忘了除 1000，轨迹会整体放大
  1000 倍，而残差看起来完全正常 —— 所以这一步不静默。
- **方向**：`T` 是「相机1→相机2」还是反过来，由 `T_direction` 字段或命令行
  `--t-direction` 指定；程序会把实际取值与来源写进报告。

## 4. 示例（OpenCV FileStorage YAML）

```yaml
%YAML:1.0
---
image_width: 2592
image_height: 1944
K1: !!opencv-matrix
   rows: 3
   cols: 3
   dt: d
   data: [ 11364.2, 0., 1296.4, 0., 11364.8, 972.1, 0., 0., 1. ]
D1: !!opencv-matrix
   rows: 5
   cols: 1
   dt: d
   data: [ -0.0812, 0.0455, 0.00012, -0.00008, 0.0 ]
K2: !!opencv-matrix
   rows: 3
   cols: 3
   dt: d
   data: [ 11362.9, 0., 1295.8, 0., 11363.4, 971.7, 0., 0., 1. ]
D2: !!opencv-matrix
   rows: 5
   cols: 1
   dt: d
   data: [ -0.0798, 0.0431, 0.00009, -0.00011, 0.0 ]
R: !!opencv-matrix
   rows: 3
   cols: 3
   dt: d
   data: [ 0.99998, -0.0012, 0.0041, 0.0013, 0.99999, -0.0009, -0.0041, 0.0009, 0.99999 ]
T: !!opencv-matrix
   rows: 3
   cols: 1
   dt: d
   data: [ -0.0901, 0.0004, 0.0012 ]
baseline_mm: 90.1
rms: 0.21
calib_date: "2026-11-28"
board: "9x6x25mm"
T_direction: cam1_to_cam2
calib_kind: real
```

上面的数值示意，不是本项目的标定结果，**不要直接使用**。

## 5. 从 MATLAB / OpenCV 导出

- MATLAB Camera Calibrator → Export Camera Parameters → `stereoParams`，
  把 `RotationOfCamera2`、`TranslationOfCamera2`、两个 `Intrinsics` 写成上表字段。
  注意 MATLAB 的 `TranslationOfCamera2` 就是「相机1→相机2」，单位与标靶一致（通常毫米）。
- OpenCV：`cv2.stereoCalibrate` 返回的 `R`、`T`、`K1`、`D1`、`K2`、`D2`
  直接写入即可，用 `cv2.FileStorage` 保存。

## 6. 本程序不接受的东西

- `session.json` 里的 `focal_mm`（镜头标称焦距）、`baseline_mm`、`wd_mm`、
  `gsd_um_per_px`。这些字段在本批数据里是 `null` 或标称值，不能当标定结果。
- 任何分辨率和实际图像不一致的标定（程序直接报错，不缩放凑合）。
