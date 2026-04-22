from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import License, LicenseStatus, Product, ResellerProfile, User
from app.routers.deps import require_admin

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/dashboard")
def dashboard(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    return {
        "reseller_count": db.query(ResellerProfile).count(),
        "product_count": db.query(Product).count(),
        "active_license_count": db.query(License).filter(License.status == LicenseStatus.ACTIVE).count(),
        "expired_license_count": db.query(License).filter(License.status == LicenseStatus.EXPIRED).count(),
    }


@router.post("/jobs/expire-licenses")
def expire_licenses(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    now = datetime.utcnow()
    rows = db.query(License).filter(License.expires_at < now, License.status == LicenseStatus.ACTIVE).all()
    for row in rows:
        row.status = LicenseStatus.EXPIRED
    db.commit()
    return {"updated": len(rows)}

