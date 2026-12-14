@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
python -c "import sys;sys.exit(sys.version_info[:2] != (3,11))" >nul 2>&1
if not errorlevel 1 (
    python -X utf8 tools\check_offline.py
) else (
    py -3.11 -X utf8 tools\check_offline.py
)
set "check_result=%errorlevel%"
popd
if not "%check_result%"=="0" echo Check failed. Requires Windows x64 and Python 3.11 x64. See the message above.
if /I not "%~1"=="--no-pause" pause
exit /b %check_result%
