@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0"
if errorlevel 1 exit /b 1
set "PROJECT_PYTHON="
set "PROJECT_PYTHON_FLAGS="
if exist "%~dp0.venv\Scripts\python.exe" set "PROJECT_PYTHON=%~dp0.venv\Scripts\python.exe"
if defined PROJECT_PYTHON goto python_ready
where python >nul 2>nul
if not errorlevel 1 set "PROJECT_PYTHON=python"
if defined PROJECT_PYTHON goto python_ready
where py >nul 2>nul
if errorlevel 1 goto python_missing
set "PROJECT_PYTHON=py"
set "PROJECT_PYTHON_FLAGS=-3"
:python_ready
"%PROJECT_PYTHON%" %PROJECT_PYTHON_FLAGS% "-m" "bioimage_agent" "mcp" "--transport" "stdio" %*
set "PROJECT_EXIT_CODE=%ERRORLEVEL%"
popd
exit /b %PROJECT_EXIT_CODE%
:python_missing
>&2 echo Python is unavailable. Install Python 3.10+ or create .venv in the project.
popd
exit /b 9009
