"""轨迹估计程序（单标记点双目三角化）内部包。

模块划分与需求文档 §2 的功能编号一一对应：

    inputs.py    F1  输入装配、哈希、时间戳与缺帧校验
    detect.py    F2  目标检测与亚像素质心定位（检测器插件式）
    track.py     F3  跨帧持续跟踪、跳变与重捕
    geometry.py  F4/F5 极线校验、三角化、重投影、双坐标系输出
    timeline.py  F6  时间轴、断段、差分速度
    viz.py       F7  质量图与轨迹图（仅 OpenCV 绘制）
    report.py    F7  report.md / summary.json
    pipeline.py  主流程编排
    selftest.py  自检（不依赖外部标定文件的数学闭环 + 检测器精度复核）

约定：任何可调阈值只能来自 config/default.json（或 --config 覆盖），
代码里出现的数值字面量仅限结构性常量（0/1/2/255、数组维度、格式串）。
"""

__version__ = "1.0.0"
__schema__ = "traj-estimate/1"
