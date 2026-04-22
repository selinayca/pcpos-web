import sys

sys.path.insert(0, r"D:\web\pcpos-web\backend\_libs")
sys.path.insert(0, r"D:\web\pcpos-web\backend")

import uvicorn  # type: ignore


if __name__ == "__main__":
    uvicorn.run("mock_api:app", host="0.0.0.0", port=8010, app_dir=r"D:\web\pcpos-web\backend")

