@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv-desktop\Scripts\python.exe" python -m venv .venv-desktop
if errorlevel 1 goto failed
echo [1/2] 安装/检查运行和打包依赖 ...
".venv-desktop\Scripts\python.exe" -m pip install --cache-dir .cache\pip -r requirements.txt pyinstaller==6.21.0
if errorlevel 1 goto failed
set "TIMETRACE_BUILD_TAG=desktop-%RANDOM%-%RANDOM%"
echo [2/2] 开始打包（约 1-3 分钟）...
".venv-desktop\Scripts\python.exe" -m PyInstaller TimeTrace.spec --distpath "dist\%TIMETRACE_BUILD_TAG%" --workpath "build\%TIMETRACE_BUILD_TAG%"
if errorlevel 1 goto failed
echo.
".venv-desktop\Scripts\python.exe" packaging\build_setup.py "dist\%TIMETRACE_BUILD_TAG%\TimeTrace-Desktop.exe"
if errorlevel 1 goto failed
echo 已生成安装包并完成隔离自检。
echo 完成！产物在 dist\%TIMETRACE_BUILD_TAG%\TimeTrace-Desktop.exe
echo 请先退出托盘，再运行同目录的 TimeTrace-Setup 安装包，升级时选择原程序目录。
echo 数据保存在程序旁的 data 文件夹；读取旧数据时请保留它的位置。
pause
exit /b 0
:failed
echo 构建失败，请检查上方错误信息。
pause
exit /b 1
