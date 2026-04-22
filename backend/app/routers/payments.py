from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import verify_request_signature
from app.db import get_db
from app.models import Customer, License, LicenseStatus, Payment, Product

router = APIRouter(prefix="/payments", tags=["Payments"])


class LicenseQuoteResponse(BaseModel):
    ok: bool
    identity_no: str
    customer_name: str
    license_key: str
    current_status: str
    expires_at: datetime | None
    monthly_price: float
    yearly_price: float


class LicensePaymentCompleteRequest(BaseModel):
    identity_no: str = Field(min_length=5)
    provider: str = Field(default="manual", min_length=2)
    provider_payment_id: str = Field(min_length=3)
    amount: Decimal = Field(gt=0)
    currency: str = Field(default="TRY")
    auth_code: str | None = None
    rrn: str | None = None
    raw_payload: dict[str, Any] | None = None


class LicensePaymentCompleteResponse(BaseModel):
    ok: bool
    license_key: str
    customer_name: str
    plan_applied: str
    expires_at: datetime
    amount: float
    provider_payment_id: str


def _normalize_identity(value: str) -> tuple[str, str]:
    raw = (value or "").strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    return raw, digits


def _find_latest_license_by_identity(db: Session, identity_no: str) -> License:
    raw, digits = _normalize_identity(identity_no)
    if not raw:
        raise HTTPException(status_code=400, detail="T.C./Vergi no boş olamaz")

    row = (
        db.query(License)
        .join(Customer, Customer.id == License.customer_id)
        .filter(
            or_(
                Customer.tc_no == digits,
                Customer.tax_no == digits,
                Customer.tc_no == raw,
                Customer.tax_no == raw,
            )
        )
        .order_by(License.expires_at.desc(), License.created_at.desc())
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Bu T.C./Vergi no için lisans bulunamadı")
    return row


def _resolve_plan(amount: Decimal, product: Product) -> tuple[str, timedelta]:
    yearly = Decimal(product.yearly_price)
    monthly = Decimal(product.monthly_price)

    # Küçük kur farkı/komisyon farkları için tolerans payı
    yearly_min = yearly * Decimal("0.98")
    monthly_min = monthly * Decimal("0.98")

    if amount >= yearly_min:
        return "yearly", timedelta(days=365)
    if amount >= monthly_min:
        return "monthly", timedelta(days=30)

    raise HTTPException(
        status_code=400,
        detail=(
            f"Ödeme tutarı lisans planına uymuyor. "
            f"Aylık: {monthly:.2f} TRY, Yıllık: {yearly:.2f} TRY"
        ),
    )


@router.get("/license/quote", response_model=LicenseQuoteResponse)
def license_quote(identity_no: str = Query(min_length=5), db: Session = Depends(get_db)):
    lic = _find_latest_license_by_identity(db, identity_no)
    product = db.query(Product).filter(Product.id == lic.product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Lisans ürünü bulunamadı")

    customer_name = lic.customer.company_name if lic.customer else ""
    return LicenseQuoteResponse(
        ok=True,
        identity_no=identity_no,
        customer_name=customer_name,
        license_key=lic.license_key,
        current_status=lic.status.value,
        expires_at=lic.expires_at,
        monthly_price=float(product.monthly_price),
        yearly_price=float(product.yearly_price),
    )


@router.post("/license/complete", response_model=LicensePaymentCompleteResponse)
def complete_license_payment(payload: LicensePaymentCompleteRequest, db: Session = Depends(get_db)):
    existing = db.query(Payment).filter(Payment.provider_payment_id == payload.provider_payment_id).first()
    if existing:
        raise HTTPException(status_code=409, detail="Bu provider ödeme id daha önce işlendi")

    lic = _find_latest_license_by_identity(db, payload.identity_no)
    product = db.query(Product).filter(Product.id == lic.product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Lisans ürünü bulunamadı")

    plan_name, duration = _resolve_plan(payload.amount, product)

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    base = lic.expires_at if lic.expires_at and lic.expires_at > now else now
    new_expires_at = base + duration

    lic.status = LicenseStatus.ACTIVE
    lic.expires_at = new_expires_at

    raw_payload = {
        "identity_no": payload.identity_no,
        "auth_code": payload.auth_code,
        "rrn": payload.rrn,
        "plan_applied": plan_name,
        "raw_payload": payload.raw_payload or {},
    }

    payment = Payment(
        provider=payload.provider.strip().lower(),
        provider_payment_id=payload.provider_payment_id.strip(),
        reseller_id=lic.reseller_id,
        amount=float(payload.amount),
        currency=(payload.currency or "TRY").upper(),
        status="paid",
        raw_payload=str(raw_payload),
    )

    db.add(payment)
    db.add(lic)
    db.commit()

    return LicensePaymentCompleteResponse(
        ok=True,
        license_key=lic.license_key,
        customer_name=lic.customer.company_name if lic.customer else "",
        plan_applied=plan_name,
        expires_at=new_expires_at,
        amount=float(payload.amount),
        provider_payment_id=payload.provider_payment_id,
    )


@router.post("/webhook/stripe")
async def stripe_webhook(
    request: Request,
    db: Session = Depends(get_db),
    stripe_signature: str | None = Header(default=None),
):
    body = await request.body()
    ts = request.headers.get("X-Timestamp", "")
    if not stripe_signature or not verify_request_signature(body, ts, stripe_signature, settings.webhook_stripe_secret):
        raise HTTPException(status_code=401, detail="Stripe webhook imzası geçersiz")
    payload = await request.json()
    payment_id = str(payload.get("id", ""))
    if payment_id:
        db.add(Payment(provider="stripe", provider_payment_id=payment_id, reseller_id=1, amount=0, status="paid", raw_payload=str(payload)))
        db.commit()
    return {"ok": True}


@router.post("/webhook/iyzico")
async def iyzico_webhook(
    request: Request,
    db: Session = Depends(get_db),
    iyzico_signature: str | None = Header(default=None),
):
    body = await request.body()
    ts = request.headers.get("X-Timestamp", "")
    if not iyzico_signature or not verify_request_signature(body, ts, iyzico_signature, settings.webhook_iyzico_secret):
        raise HTTPException(status_code=401, detail="iyzico webhook imzası geçersiz")
    payload = await request.json()
    payment_id = str(payload.get("paymentId", ""))
    if payment_id:
        db.add(Payment(provider="iyzico", provider_payment_id=payment_id, reseller_id=1, amount=0, status="paid", raw_payload=str(payload)))
        db.commit()
    return {"ok": True}
