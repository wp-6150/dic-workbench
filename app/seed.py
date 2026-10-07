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
# 名词定义（费曼五段卡）—— 带 part 归属
# ---------------------------------------------------------------------------

DEFAULT_TERMS = [
    {
        "id": "t15",
        "part": "A",
        "group": "坐标系基础",
        "term": "四个坐标系",
        "en": "World / Camera / Image / Pixel Frames",
        "prereq": [],
        "plain": "相机拍一张照片，一个点要「搬家」四次：世界系（在试件上自己定的原点）→ 相机系（以镜头光心为原点、z 轴朝前）→ 图像系（单位毫米）→ 像素系（以图像左上角为原点、单位像素）。标定的全部内容，就是把这条搬家链条上的未知数求出来。",
        "analogy": "寄快递：寄件地址（世界系）→ 分拣中心坐标（相机系）→ 派送单上的位置（图像系）→ 门牌号（像素系）。每一站都换一种「写地址的方式」。",
        "formula": "\\text{世界系}\\;(X_w,Y_w,Z_w) \\Rightarrow \\text{相机系}\\;(X_c,Y_c,Z_c) \\Rightarrow \\text{图像系}\\;(x,y) \\Rightarrow \\text{像素系}\\;(u,v)",
        "code": "OpenCV `projectPoints` 的输入（世界系点）与输出（像素系点）；MATLAB `cameraParams` 里各字段的单位就是按这四系标的",
        "quiz": "标定板的世界系原点一般定在哪里？cx、cy 的「搬家」发生在哪两个坐标系之间？"
    },
    {
        "id": "t16",
        "part": "A",
        "group": "坐标系基础",
        "term": "齐次坐标",
        "en": "Homogeneous Coordinates",
        "prereq": [
            "t15"
        ],
        "plain": "给点末尾多补一个 1：(x, y) 变成 (x, y, 1)。好处是平移从「加一个向量」变成「乘一个矩阵」—— 平移、旋转、缩放全部统一成矩阵乘法，一长串变换就能一口气连乘起来。",
        "analogy": "把「先转 30°、再平移 2cm」这种操作步骤，写成一张张「变换卡」叠在一起，最后一次性抽完 —— 齐次坐标就是让这些卡片能相乘的统一格式。",
        "formula": "\\begin{bmatrix}x'\\\\y'\\\\1\\end{bmatrix}=\\begin{bmatrix}\\cos\\theta&-\\sin\\theta&t_x\\\\\\sin\\theta&\\cos\\theta&t_y\\\\0&0&1\\end{bmatrix}\\begin{bmatrix}x\\\\y\\\\1\\end{bmatrix}",
        "code": "手写 3×3 变换矩阵乘法练一次；OpenCV `cv2.perspectiveTransform` 内部就是齐次矩阵；MATLAB `hom2cart` / `cart2hom` 负责来回换",
        "quiz": "(x, y, 2) 和 (2x, 2y, 2) 表示的是同一个点吗？为什么齐次坐标「差一个倍数不算错」？"
    },
    {
        "id": "t17",
        "part": "A",
        "group": "坐标系基础",
        "term": "旋转矩阵与外参",
        "en": "Rotation Matrix & Extrinsics",
        "prereq": [
            "t15",
            "t16"
        ],
        "plain": "外参 = 相机在世界里的「站位和朝向」：R 管 3 根坐标轴怎么转，t 管原点挪多远。每换一个拍摄角度，外参就变一次 —— 所以标定要拍十几张不同姿态的图，每张都有自己的外参。",
        "analogy": "站在原地转身体（R）再走两步（t）：「朝向 + 位置」两件事就完全确定了你相对于房间的姿态。",
        "formula": "\\mathbf{X}_c=\\mathbf{R}\\,\\mathbf{X}_w+\\mathbf{t},\\quad \\mathbf{R}^\\top\\mathbf{R}=\\mathbf{I},\\;\\det\\mathbf{R}=1",
        "code": "`cv2.solvePnP` 返回 `rvec/tvec`（rvec 是罗德里格斯旋转向量，用 `cv2.Rodrigues` 转成 R）；MATLAB `cameraParams.RotationMatrices` / `TranslationVectors`",
        "quiz": "rvec 和 R 是什么关系？如果算出来的 det(R) = −1 说明发生了什么（提示：镜像）？"
    },
    {
        "id": "t18",
        "part": "A",
        "group": "坐标系基础",
        "term": "归一化平面",
        "en": "Normalized Image Plane",
        "prereq": [
            "t02"
        ],
        "plain": "把相机系坐标整体除以 z（这个点沿光轴离镜头多远），落到 z = 1 的平面上，得到「比例坐标」。畸变就是在这一层加进去的 —— 所以它跟物体远近无关，只跟点偏离光轴多少有关。",
        "analogy": "皮影戏：不管木偶离幕布多远，先按比例「投影到同一块幕布」上再讨论形状歪没歪。",
        "formula": "x=\\frac{X_c}{Z_c},\\quad u=f_x\\,x+c_x,\\quad v=f_y\\,y+c_y",
        "code": "畸变系数 `dist=[k1,k2,p1,p2,k3]` 作用在归一化坐标 (x, y) 上，不是直接作用在像素 (u, v) 上 —— 这是读 `cv2.projectPoints` 文档最容易漏的一句",
        "quiz": "为什么 k₁ 乘的是 x² 而不是 u²？如果先加畸变再除 z，会出什么问题？"
    },
    {
        "id": "t01",
        "part": "A",
        "group": "成像模型",
        "term": "针孔模型",
        "en": "Pinhole Model",
        "prereq": [
            "t15"
        ],
        "plain": "把相机看成一个很小的孔，光线只能从孔里进去，物体上的每个点都在底片上落成一个点。",
        "analogy": "暗房小孔成像 —— 孔越小，像越清楚，但进的光也越少。",
        "formula": "s\\begin{bmatrix}u\\\\v\\\\1\\end{bmatrix} = K\\,[R\\,|\\,t]\\begin{bmatrix}X\\\\Y\\\\Z\\\\1\\end{bmatrix}",
        "code": "K 与 [R|t] 的乘法；OpenCV `projectPoints`，MATLAB `worldToImage`",
        "quiz": "为什么针孔模型里没有镜头？加了透镜之后，这个模型还能用吗？"
    },
    {
        "id": "t02",
        "part": "A",
        "group": "标定参数",
        "term": "内参矩阵 K",
        "en": "Intrinsic Matrix",
        "prereq": [
            "t01"
        ],
        "plain": "把「毫米」换成「像素」的那张换算表，一共四个数：fx、fy 管缩放，cx、cy 管中心在哪。",
        "analogy": "像把一张照片按不同倍率放大时，尺子的刻度也跟着变 —— K 就是那把尺子。",
        "formula": "K=\\begin{bmatrix}f_x&0&c_x\\\\0&f_y&c_y\\\\0&0&1\\end{bmatrix},\\quad f_x=f/d_x",
        "code": "`cv2.calibrateCamera` 返回的**第 2 个**值（第 1 个是 `retval`，即重投影误差 RMS）；MATLAB `cameraParams.IntrinsicMatrix`（**是 K 的转置**）",
        "quiz": "把 MATLAB 的 IntrinsicMatrix 不转置直接当 OpenCV 的 K 用，重投影误差会变大吗？"
    },
    {
        "id": "t03",
        "part": "A",
        "group": "畸变",
        "term": "径向畸变",
        "en": "Radial Distortion",
        "prereq": [
            "t02"
        ],
        "plain": "镜头边缘会把直线掰弯：中间鼓出来叫桶形，凹进去叫枕形。",
        "analogy": "方格纸贴在气球上吹气，中间还好，越往边上越歪 —— 所以公式里全是 r²、r⁴、r⁶。",
        "formula": "x_d=x(1+k_1r^2+k_2r^4+k_3r^6),\\quad r^2=x^2+y^2",
        "code": "OpenCV `dist=[k1,k2,p1,p2,k3]`；MATLAB `RadialDistortion=[k1,k2,k3]` + `TangentialDistortion=[p1,p2]`（**顺序不同**）",
        "quiz": "为什么先归一化再套畸变？k₁ < 0 对应桶形还是枕形？"
    },
    {
        "id": "t04",
        "part": "A",
        "group": "标定方法",
        "term": "张正友标定法",
        "en": "Zhang's Method",
        "prereq": [
            "t02",
            "t03"
        ],
        "plain": "用一张平面棋盘格，从不同角度拍十几张，就能把相机参数算出来，不用昂贵的三维标定块。",
        "analogy": "像用一把尺子量十几次同一个物体，每次换个角度，靠多余的约束把误差挤掉。",
        "formula": "\\text{每张图求 }H \\;\\Rightarrow\\; h_1^\\top K^{-\\top}K^{-1}h_2=0,\\; h_1^\\top K^{-\\top}K^{-1}h_1=h_2^\\top K^{-\\top}K^{-1}h_2",
        "code": "`cv2.calibrateCamera` 内部：先 `findHomography` 闭式解初值，再 LM 精化",
        "quiz": "为什么至少需要 3 张不同姿态的图？"
    },
    {
        "id": "t05",
        "part": "A",
        "group": "质量评估",
        "term": "重投影误差",
        "en": "Reprojection Error",
        "prereq": [
            "t04"
        ],
        "plain": "把算出来的三维点按参数投回图像，看它和真实检测到的角点差多远 —— 差得越小，参数越可信。",
        "analogy": "像照着地图走一遍，看终点和实际位置差多少；差得多说明地图画错了。",
        "formula": "E=\\sqrt{\\frac{1}{N}\\sum_{i=1}^{N}\\|\\hat{p}_i-p_i\\|^2}",
        "code": "`cv2.calibrateCamera` 的 `ret`（第 1 个返回值）；MATLAB `cameraParams.ReprojectionErrors`",
        "quiz": "RMS 很小就一定说明参数准吗？（提示：姿态覆盖不足时）"
    },
    {
        "id": "t06",
        "part": "A",
        "group": "标定方法",
        "term": "平面单应性",
        "en": "Homography",
        "prereq": [
            "t01"
        ],
        "plain": "一张平面上的点，投影到另一张平面上的对应关系，用一个 3×3 矩阵就能描述。",
        "analogy": "像把一张纸的照片贴在墙上，四个角一对，整张纸的位置就定死了。",
        "formula": "\\begin{bmatrix}u\\\\v\\\\1\\end{bmatrix}\\sim H\\begin{bmatrix}X\\\\Y\\\\1\\end{bmatrix},\\quad H=K[r_1\\;r_2\\;t]",
        "code": "`cv2.findHomography`；MATLAB `estimateGeometricTransform2D`",
        "quiz": "为什么标定板必须放在平面上，而不是随便一个三维物体？"
    },
    {
        "id": "t19",
        "part": "B",
        "group": "匹配基础",
        "term": "散斑与子集",
        "en": "Speckle Pattern & Subset",
        "prereq": [],
        "plain": "在试件表面喷一层随机黑白点（散斑），在参考图上取一小块窗口（如 41×41 像素）当作「指纹」，去变形后的图里找它挪到了哪。散斑三条底线：随机、对比度足、斑点大小适中 —— 散斑质量直接决定 DIC 的上限。",
        "analogy": "指纹破案：窗口就是从现场揭下来的一小块指纹（灰度分布），变形后的图是人群，要在里面找到「最像」的那个人。",
        "formula": "\\text{子集}=(2M+1)\\times(2M+1)\\ \\text{像素},\\quad \\mathbf{f}=(f_1,f_2,\\ldots,f_n)",
        "code": "自研 `subset.py`（子集提取与可视化）；散斑对比度先拿 `cv2.meanStdDev` / 直方图粗查；Ncorr 的 ROI 与 subset size 设置",
        "quiz": "窗口太大和太小各有什么问题？（提示：太大抹平局部变形，太小指纹不唯一）"
    },
    {
        "id": "t20",
        "part": "B",
        "group": "匹配基础",
        "term": "双线性插值",
        "en": "Bilinear Interpolation",
        "prereq": [
            "t19"
        ],
        "plain": "变形后的子集中心不一定正好落在整数像素上（比如落在 120.6, 87.3），那一位置的灰度就得用周围 4 个整数像素按距离「加权摊」出来。没有插值，亚像素精度根本无从谈起。注意：双线性只是「能用」的下限 —— 它有系统误差，正式跑精度的那一遍要用更高阶插值（如三次卷积 order=3，见 B 流程第 4 步的「坑」）。",
        "analogy": "站在两块地砖交界线上，问你脚下的「地砖颜色」—— 只能按你离每块砖中心的远近按比例混一混。",
        "formula": "f=(1-a)(1-b)\\,f_{00}+a(1-b)\\,f_{10}+(1-a)\\,b\\,f_{01}+ab\\,f_{11}",
        "code": "`cv2.remap` / `cv2.warpAffine` 的插值参数；自研 `warp.py` 要求手写一遍双线性（理解 f00–f11 四角权重）",
        "quiz": "为什么整像素搜索可以不插值、亚像素必须插值？最邻近插值会把误差放大成什么样？"
    },
    {
        "id": "t21",
        "part": "B",
        "group": "匹配基础",
        "term": "整像素与亚像素",
        "en": "Integer & Sub-pixel Displacement",
        "prereq": [
            "t20"
        ],
        "plain": "整像素搜索只能告诉你窗口挪了「3 个像素」，但真实位移可能是 3.42 —— 整数部分靠粗搜索，小数部分靠「把窗口搬到 3 像素处，再用形函数 + 优化微调」，直到打分不再上涨。DIC 敢说 0.01 像素精度，说的就是小数部分。",
        "analogy": "先问「你在哪个路口」（整像素），再问「路口中心往东多少米」（亚像素）—— 两级定位，缺一不可。",
        "formula": "u=u_{\\text{整}}+\\Delta u,\\quad \\Delta u\\in(-1,1)\\ \\text{px}",
        "code": "整像素粗搜可用 `cv2.matchTemplate`；亚像素由 IC-GN 收敛给出（自研 `icgn.py`），收敛判据 `|dp| < tol`",
        "quiz": "为什么亚像素部分不能靠继续加密搜索网格来做？（提示：计算量与精度上限）"
    },
    {
        "id": "t07",
        "part": "B",
        "group": "相关函数",
        "term": "ZNCC",
        "en": "Zero-mean Normalized Cross Correlation",
        "prereq": [
            "t19"
        ],
        "plain": "在参考图上取一个小窗口（子集），到变形图里找「最像」的位置。ZNCC 是打分方法：先把两个窗口各自减掉自己的平均值，再算相关 —— 亮度整体变了也不影响打分。",
        "analogy": "两张透明胶片对着光比花纹：先把各自的底色调一致，再看花纹重合程度。",
        "formula": "C=\\frac{\\sum(f-\\bar f)(g-\\bar g)}{\\sqrt{\\sum(f-\\bar f)^2\\sum(g-\\bar g)^2}}\\in[-1,1]",
        "code": "学习任务：纯 NumPy 手写一个；工程对照 `cv2.matchTemplate(TM_CCOEFF_NORMED)`；Ncorr 内部为 ZNCC/ZNSSD",
        "quiz": "为什么必须减均值？C = 1、0、−1 分别是什么含义？"
    },
    {
        "id": "t08",
        "part": "B",
        "group": "变形描述",
        "term": "形函数",
        "en": "Shape Function",
        "prereq": [
            "t07"
        ],
        "plain": "子集的变形不只是整体挪动，还会转、会拉、会歪。形函数就是描述「小窗口里的每个点怎么跟着动」的数学假设。",
        "analogy": "一小块果冻被推了一把：整体挪了是零阶；同时被拉长、转了角度，是一阶。",
        "formula": "x'=x+u+u_x\\Delta x+u_y\\Delta y,\\;\\; \\mathbf{p}=[u,\\,u_x,\\,u_y,\\,v,\\,v_x,\\,v_y]",
        "code": "一阶 6 参数形函数的 warp；Ncorr 默认一阶",
        "quiz": "什么工况下零阶（纯平移）就够用？什么时候必须上一阶？"
    },
    {
        "id": "t09",
        "part": "B",
        "group": "优化算法",
        "term": "IC-GN",
        "en": "Inverse Compositional Gauss-Newton",
        "prereq": [
            "t08"
        ],
        "plain": "迭代求「最像的位置和变形」的算法。聪明之处：Hessian 矩阵只用参考图算**一次**，之后每轮迭代只重算误差，速度远快于普通高斯-牛顿。",
        "analogy": "下山前先把这座山的坡度表做好（只做一次），之后每步只看自己站在哪，不用重新测绘整座山。",
        "formula": "\\Delta\\mathbf{p}=\\mathbf{H}^{-1}\\sum \\nabla f\\,\\frac{\\partial W}{\\partial \\mathbf{p}}\\,(g-f(W)),\\quad \\mathbf{p}\\leftarrow\\mathbf{p}\\otimes\\Delta\\mathbf{p}",
        "code": "`icgn.py`（本课设核心）；出处 Pan et al., 2013",
        "quiz": "为什么 Hessian 能预计算？（提示：逆组合把 warp 参数化在参考图上）"
    },
    {
        "id": "t10",
        "part": "B",
        "group": "求解策略",
        "term": "种子传播",
        "en": "Reliability-guided Seed Propagation",
        "prereq": [
            "t09"
        ],
        "plain": "先在全场最可靠的一个点上算出变形，把它的结果当作邻居的初值，一圈一圈往外推 —— 每个点都从「已经算好的邻居」出发，几乎不会掉进错误的极值。",
        "analogy": "一颗石子激起涟漪：中心最可信，一圈圈往外扩散，每圈都拿上一圈当初值。",
        "formula": "\\mathbf{p}_0(\\text{邻居})=\\mathbf{p}^{*}(\\text{当前种子})",
        "code": "`seed_propagation.py`；Ncorr 的可靠性引导策略",
        "quiz": "为什么从可靠性最高的点开始？如果按从左到右的固定顺序传播会出什么问题？"
    },
    {
        "id": "t22",
        "part": "C",
        "group": "力学基础",
        "term": "位移与应变",
        "en": "Displacement & Strain",
        "prereq": [],
        "plain": "位移是「这个点挪了多少」，应变是「相邻点挪的量不一样多」—— 材料被拉、压、剪了。整个试件一起平移时，每个点挪得一样多，位移很大但应变为零。DIC 输出的是位移场，最后要的是应变场。记号提醒：工程剪应变 γxy 和导出 CSV 里常见的张量记号 Exy 差一个 2（Exy = γxy / 2）—— 同一个物理量两套数值，交接数据时先问清是哪一种。",
        "analogy": "一列火车出发：每节车厢都往前挪 100 米（位移相同），车厢之间没有互相拉扯（应变为零）；急刹车时前车停后车还在动，车钩受拉 —— 应变只关心「差多少」。",
        "formula": "\\varepsilon_{xx}=\\frac{\\partial u}{\\partial x},\\;\\; \\varepsilon_{yy}=\\frac{\\partial v}{\\partial y},\\;\\; \\gamma_{xy}=\\frac{\\partial u}{\\partial y}+\\frac{\\partial v}{\\partial x}",
        "code": "自研 `strain.py`（位移场差分求应变）；对照 MATLAB `gradient`；注意先去刚体运动（t14）再差分",
        "quiz": "整个试件平移 1 mm，应变是多少？位移场有噪声时，直接差分会发生什么（提示：噪声被放大）？"
    },
    {
        "id": "t23",
        "part": "C",
        "group": "力学基础",
        "term": "主应变",
        "en": "Principal Strain",
        "prereq": [
            "t22"
        ],
        "plain": "同一块材料，换个方向量，应变数值就不一样。其中「拉得最狠的那个方向」上的应变叫第一主应变 —— 它跟坐标系怎么摆无关，是材料自己的量。裂纹开裂方向往往垂直于第一主应变方向。",
        "analogy": "斜着撕开一袋零食最省力 —— 沿「最容易被拉开」的方向用力。主应变就是帮你在所有方向里找出这个「最狠方向」的数学工具。",
        "formula": "\\varepsilon_{1,2}=\\frac{\\varepsilon_{xx}+\\varepsilon_{yy}}{2}\\pm\\sqrt{\\left(\\frac{\\varepsilon_{xx}-\\varepsilon_{yy}}{2}\\right)^2+\\left(\\frac{\\gamma_{xy}}{2}\\right)^2}",
        "code": "`np.linalg.eigh`（对称应变矩阵特征值 = 主应变）；Ncorr / 商用软件输出的 max principal 即第一主应变云图",
        "quiz": "为什么主应变不随坐标系旋转改变？最大剪应变与两个主应变是什么关系（提示：(ε₁−ε₂)/2）？"
    },
    {
        "id": "t11",
        "part": "C",
        "group": "变形度量",
        "term": "变形梯度 F",
        "en": "Deformation Gradient",
        "prereq": [
            "t22"
        ],
        "plain": "描述一小块材料被拉伸、剪切、旋转了多少的矩阵，由相邻点的位移算出来。它是从「位移」通往「应变」的第一步。",
        "analogy": "画在橡胶上的小三角形，拉扯后变成另一个三角形 —— F 就是这两个三角形之间的「变换说明书」。",
        "formula": "\\mathbf{F}=\\frac{\\partial \\mathbf{x}}{\\partial \\mathbf{X}}=\\mathbf{I}+\\frac{\\partial \\mathbf{u}}{\\partial \\mathbf{X}}",
        "code": "`deformation.py`；MATLAB 侧 `triSurfaceDeformation.m`",
        "quiz": "F 里混着刚体旋转，为什么不能直接拿它当应变用？"
    },
    {
        "id": "t12",
        "part": "C",
        "group": "变形度量",
        "term": "Cauchy-Green 张量",
        "en": "Right Cauchy-Green Tensor",
        "prereq": [
            "t11"
        ],
        "plain": "把 F 里的刚体旋转「洗掉」、只留下真正拉伸的那一步。应变从它出发才算得干净。",
        "analogy": "把一块橡皮先转 90° 再拉长 —— C 只关心拉长了多少，不管转没转。",
        "formula": "\\mathbf{C}=\\mathbf{F}^\\top\\mathbf{F},\\qquad \\mathbf{E}=\\tfrac12(\\mathbf{C}-\\mathbf{I})",
        "code": "`deformation.py`：F → C → 主拉伸 λ → Green-Lagrange 应变 E",
        "quiz": "E = 0 时材料一定没变形吗？（提示：纯刚体旋转下 C = I）"
    },
    {
        "id": "t13",
        "part": "C",
        "group": "应变计算",
        "term": "TCPE",
        "en": "Triangular Cosserat Point Elements / 三角面应变（Cosserat 点单元）",
        "prereq": [
            "t12"
        ],
        "plain": "不用逐点差分，而是用三角面片上三个点的位移直接求这一小片的应变 —— 对散斑噪声明显更稳。",
        "analogy": "三脚架：三条腿的位置一定，整个面的姿态和拉伸就完全确定了。",
        "formula": "\\text{三角形三顶点} \\Rightarrow \\mathbf{F} \\Rightarrow \\mathbf{C} \\Rightarrow \\mathbf{E}\\quad(\\text{Solav 2014/2016})",
        "code": "`tcp_strain.py`（核心）；MATLAB 侧 `triSurfaceDeformation.m`",
        "quiz": "为什么三个点就能完全确定这一片面的应变状态？三点近似共线时会出什么问题？"
    },
    {
        "id": "t14",
        "part": "C",
        "group": "误差处理",
        "term": "刚体运动消除",
        "en": "Rigid Body Motion Removal",
        "prereq": [
            "t11"
        ],
        "plain": "试件整体平移、整体旋转都不是变形。先把这部分「整体运动」估计出来减掉，剩下的才是真正的应变。",
        "analogy": "拍照时手抖了 —— 人没动，照片糊了。先把「手抖」这个整体运动估计出来减掉。",
        "formula": "\\min_{\\mathbf{R},\\mathbf{t}}\\ \\|\\mathbf{U}-(\\mathbf{R}\\mathbf{X}+\\mathbf{t})\\|,\\quad \\text{SVD 求最优刚体变换}",
        "code": "`rbm.py`；MATLAB 侧 `rigidTransformation.m`",
        "quiz": "为什么用 SVD 能求最优刚体变换？如果实验夹持端完全固定，还需要这一步吗？"
    },
]
