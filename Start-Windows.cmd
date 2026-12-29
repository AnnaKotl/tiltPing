@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "VENV=%LOCALAPPDATA%\tiltPing Desktop\venv"
if not exist "%VENV%\Scripts\python.exe" (
    py -3 -I -c "import sys;sys.exit(sys.version_info < (3,11))" || goto python
    py -3 -I -m venv "%VENV%" || goto fail
)
fc /b "desktop\requirements.txt" "%VENV%\installed.txt" >nul 2>&1
if errorlevel 1 (
    "%VENV%\Scripts\python.exe" -I -m pip --isolated install --disable-pip-version-check --only-binary=:all: --no-binary=pyaes -r "desktop\requirements.txt" || goto fail
    copy /y "desktop\requirements.txt" "%VENV%\installed.txt" >nul || goto fail
)
start "" "%VENV%\Scripts\pythonw.exe" -E -s desktop_app.py
exit /b 0
:python
echo Install Python 3.13 x64 with the py launcher from python.org and try again.
pause
exit /b 1
:fail
echo Setup failed. Check your connection and the error above.
pause
exit /b 1
