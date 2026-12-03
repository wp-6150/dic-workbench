@echo off
chcp 65001 >nul
cd /d "%~dp0..\采集台"
rem =====================================================================
rem  一个入口：拍照页 + 数据处理页 + 标定，全在一个 Python 进程里
rem    拍照     http://127.0.0.1:8321
rem    数据处理 http://127.0.0.1:8321/process
rem =====================================================================
py -3.11 -c "import cv2, numpy, flask" >nul 2>nul
if errorlevel 1 (
  echo.
  echo [!] 没找到带 opencv-python / numpy / flask 的 Python 3.11
  echo     装一次：py -3.11 -m pip install opencv-python numpy flask
  echo.
  pause
  exit /b 1
)
echo.
echo ---- 拍照 + 数据处理（同一个 Python 进程）----
echo    拍照     http://127.0.0.1:8321
echo    数据处理 http://127.0.0.1:8321/process
echo.
py -3.11 web_capture.py --auto --host 127.0.0.1
echo.
echo ---- exit code: %ERRORLEVEL% ----
pause
