@echo off
setlocal
cd /d "%~dp0"
title MeetingLens
if exist ".venv-lens\Scripts\python.exe" goto install
echo Setting up a separate Python environment for MeetingLens...
where py >nul 2>nul
if errorlevel 1 goto direct
py -3.12 -m venv .venv-lens
if not errorlevel 1 goto install
py -3.11 -m venv .venv-lens
if not errorlevel 1 goto install
:direct
python -m venv .venv-lens
if errorlevel 1 goto fail
:install
if exist ".venv-lens\lens-installed-v1" goto run
echo Installing the local transcription app. This can take a few minutes.
".venv-lens\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements-studio.txt
if errorlevel 1 goto fail
echo ready>".venv-lens\lens-installed-v1"
:run
".venv-lens\Scripts\python.exe" src\meetinglens.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Check the error above. MeetingLens needs 64-bit Python 3.11 or 3.12 and internet for initial setup.
pause
exit /b 1
