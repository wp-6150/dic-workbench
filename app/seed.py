#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""资料层的种子数据 —— server.py 首次启动时落盘到 data/*.json，之后以 JSON 文件为准。

结构（2026-10-03 信息架构修正）：
  总览 = 整个课设的进度；
  课设下设 A / B / C 三个部分（毕业指导的三大块，不区分是谁做的）；
  每个部分固定三块内容：① 总览流程 ② 名词解释（费曼五段卡）③ 实验。

A = 立体视觉标定与三维重建（指导方案·学生 A 子系统）
B = 2D-DIC 图像匹配引擎（指导方案·学生 B 子系统）
C = 变形后处理与系统封装（指导方案·学生 C 子系统）

完成度如实呈现：目前只开展了单相机内参测定（含畸变，同一次标定的两个输出）；
立体标定 / 三角化 / B / C 全部待办。实验内容全部由使用者后续自行添加。
"""

# ---------------------------------------------------------------------------
# 课程与三部分
# ---------------------------------------------------------------------------

DEFAULT_COURSE = {
    "title": "基于 DuoDIC 的独立 3D-DIC 系统搭建与集成",
    "final": "独立 DIC 系统（.exe）—— 输入散斑图像 + 标定参数，输出 3D 位移场、应变场、可视化动画",
    "parts": [
        {
            "id": "A",
            "name": "立体视觉标定与三维重建",
            "desc": "相机模型、镜头畸变、张正友标定、立体标定、立体三角化与误差分析。"
                    "产出标定参数与 3D 点云，是整条 DIC 链路的第一环。",
            "modules": "student_A/：calibration.py · stereo_reconstruct.py · capture.py · validate.py",
            "libs": "opencv-python（calibrateCamera / stereoCalibrate / triangulatePoints / undistortPoints）",
        },
        {
            "id": "B",
            "name": "2D-DIC 图像匹配引擎",
            "desc": "子集与相关函数（ZNCC/ZNSSD）、形函数、IC-GN 逆组合高斯-牛顿优化器、"
                    "可靠性引导种子传播与 Bicubic 亚像素插值。把左右图像对变成 2D 匹配点。",
            "modules": "student_B/：subset.py · correlation.py · icgn.py · seed_propagation.py · dic2d.py",
            "libs": "numpy · scipy.ndimage.map_coordinates（Bicubic）",
        },
        {
            "id": "C",
            "name": "变形后处理与系统封装",
            "desc": "变形梯度 F → Cauchy-Green C → 应变 E/e、TCPE 三角面应变分析、"
                    "SVD 刚体运动消除、结果导出与 GUI 封装。最终输出应变场与独立可执行系统。",
            "modules": "student_C/：deformation.py · tcp_strain.py · rbm.py · export.py · gui/",
            "libs": "numpy · scipy.linalg.svd · matplotlib · PySide6 · pyinstaller",
        },
    ],
    "interfaces": [
        {"name": "标定结果", "from": "A", "to": "B / C", "fmt": "JSON {K1, K2, R, t, dist1, dist2}"},
        {"name": "2D 匹配点", "from": "B", "to": "A（验证）/ C（重建）", "fmt": ".npy (N_frames, N_points, 2) per camera"},
        {"name": "3D 点云 + 面片", "from": "A", "to": "C", "fmt": ".npz {points3D, faces, corr_coeff}"},
        {"name": "变形 / 应变结果", "from": "C", "to": "最终输出", "fmt": ".csv + .npz"},
    ],
}

# ---------------------------------------------------------------------------
# 三部分流程（每步：输入 / 输出 / 关键调用 / 验收线 / 坑）
# ---------------------------------------------------------------------------

DEFAULT_FLOWS = {
    "A": [
        {
            "id": "a1", "no": 1, "name": "硬件搭建与图像采集",
            "state": "doing",
            "in": "相机 ×2（或手机手动模式）、棋盘格标定板、散斑试件、LED 补光",
            "out": "02-images/chessboard/*.png · 02-images/speckle/*.png",
            "call": "相机 SDK / OpenCV VideoCapture；锁定曝光、光圈、对焦，全程不再动",
            "accept": "标定图 ≥ 15 张，单帧标定板完整落在画面内、约占 1/3～2/3，多帧累计覆盖 > 90%；散斑变形前后各 ≥ 1 张",
            "trap": "自动曝光 / 自动对焦会让两帧亮度与对焦不一致，相关系数直接崩 —— 《学生自学手册》A.1",
        },
        {
            "id": "a2", "no": 2, "name": "单相机内参与畸变测定",
            "state": "done",
            "in": "棋盘格图 + 板格物理尺寸（9×6 @ 25mm）",
            "out": "01-calibration/intrinsics/intrinsics.json（K + dist）",
            "call": "cv2.findChessboardCorners → cornerSubPix → calibrateCamera（MATLAB：detectCheckerboardPoints → estimateCameraParameters）",
            "accept": "RMS < 0.3 px；|fx−fy|/fx < 1%；单张突刺 < 2×均值；角点抖动 < 0.05 px",
            "trap": "MATLAB 的 IntrinsicMatrix 是 K 的转置、畸变顺序也不同 —— 讲义 §1.6/§2.7。"
                    "K 与 dist 是同一次 calibrateCamera 的两个输出，**不是两次实验**",
        },
        {
            "id": "a3", "no": 3, "name": "立体标定（R / t）",
            "state": "todo",
            "in": "双相机对同一棋盘格同步采集，保证共视区",
            "out": "01-calibration/extrinsics/extrinsics.json（R, t, 基线）",
            "call": "cv2.stereoCalibrate（MATLAB：stereoCalibrator / estimateStereoParameters）",
            "accept": "立体重投影误差 < 0.5 px；基线与实测差 < 1 mm",
            "trap": "单相机把标定板平面取作世界系时 solvePnP 求出的板位姿本身就是外参，是可以做的；"
                    "真正做不了的是**两相机共享同一个世界系** —— 各算各的自洽却互不相容，拼起来穿模。先约定世界系",
        },
        {
            "id": "a4", "no": 4, "name": "立体三角化 → 3D 点云",
            "state": "todo",
            "in": "标定参数 + 左右相机的 2D 匹配点（来自 B 部分）",
            "out": "03-results/pointcloud/*.npz {points3D, faces, corr_coeff}",
            "call": "cv2.undistortPoints → cv2.triangulatePoints（MATLAB：triangulate）",
            "accept": "三角化 3D 点误差 < 0.001 m（A 子系统的验收指标）",
            "trap": "先去畸变再三角化；直接拿原图点三角化会引入系统性偏差 —— 《三角化算例：畸变与校正》",
        },
        {
            "id": "a5", "no": 5, "name": "标定与重建验证",
            "state": "todo",
            "in": "全部标定产物 + 验证用棋盘格 / 已知长度的靶标",
            "out": "validate 报告（重投影误差分布 + 3D 点误差）",
            "call": "cv2.projectPoints 回投比对；已知长度靶标实测",
            "accept": "RMS < 0.3 px 且 3D 点误差 < 0.001 m **同时**满足；Python ↔ MATLAB 内参差 < 1%",
            "trap": "RMS 好 ≠ 参数准：姿态覆盖不足时两者不对应 —— 《重投影误差算例》§4.3",
        },
    ],
    "B": [
        {
            "id": "b1", "no": 1, "name": "子集与相关函数（ZNCC / ZNSSD）",
            "state": "todo",
            "in": "参考图 / 变形图、子集尺寸（如 41×41）",
            "out": "纯 NumPy 的 ZNCC / ZNSSD 实现",
            "call": "手写 NumPy 版；OpenCV matchTemplate 对照验证",
            "accept": "与 OpenCV 参考实现的互相关系数差 < 1e-6",
            "trap": "直接算互相关会被两幅图的亮度差异污染 —— 必须先减去子集均值再归一化",
        },
        {
            "id": "b2", "no": 2, "name": "形函数：零阶 → 一阶",
            "state": "todo",
            "in": "子集内的位移场假设",
            "out": "一阶形函数 warp（6 参数 p = [u, ux, uy, v, vx, vy]）",
            "call": "Ncorr 跑简单案例，导出位移场观察形函数效果",
            "accept": "纯平移工况下零阶与一阶结果一致（自检）",
            "trap": "大变形 + 旋转的工况下零阶形函数根本不收敛；一阶是工程默认",
        },
        {
            "id": "b3", "no": 3, "name": "IC-GN 优化器（核心）",
            "state": "todo",
            "in": "形函数、参考子集梯度",
            "out": "icgn.py：给定初值 → 收敛的 p",
            "call": "Hessian 用参考图**预计算一次**；每轮只重算误差梯度",
            "accept": "与 Pan et al. (2013) 的数值算例对齐；收敛判据 ‖Δp‖ < 1e-3 px",
            "trap": "Hessian 必须用参考图算（逆组合的意义所在）；弄反了就退化成普通 FA-GN，每轮重算 6×6 Hessian，慢一个量级",
        },
        {
            "id": "b4", "no": 4, "name": "种子传播 + Bicubic 亚像素",
            "state": "todo",
            "in": "可靠性排序的种子点、整幅图像",
            "out": "全场位移场初值传播链",
            "call": "scipy.ndimage.map_coordinates（order=3）；从可靠性最高的种子点环形向外传播",
            "accept": "亚像素精度 < 0.01 px（合成平移工况）",
            "trap": "插值用 order=3（Bicubic）；order=1 双线性会直接丢掉亚像素精度",
        },
        {
            "id": "b5", "no": 5, "name": "散斑质量评估与位移场输出",
            "state": "todo",
            "in": "散斑图像对",
            "out": "dic2d.py：ref/cur → 位移场 (N_points, 2) + 质量图",
            "call": "OpenCV 梯度 / 熵 / 自相关分析散斑质量",
            "accept": "输出位移场与 DuoDIC STEP2（Ncorr）在同工况下趋势一致",
            "trap": "散斑颗粒过大 / 过小、对比度低都会让相关失败 —— 先评质量再跑全场，不要盲跑",
        },
    ],
    "C": [
        {
            "id": "c1", "no": 1, "name": "变形度量理论（F → C → 应变）",
            "state": "todo",
            "in": "三个相邻点的位移、初始坐标",
            "out": "deformation.py：变形梯度 F → Cauchy-Green C → 主拉伸 λ → 应变 E/e",
            "call": "纸笔手算一个三角形变形全流程，再在 DuoDIC 的 triSurfaceDeformation 设断点验证",
            "accept": "手算结果与 triSurfaceDeformation.m 输出一致",
            "trap": "F 里混着刚体旋转，**不能直接当应变用** —— 必须经过 C = FᵀF 把旋转洗掉",
        },
        {
            "id": "c2", "no": 2, "name": "TCPE 三角面应变分析（核心）",
            "state": "todo",
            "in": "3D 点云 + 三角面片 + 每点位移",
            "out": "tcp_strain.py：每个三角面的应变时程",
            "call": "解译 triSurfaceDeformation.m 每一行；读 Solav 2014 / 2016",
            "accept": "与 DuoDIC STEP4 输出一致；均匀应变工况误差 < 5%",
            "trap": "退化三角形（三点近共线）会让 F 病态 —— 面片生成阶段就要剔除，别等算应变时才发现",
        },
        {
            "id": "c3", "no": 3, "name": "SVD 刚体运动消除",
            "state": "todo",
            "in": "带整体运动的位移场",
            "out": "rbm.py：消除刚体运动后的纯变形场",
            "call": "SVD 求最优刚体变换（rigidTransformation.m）",
            "accept": "纯刚体运动的输入 → 消除后应变 ≈ 0",
            "trap": "试件整体平移 / 旋转不是变形；不消除的话，刚体运动会**淹掉**真实的应变信号",
        },
        {
            "id": "c4", "no": 4, "name": "结果导出（CSV / VTK / JSON）",
            "state": "todo",
            "in": "应变场 + 点云",
            "out": "export.py：.csv / .npz / VTK",
            "call": "对齐数据接口约定：变形/应变结果为 .csv + .npz",
            "accept": "ParaView 能直接打开 VTK；CSV 列名与接口约定一致",
            "trap": "导出格式是三人协作的**最后一环**，列名和单位一变，前面所有人的对接全部返工",
        },
        {
            "id": "c5", "no": 5, "name": "GUI 与 PyInstaller 封装",
            "state": "todo",
            "in": "完整流水线（标定 → DIC → 后处理）",
            "out": "PySide6 GUI + 独立 .exe（DIC_Civil）",
            "call": "标签页：标定 / DIC / 后处理 / 结果；matplotlib 嵌入；PyInstaller --onefile",
            "accept": "双击 .exe 在无 Python 环境的机器上跑通全流程",
            "trap": "PyInstaller 对 matplotlib / numpy 的隐藏依赖很多 —— 先打包 Hello World 成功，再打全流水线",
        },
    ],
}

# ---------------------------------------------------------------------------
# 名词解释的「离线交互动画」规格（迭代10）
#
# 【资料层】与 terms.json 同性质：可重新生成、可进 Git。
# 单独一个文件而不是塞进 terms.json 的每条卡 —— 理由见
# out/迭代10-资料入口与教学动画/design.md §1.3：① 不动机既有的 23 条资料（改资料 = 大面积回归）；
# ② 老机器上没有这个字段会造成跨机分叉。key = 术语 id；前端 app/static/js/anim.js 按 kind 渲染，
# **不联网、不引任何第三方库**（红线：不许发出任何外部请求）。
# ---------------------------------------------------------------------------

DEFAULT_ANIMATIONS = {
    "schema": 1,
    "note": "名词解释的「离线交互动画」规格。【资料层】可重新生成、可进 Git。"
            "前端 app/static/js/anim.js 按 kind 渲染；不联网、不引任何第三方库、不发任何外部请求。"
            "key = data/terms.json 里的术语 id。改这个文件不需要重启服务（重新载入页面即可），但要留台账。",
    "items": {
        "t03": {
            "kind": "radial-distortion",
            "title": "看得见的解释：k₁ 一变，直线就弯",
            "lead": "滑动滑块改变径向畸变系数 k₁。灰色虚线是「没有畸变时」的理想网格，"
                    "彩色实线是实际成像落到像素上的位置。",
            "control": {"label": "k₁（径向畸变第 1 项）", "min": -0.6, "max": 0.6,
                        "step": 0.01, "value": -0.2, "unit": ""},
            "predict": {"q": "k₁ < 0 时，一条本该笔直的网格线会往哪边弯？",
                        "a": "向画面外侧鼓出去 —— 这就是桶形畸变（barrel）。反过来 k₁ > 0 会把线往中心吸，"
                             "是枕形畸变（pincushion）。"},
            "foot": "要点：畸变作用在【归一化平面】的 (x, y) 上，不是直接作用在像素 (u, v)。"
                    "先按 r² 算位移量，再乘 fx / fy 落到像素 —— 所以同一个 k₁，fx 越大弯得越明显。",
            "note": "本页所有数字都由这一条公式现算：x_d = x(1 + k₁r²)，y_d = y(1 + k₁r²)，r² = x² + y²。",
        },
        "t02": {
            "kind": "pinhole-projection",
            "title": "看得见的解释：f 越大，像越大、视野越窄",
            "lead": "俯视图看镜头：左边是空间里的三个物点（深度不同），中间是针孔（光心），"
                    "右边是像平面。滑动滑块改变 fx，像平面跟着前后移动，像点在像平面上的落点随之外扩或内收。",
            "control": {"label": "fx（水平方向焦距，单位：像素）", "min": 300, "max": 2500,
                        "step": 10, "value": 1250, "unit": "px"},
            "predict": {"q": "fx 变大时，像平面上的两个点会靠得更近还是分得更开？",
                        "a": "分得更开。u = fx·(X/Z) + cx —— fx 是比例系数，深度 Z 相同的两个点，"
                             "fx 翻倍，它们在像上的间距也翻倍。这就是「长焦把远处拉近」的代价：视野同时变窄。"},
            "foot": "要点：cx / cy 是主点（光轴落在像平面上的那一格），它只平移、不缩放像；"
                    "fx / fy 才决定「1 单位归一化坐标压到多少像素」。所以 |fx − fy| / fx < 1% "
                    "这条验收线在查的是像元是不是方的。",
            "note": "本页按 u = fx·(X/Z) + cx 与 v = fy·(Y/Z) + cy 现算；图里只画 Y-Z 平面的剖面"
                    "（所以 v 用 fy，主点画作十字）。",
        },
    },
}

# ---------------------------------------------------------------------------
# 名词定义 —— 兜底为空，真源是 data/terms.json
# ---------------------------------------------------------------------------
# 这里原本内嵌着 23 张「费曼五段卡」（带 analogy 字段）。2026-10 卡片模型改成
# 「① 定义 + ② 通俗化解释，公式/代码落点折叠，类比废除」之后，那份内嵌数据
# 就成了**过期的第二套真源**：data/terms.json 一旦缺失，它会静默把已经废除的
# 五段卡写回磁盘，页面上看不出任何异常。所以直接删掉，不留。
#
# 现在 data/terms.json 由 `scripts/build_terms.py` 从 content/**/*.md 生成，
# 而它本身是 Git 跟踪的文件 —— 换台机器 clone 下来就在，不走这个兜底。
# 手写层（content/）与生成层（data/）的分工见 GLOSSARY.md「手写层 / 生成层」。
DEFAULT_TERMS: list = []
