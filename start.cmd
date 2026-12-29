@echo off
setlocal
cd /d "%~dp0"
if not exist runtime (
    uv run --no-project --python 3.12 --with cmake build_runtime.py || goto failed
)
if not exist .venv\Scripts\python.exe (
    uv venv --python 3.12 .venv || goto failed
)
fc /b requirements.txt .venv\installed.txt >nul 2>&1
if errorlevel 1 (
    uv pip install --python .venv\Scripts\python.exe --torch-backend cpu -r requirements.txt || goto failed
    copy /y requirements.txt .venv\installed.txt >nul
)
.venv\Scripts\python.exe -B server.py %* || goto failed
exit /b 0
:failed
echo Startup failed. See the error above.
if not defined CI pause
exit /b 1
