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
echo 命令行采集：空格拍一对，q 结束。每拍完一对把手拿开、停 1 秒。
echo.
%PY% pair_capture_v8.py --auto
echo.
echo ---- exit code: %ERRORLEVEL% ----
pause
