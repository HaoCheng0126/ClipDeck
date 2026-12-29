@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if exist "runtime\python.exe" (
    "runtime\python.exe" -B -u -X utf8 "core\server.py" %*
    goto done
)
if not exist "run.py" (
    echo Please fully extract the ClipDeck archive before starting.
    pause
    exit /b 1
)
where py.exe >nul 2>nul
if not errorlevel 1 (
    py -3 -X utf8 -B run.py %*
) else (
    python -X utf8 -B run.py %*
)
:done
if errorlevel 1 (
    echo Please check the message above. Use the Windows x64 package for a bundled runtime.
    pause
    exit /b 1
)
exit /b 0
