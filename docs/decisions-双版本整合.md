# 双版本整合决策（2026-12-19）

## 背景

对照版本 B（DIC工作平台.exe，Python 3.13）与本项目版本 A（DIC工具.exe，Python 3.11.9，对应 v1.3.0）
逐项对照后确认：很多页面只是同一件事的不同表达。相机标定页对应现有单目标定/双目标定实验，
实验数据/验收成果对应现有数据/结论页；真正多出来的是独立的角点识别工具和资料库；资料库可以改造成
三个人各自提交的提交区。本记录只记决定和落点，不写操作步骤（操作说明只在根目录 使用说明.md）。

## 决定与落点

1. **实验顺序**：角点识别作为实验一，原单目标定/双目标定/轨迹追踪顺延为实验二/三/四。
   - 数据：`data/labs.json` 四块实验；`scripts/migrate_lab_order.py` 迁移旧库。
   - 报告：`app/static/report/lab1.html` 新增角点默认稿；原 lab1→lab2、lab2→lab3、lab3→lab4，
     标题、图号与正文引用一起顺延。
   - 路由：`app/static/js/app.js` 的 `VIEW_ALIAS.calib` 指向实验二；`handout.js`、`handout-exp.js`、
     `app-labs.js` 支持 lab1–lab4。
2. **角点识别**：移植 B 的角点检测与位移算法到 `app/corner_core.py` 与 `app/api_corner.py`
   （只读图片、内存计算、不写盘、不碰数据库；经典检测失败回退 SB；CLAHE 可选；最多 120 张/单张 40 MB/
   合计 300 MB）。B 原来算完不落实验记录；本项目补了前端“保存到实验记录”，写入实验一的数据与结果。
3. **相机参数**：B 存浏览器 localStorage；本项目按批准改成服务端文件 `data/calib_camera_params.json`，
   接口 `GET/PUT /api/calib-params`，前端 `app/static/js/app-calib-params.js` 只挂到实验二、实验三的
   工具页。像元大小按 靶面宽(mm) ÷ 分辨率宽(px) × 1000 自动算；传感器靶面常用尺寸下拉可改。
4. **三人提交区**：不搬 B 的 18 份现成资料；新增 `app/api_submit.py` 与 `app/static/js/app-submit.js`。
   固定三栏，姓名保存在 `data/submit_members.json`；文件按位置存在 `提交区/slot1..slot3`；
   不用登录；单文件 ≤ 50 MB，扩展名白名单；第一版不开放删除。
5. **保留不动的部分**：三实验已有报告与结论编辑、轨迹页较新实现、导出与照片打包、更新机制、
   本地只绑定 127.0.0.1、无登录、浅/深主题、单份使用说明。
6. **明确不引入**：分享接口 `api_share`、`_wmi.pyd`、`更新失败诊断.ps1`、B 的 Python 3.13 运行时与
   bytecode、B 的 18 份资料文件、B 的工程页面整套布局。

## 校验

- 全量验收：`.venv/Scripts/python.exe scripts/accept.py`，12 条验收句全部通过。
- 接口快照：`scripts/snapshot_api.py --write` 更新为 54 条路由 / 26 个 GET 接口。
- 角点核心：`scripts/test_corner.py` 用合成棋盘格验证 2/2 检出与位移。
- 真浏览器（无头 Edge + 临时数据根）：四实验页、三人提交区、角点分析并保存到实验记录、
  相机参数保存、三人姓名与文件上传均通过，控制台零报错。
- 备份与台账：`out/迭代44-双版本整合/backup/`、`out/迭代44-双版本整合/台账.md`。
