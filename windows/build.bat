@echo off
rem Builds dist\SalahWidget-Windows.exe. Needs Python 3.10 or newer (64-bit) from python.org.
setlocal
cd /d "%~dp0"
rem Set PYTHON first to choose one yourself.
set "PY=py -3"
where py >nul 2>nul || set "PY=python"
if defined PYTHON set PY="%PYTHON%"
if not exist build\venv\Scripts\python.exe %PY% -m venv build\venv || exit /b 1
build\venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check "pyinstaller>=6.11,<7" || exit /b 1
build\venv\Scripts\python.exe -m PyInstaller --noconfirm --clean salah_widget.spec || exit /b 1
echo.
echo Done: %~dp0dist\SalahWidget-Windows.exe
