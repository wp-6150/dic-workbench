@echo off
rem ===========================================================================
rem  DIC课设工作台 · 一键补证据（迭代 07）
rem
rem  用法：双击本文件，或在工作台「终端窗」里敲它的完整路径。
rem  它依次跑三条自检命令，并把**同一份输出**写进
rem  evidence\自检输出.txt，跑完屏幕上会回显 —— 把那个 txt 发回来即可。
rem
rem  背景：本机 DSH 的 pwsh 工具被 ACL 挡住（SetNamedSecurityInfoW failed），
rem  所以「跑一遍」这件事只能由人在工作台终端窗里按一次。
rem ===========================================================================
chcp 65001 >nul
setlocal
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
set "PY=%CD%\.venv\Scripts\python.exe"
set "NODE=C:\Users\admin\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\node\bin\node.exe"
set "LOG=%~dp0自检输出.txt"

echo ============================================================ > "%LOG%"
echo  DIC课设工作台 · 自检输出                                    >> "%LOG%"
echo  生成时间: %DATE% %TIME%                                     >> "%LOG%"
echo  工作目录: %CD%                                              >> "%LOG%"
echo ============================================================ >> "%LOG%"

echo.
echo === 0/3 环境 ===
if not exist "%PY%" (
  echo [停] 找不到 .venv 里的 python: %PY%
  echo [停] 先双击项目根目录的 启动.bat 建一次 venv，再跑本脚本。
  echo [停] 找不到 .venv 的 python: %PY% >> "%LOG%"
  echo.
  pause
  exit /b 2
)
echo python: %PY%
echo python: %PY% >> "%LOG%"
if exist "%NODE%" (echo node:   %NODE%) else (echo node:   用 PATH 里的 node)
if exist "%NODE%" (echo node:   %NODE% >> "%LOG%") else (echo node:   PATH 里的 node >> "%LOG%")

echo.
echo === 1/3 端到端自检 smoke_api.py  （期望：FAIL 0） ===
echo. >> "%LOG%"
echo === 1/3 smoke_api.py  ^(期望 FAIL 0^) === >> "%LOG%"
"%PY%" scripts\smoke_api.py >> "%LOG%" 2>&1
echo [smoke_api.py 退出码=%ERRORLEVEL%]
echo [smoke_api.py 退出码=%ERRORLEVEL%] >> "%LOG%"

echo.
echo === 2/3 评分引擎单测 test_learn.py  （期望：退出码 0） ===
echo. >> "%LOG%"
echo === 2/3 test_learn.py  ^(期望 退出码 0^) === >> "%LOG%"
"%PY%" scripts\test_learn.py >> "%LOG%" 2>&1
echo [test_learn.py 退出码=%ERRORLEVEL%]
echo [test_learn.py 退出码=%ERRORLEVEL%] >> "%LOG%"

echo.
echo === 3/3 公式渲染 check_formulas.js  （期望：23 条全过） ===
echo. >> "%LOG%"
echo === 3/3 check_formulas.js  ^(期望 23 条全过^) === >> "%LOG%"
if exist "%NODE%" (
  "%NODE%" scripts\check_formulas.js >> "%LOG%" 2>&1
) else (
  node scripts\check_formulas.js >> "%LOG%" 2>&1
)
echo [check_formulas.js 退出码=%ERRORLEVEL%]
echo [check_formulas.js 退出码=%ERRORLEVEL%] >> "%LOG%"

echo. >> "%LOG%"
echo --- 跑完了。请把这一份文件发回来（或者直接说一声「跑完了」）--- >> "%LOG%"

echo.
echo ---------- 下面是刚才写进文件的内容 ----------
type "%LOG%"
echo ============================================================
echo  跑完了。输出同时写进了：
echo    %LOG%
echo  把那个 txt 发回来，就能把「未闭环」里第一条关掉。
echo  （第 2、3 条 —— 4 档断点截图与深浅主题对照 —— 要另外手动截图。）
echo ============================================================
echo.
pause
endlocal
