@echo off
setlocal DisableDelayedExpansion
pushd "%~dp0"
if errorlevel 1 exit /b 1
if not exist "%~dp0web\src\locales\en.json" (
    >&2 echo Missing required UI catalog for en: web/src/locales/en.json
    popd
    exit /b 2
)
if not exist "%~dp0web\src\locales\ru.json" (
    >&2 echo Missing required UI catalog for ru: web/src/locales/ru.json
    popd
    exit /b 2
)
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
"node" "%~dp0web\scripts\check-catalogs.mjs"
set "PROJECT_EXIT_CODE=%ERRORLEVEL%"
if not "%PROJECT_EXIT_CODE%"=="0" goto build_done
"%PROJECT_PYTHON%" %PROJECT_PYTHON_FLAGS% "%~dp0scripts\build_product.py"
set "PROJECT_EXIT_CODE=%ERRORLEVEL%"
:build_done
popd
exit /b %PROJECT_EXIT_CODE%
:python_missing
>&2 echo Python is unavailable. Install Python 3.10+ or create .venv in the project.
popd
exit /b 9009
