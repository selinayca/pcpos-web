from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Customer, Product, ResellerProfile
from app.routers.deps import require_reseller
from app.schemas import CreateCustomerRequest, CreateLicenseRequest, LicenseSummary
from app.services.license_service import create_license

router = APIRouter(prefix="/reseller", tags=["Reseller"])


@router.post("/customers")
def create_customer(
    payload: CreateCustomerRequest,
    db: Session = Depends(get_db),
    user=Depends(require_reseller),
):
    if not user.reseller_profile:
        raise HTTPException(status_code=400, detail="Bayi profili tanımlı değil")

    row = Customer(
        reseller_id=user.reseller_profile.id,
        company_name=payload.company_name,
        contact_name=payload.contact_name,
        email=payload.email,
        phone=payload.phone,
        tc_no=(payload.tc_no or "").strip(),
        tax_no=(payload.tax_no or "").strip(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "company_name": row.company_name}


@router.post("/licenses", response_model=LicenseSummary)
def issue_license(
    payload: CreateLicenseRequest,
    db: Session = Depends(get_db),
    user=Depends(require_reseller),
):
    profile: ResellerProfile | None = user.reseller_profile
    if not profile:
        raise HTTPException(status_code=400, detail="Bayi profili tanımlı değil")

    customer = db.query(Customer).filter(Customer.id == payload.customer_id, Customer.reseller_id == profile.id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Müşteri bulunamadı")

    product = db.query(Product).filter(Product.id == payload.product_id, Product.is_active.is_(True)).first()
    if not product:
        raise HTTPException(status_code=404, detail="Ürün bulunamadı")

    starts_at = payload.starts_at or datetime.utcnow()
    lic = create_license(db=db, product=product, customer=customer, reseller_id=profile.id, cycle=payload.cycle, starts_at=starts_at)
    return LicenseSummary(
        id=lic.id,
        license_key=lic.license_key,
        status=lic.status.value,
        expires_at=lic.expires_at,
        customer_name=customer.company_name,
    )
