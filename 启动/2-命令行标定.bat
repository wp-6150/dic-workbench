@echo off
chcp 65001 >nul
setlocal
rem ====================================================================
rem  命令行标定：把会话文件夹拖到这个 .bat 上，或运行后粘贴路径
rem  板参数必须与手上的板一致（下面三行）
rem ====================================================================
rem  这块板是 calib.io 9x12、方格 8 mm -> 内角点 11x8
set COLS=11
set ROWS=8
set SQUARE=8

set "SESS=%~1"
if "%SESS%"=="" set /p SESS=会话文件夹路径（含 raw\left 与 raw\right）: 
if "%SESS%"=="" (
  echo [!] 没给会话文件夹
  pause
  exit /b 1
)
echo.
echo ---- 板：%COLS% x %ROWS% 内角点，方格 %SQUARE% mm ----
echo ---- 会话：%SESS%
echo.
py -3.11 "%~dp0..\标定\calib_cli.py" --session "%SESS%" --cols %COLS% --rows %ROWS% --square %SQUARE%
echo.
echo ---- exit code: %ERRORLEVEL% ----
pause
