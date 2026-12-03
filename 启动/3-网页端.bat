@echo off
chcp 65001 >nul
cd /d "%~dp0..\采集台"
py -3.11 -c "import cv2, numpy, flask" >nul 2>nul
if not errorlevel 1 goto use_py
python -c "import cv2, numpy, flask" >nul 2>nul
if not errorlevel 1 goto use_python
echo.
echo [!] Python 3.11 with opencv-python / numpy / flask was not found.
echo.
pause
exit /b 1
:use_py
py -3.11 web_capture.py --auto --host 127.0.0.1
goto end
:use_python
python web_capture.py --auto --host 127.0.0.1
:end
echo.
echo ---- exit code: %ERRORLEVEL% ----
pause
