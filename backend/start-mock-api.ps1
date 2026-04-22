$env:PYTHONPATH = "D:\web\pcpos-web\backend\_libs"
& "C:\ProgramData\Anaconda3\python.exe" -m uvicorn mock_api:app --host 0.0.0.0 --port 8010 --app-dir D:\web\pcpos-web\backend

