@echo off
setlocal
pushd "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -I -B -X utf8 server.py --open
    goto finished
)
for %%V in (3.14 3.13 3.12) do (
    py -%%V -I -B -V >nul 2>&1
    if not errorlevel 1 (
        py -%%V -I -B -X utf8 server.py --open
        goto finished
    )
)
python -I -B -X utf8 server.py --open
:finished
set "result=%errorlevel%"
popd
if not "%result%"=="0" (
    echo Could not start Codex Meter. Please check Python 3.12-3.14 and see README.md.
    pause
)
exit /b %result%
