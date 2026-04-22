from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limit import get_client_key, rate_limiter
from app.core.security import verify_request_signature
from app.db import get_db
from app.models import License, LicenseStatus, Product
from app.schemas import VerifyByIdentityRequest, VerifyLicenseRequest, VerifyLicenseResponse
from app.services.license_service import verify_license, verify_license_by_identity

router = APIRouter(prefix="/license", tags=["License"])


@router.post("/verify-license", response_model=VerifyLicenseResponse)
async def verify_license_endpoint(
    request: Request,
    payload: VerifyLicenseRequest,
    db: Session = Depends(get_db),
    x_signature: str | None = Header(default=None),
    x_timestamp: str | None = Header(default=None),
):
    client_key = get_client_key(request)
    rate_limiter.check(client_key)

    if not x_signature or not x_timestamp:
        raise HTTPException(status_code=400, detail="İmza başlıkları eksik")

    raw_body = await request.body()
    if not verify_request_signature(raw_body, x_timestamp, x_signature, settings.verify_license_signing_secret):
        raise HTTPException(status_code=401, detail="İmza doğrulanamadı")

    valid, message, lic = verify_license(
        db=db,
        license_key=payload.license_key,
        hwid=payload.hwid,
        app_version=payload.app_version,
        ip_address=request.client.host if request.client else "",
    )
    if not lic:
        return VerifyLicenseResponse(valid=False, status="not_found", message=message)

    product_name = None
    if lic.product_id:
        product = db.query(Product).filter(Product.id == lic.product_id).first()
        product_name = product.name if product else None

    return VerifyLicenseResponse(
        valid=valid,
        status=lic.status.value,
        message=message,
        expires_at=lic.expires_at,
        customer_name=lic.customer.company_name if lic.customer else None,
        product_name=product_name,
        tenant_id=lic.customer_id,
        license_key=lic.license_key,
    )


@router.post("/verify-by-identity", response_model=VerifyLicenseResponse)
async def verify_by_identity_endpoint(
    request: Request,
    payload: VerifyByIdentityRequest,
    db: Session = Depends(get_db),
    x_signature: str | None = Header(default=None),
    x_timestamp: str | None = Header(default=None),
):
    client_key = get_client_key(request)
    rate_limiter.check(client_key)

    if not x_signature or not x_timestamp:
        raise HTTPException(status_code=400, detail="İmza başlıkları eksik")

    raw_body = await request.body()
    if not verify_request_signature(raw_body, x_timestamp, x_signature, settings.verify_license_signing_secret):
        raise HTTPException(status_code=401, detail="İmza doğrulanamadı")

    valid, message, lic, resolved_license_key = verify_license_by_identity(
        db=db,
        identity_no=payload.identity_no,
        hwid=payload.hwid,
        app_version=payload.app_version,
        ip_address=request.client.host if request.client else "",
    )
    if not lic:
        return VerifyLicenseResponse(valid=False, status="not_found", message=message)

    product_name = None
    if lic.product_id:
        product = db.query(Product).filter(Product.id == lic.product_id).first()
        product_name = product.name if product else None

    return VerifyLicenseResponse(
        valid=valid,
        status=lic.status.value,
        message=message,
        expires_at=lic.expires_at,
        customer_name=lic.customer.company_name if lic.customer else None,
        product_name=product_name,
        tenant_id=lic.customer_id,
        license_key=resolved_license_key or lic.license_key,
    )


@router.post("/activate/{license_key}")
def activate_license(license_key: str, db: Session = Depends(get_db)):
    row = db.query(License).filter(License.license_key == license_key).first()
    if not row:
        raise HTTPException(status_code=404, detail="Lisans bulunamadı")
    row.status = LicenseStatus.ACTIVE
    db.commit()
    return {"ok": True, "license_key": license_key, "status": row.status.value}
