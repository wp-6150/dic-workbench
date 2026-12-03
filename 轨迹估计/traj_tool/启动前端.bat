@echo off
cd /d "%~dp0"

py -3.11 -c "import cv2, numpy" >nul 2>nul
if not errorlevel 1 goto use_py
python -c "import cv2, numpy" >nul 2>nul
if not errorlevel 1 goto use_python
echo.
echo [!] Python 3.11 with opencv-python / numpy was not found.
echo     Install them, or run: py -3.11 frontend.py
echo.
pause
exit /b 1

:use_py
py -3.11 frontend.py
goto end

:use_python
python frontend.py

:end
echo.
echo ---- exit code: %ERRORLEVEL% ----
pause
