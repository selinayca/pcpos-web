param(
  [string]$ProjectRoot = 'D:\web\pcpos-web\backend'
)

Set-Location $ProjectRoot
if (!(Test-Path .venv)) {
  python -m venv .venv
}

.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8010 --reload
