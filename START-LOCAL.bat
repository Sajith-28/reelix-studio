@echo off
title REELIX Studio
cd /d "%~dp0"
set "NoDefaultCurrentDirectoryInExePath="
set "PATH=%PATH%;%SystemRoot%\System32;C:\ffmpeg\bin"

if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo A new .env file was created. Paste your API keys in it, save, close Notepad, and REELIX will start.
  start /wait notepad ".env"
)

ffmpeg -version >nul 2>nul || (echo FFmpeg is missing. Install it with:  winget install Gyan.FFmpeg & pause & exit /b 1)

python -c "import fastapi, uvicorn, multipart, dotenv, httpx, groq, numpy, cv2, PIL, onnxruntime" 2>nul || python -m pip install -r backend\requirements.txt
if not exist "frontend\node_modules" (pushd frontend & call npm install & popd)

start "REELIX backend" cmd /k "cd /d "%~dp0backend" && python -m uvicorn main:app --host 127.0.0.1 --port 8001"
start "REELIX editor" cmd /k "cd /d "%~dp0frontend" && npm run dev -- --open"
