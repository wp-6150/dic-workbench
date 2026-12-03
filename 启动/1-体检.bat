@echo off
chcp 65001 >nul
cd /d "%~dp0..\采集台"
py -3.11 -c "import cv2, numpy" >nul 2>nul
if not errorlevel 1 goto use_py
python -c "import cv2, numpy" >nul 2>nul
if not errorlevel 1 goto use_python
echo.
echo [!] 没找到带 opencv 的 Python 3.11
echo.
pause
exit /b 1
:use_py
set PY=py -3.11
goto run
:use_python
set PY=python
:run
%PY% pair_capture_v8.py --auto --probe
echo.
echo ---- exit code: %ERRORLEVEL% ----
echo    0=通过  2=打不开  3=分辨率  4=编码  5=回读  6=帧率  7=亮度  8=左右确认
pause
