@echo off
setlocal

set PYTHON_EXE=C:\Python313\python.exe
set SERVER_PY=D:\web\pcpos-web\frontend\local_server.py
set URL=http://127.0.0.1:8020/license-payment.html

for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8020" ^| findstr "LISTENING"') do set PID=%%a

if not defined PID (
  echo PCPOS local server baslatiliyor...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%PYTHON_EXE%' -ArgumentList '%SERVER_PY%' -WindowStyle Normal"
  timeout /t 2 >nul
)

start "" "%URL%"
endlocal
