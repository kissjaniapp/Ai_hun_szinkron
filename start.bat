@echo off
cd /d "%~dp0"
set "PATH=%~dp0ffmpeg;%PATH%"
set "HF_HOME=%~dp0Models"
set "TTS_HOME=%~dp0Models"
if not exist ".venv\Scripts\python.exe" (
 py -3.11 -m venv .venv || goto fail
 .venv\Scripts\python.exe -m pip install --upgrade pip || goto fail
 .venv\Scripts\python.exe -m pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cpu || goto fail
)
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto fail
.venv\Scripts\python.exe -m pip install --no-deps resemblyzer==0.1.4 || goto fail
.venv\Scripts\python.exe app.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo Hiba. Python 3.11 es internetkapcsolat szukseges az elso inditashoz.
pause
exit /b 1
