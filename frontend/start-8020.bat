@echo off
setlocal
set "PY=C:\Python313\python.exe"
if not exist "%PY%" set "PY=C:\ProgramData\Anaconda3\python.exe"
if not exist "%PY%" (
  echo Python bulunamadi.
  pause
  exit /b 1
)
cd /d D:\web\pcpos-web\frontend
"%PY%" local_server.py
endlocal
