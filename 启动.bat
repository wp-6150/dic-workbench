@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

title DIC 课设工作台

echo.
echo ==============================================================
echo   DIC 课设工作台（相机标定 + DIC 引擎 + 后处理 三个部分）
echo   双击即用。启动后按提示的地址打开浏览器页面。
echo   关闭本窗口 = 关闭工作台。
echo ==============================================================

set "PY=%~dp0.venv\Scripts\python.exe"

if not exist "%PY%" (
  echo [.] 第一次运行，正在准备工作环境（只做一次，请稍等）...
  py -3 -m venv "%~dp0.venv" || python -m venv "%~dp0.venv"
  if not exist "%PY%" (
    echo.
    echo [x] 准备失败：这台电脑没有装 Python 或版本太旧。
    echo     下一步这样做：
    echo     1. 打开浏览器访问 https://www.python.org/downloads/
    echo        （或国内镜像 https://mirrors.huaweicloud.com/python/）
    echo     2. 下载并安装 Python 3.11 / 3.12 / 3.13 任意一个，
    echo        安装时务必勾选「Add Python to PATH」
    echo     3. 装好后，再双击一次本脚本即可。
    pause
    exit /b 1
  )
  echo [.] 在线安装依赖（清华源）...
  "%PY%" -m pip install -q -i https://pypi.tuna.tsinghua.edu.cn/simple ^
      fastapi uvicorn python-multipart
  if errorlevel 1 (
    echo [!] 在线安装失败（可能没联网），改用文件夹自带的离线安装包 wheels\ ...
    "%PY%" -m pip install -q --no-index --find-links "%~dp0wheels" ^
        fastapi uvicorn python-multipart
    if errorlevel 1 (
      echo.
      echo [x] 离线安装也失败。最常见原因：这台电脑的 Python 不是 64 位，
      echo     或版本不在 3.11 / 3.12 / 3.13 之内。
      echo     下一步这样做：
      echo     1. 按 Win+R，输入 cmd 回车，再输入 python --version 看版本
      echo     2. 版本不对就按上面的地址重装一个，装时勾选「Add Python to PATH」
      echo     3. 装好后删掉本文件夹里的 .venv 文件夹，再双击本脚本
      pause
      exit /b 1
    )
  )
  echo [ok] 依赖就绪。
)

"%PY%" "%~dp0app\server.py" --host 127.0.0.1 %*
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
  echo.
  echo [x] 服务异常退出（退出码 %RC%）。常见原因：
  echo     · 提示端口被占用  -^>  换一个端口：启动.bat --port 8123
  echo     · 其他报错        -^>  截图这个黑窗口，发给小组同学或 AI 帮忙看
  echo.
  pause
)
endlocal
