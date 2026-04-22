from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, Optional

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="PCPOS Mock License API")

MOCK_PRICES = {
    "monthly": Decimal("499.00"),
    "yearly": Decimal("4990.00"),
}
MOCK_LICENSES: Dict[str, dict] = {}


class VerifyLicenseRequest(BaseModel):
    license_key: str = Field(min_length=3)
    hwid: str = Field(min_length=1)
    app_version: str = ""


class VerifyByIdentityRequest(BaseModel):
    identity_no: str = Field(min_length=5)
    hwid: str = Field(min_length=1)
    app_version: str = ""


class CompletePaymentRequest(BaseModel):
    identity_no: str = Field(min_length=5)
    provider: str = "manual"
    provider_payment_id: str = Field(min_length=3)
    amount: Decimal = Field(gt=0)
    currency: str = "TRY"
    auth_code: Optional[str] = None
    rrn: Optional[str] = None


@app.get("/health")
def health():
    return {"ok": True, "mode": "mock"}


@app.post("/api/v1/license/verify-license")
def verify_license(payload: VerifyLicenseRequest):
    key = payload.license_key.strip().upper()
    if not key.startswith("PCPOS-"):
        return {
            "valid": False,
            "status": "not_found",
            "message": "Lisans bulunamadı.",
            "expires_at": None,
            "customer_name": None,
            "product_name": None,
            "tenant_id": None,
            "license_key": None,
        }

    if "EXPIRED" in key:
        return {
            "valid": False,
            "status": "expired",
            "message": "Lisans süresi dolmuş.",
            "expires_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            "customer_name": "Demo Müşteri",
            "product_name": "PCPOS",
            "tenant_id": 1001,
            "license_key": key,
        }

    return {
        "valid": True,
        "status": "active",
        "message": "Lisans geçerli.",
        "expires_at": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
        "customer_name": "Demo Müşteri",
        "product_name": "PCPOS",
        "tenant_id": 1001,
        "license_key": key,
    }


@app.post("/api/v1/license/verify-by-identity")
def verify_by_identity(payload: VerifyByIdentityRequest):
    identity = payload.identity_no.strip()
    if not identity or identity in {"0", "00000000000"}:
        return {
            "valid": False,
            "status": "not_found",
            "message": "Bu T.C./Vergi no için lisans bulunamadı.",
            "expires_at": None,
            "customer_name": None,
            "product_name": None,
            "tenant_id": None,
            "license_key": None,
        }

    key = "PCPOS-DEMO-0001-0001"
    existing = MOCK_LICENSES.get(identity)
    expires = existing["expires_at"] if existing else (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    return {
        "valid": True,
        "status": "active",
        "message": "Lisans geçerli.",
        "expires_at": expires,
        "customer_name": "Demo Müşteri",
        "product_name": "PCPOS",
        "tenant_id": 1001,
        "license_key": key,
    }


@app.get("/api/v1/payments/license/quote")
def license_quote(identity_no: str):
    identity = (identity_no or "").strip()
    if not identity:
        return {"detail": "T.C./Vergi no boş olamaz"}

    lic = MOCK_LICENSES.get(identity)
    return {
        "ok": True,
        "identity_no": identity,
        "customer_name": "Demo Müşteri",
        "license_key": "PCPOS-DEMO-0001-0001",
        "current_status": "active",
        "expires_at": lic["expires_at"] if lic else (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
        "monthly_price": float(MOCK_PRICES["monthly"]),
        "yearly_price": float(MOCK_PRICES["yearly"]),
    }


@app.post("/api/v1/payments/license/complete")
def complete_license_payment(payload: CompletePaymentRequest):
    identity = payload.identity_no.strip()
    now = datetime.now(timezone.utc)
    current = MOCK_LICENSES.get(identity)
    current_expires = datetime.fromisoformat(current["expires_at"]) if current else now
    base = current_expires if current_expires > now else now

    yearly_min = MOCK_PRICES["yearly"] * Decimal("0.98")
    monthly_min = MOCK_PRICES["monthly"] * Decimal("0.98")
    if payload.amount >= yearly_min:
        plan = "yearly"
        new_expires = base + timedelta(days=365)
    elif payload.amount >= monthly_min:
        plan = "monthly"
        new_expires = base + timedelta(days=30)
    else:
        return {"detail": "Ödeme tutarı lisans planına uymuyor"}

    MOCK_LICENSES[identity] = {
        "expires_at": new_expires.isoformat(),
        "provider_payment_id": payload.provider_payment_id,
        "provider": payload.provider,
        "auth_code": payload.auth_code,
        "rrn": payload.rrn,
        "amount": str(payload.amount),
        "plan": plan,
    }

    return {
        "ok": True,
        "license_key": "PCPOS-DEMO-0001-0001",
        "customer_name": "Demo Müşteri",
        "plan_applied": plan,
        "expires_at": new_expires.isoformat(),
        "amount": float(payload.amount),
        "provider_payment_id": payload.provider_payment_id,
    }


