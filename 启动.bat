@echo off
setlocal
cd /d "%~dp0"
title DIC 课设工作台

set "PY=%~dp0.venv\Scripts\python.exe"

if not exist "%PY%" (
  echo [.] 第一次运行：正在准备运行环境（只做这一次，请稍候）...
  py -3 -m venv "%~dp0.venv" || python -m venv "%~dp0.venv"
  if not exist "%PY%" (
    echo.
    echo [x] 准备失败：这台电脑可能没装 Python，或者版本太旧。
    echo     请先安装 Python 3.11 / 3.12 / 3.13，安装时勾选 Add Python to PATH，
    echo     装好后再双击一次本文件。
    pause
    exit /b 1
  )
  echo [.] 正在安装依赖（清华源，约一分钟）...
  "%PY%" -m pip install -q -i https://pypi.tuna.tsinghua.edu.cn/simple fastapi uvicorn python-multipart
  if errorlevel 1 (
    echo [!] 联网安装没成功，改用文件夹里自带的离线安装包 ...
    "%PY%" -m pip install -q --no-index --find-links "%~dp0wheels" fastapi uvicorn python-multipart
    if errorlevel 1 (
      echo.
      echo [x] 依赖安装失败。请检查网络后重试，或把报错截图发给同学。
      pause
      exit /b 1
    )
  )
  echo [ok] 运行环境准备好了。
)

rem 运行环境有了就不再在这里跑服务：交给免窗口启动器——后台拉起工作台，自己打开浏览器操作页面。
start "" wscript //nologo "%~dp0启动-DIC.vbs"
endlocal
