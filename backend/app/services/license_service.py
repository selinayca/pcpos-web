from datetime import datetime, timedelta, timezone
import secrets

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models import Customer, License, LicenseActivation, LicenseStatus, Product, SubscriptionCycle


def generate_license_key() -> str:
    return f"PCPOS-{secrets.token_hex(4).upper()}-{secrets.token_hex(4).upper()}-{secrets.token_hex(4).upper()}"


def create_license(
    db: Session,
    product: Product,
    customer: Customer,
    reseller_id: int,
    cycle: str,
    starts_at: datetime,
) -> License:
    expires_at = starts_at + timedelta(days=30 if cycle == SubscriptionCycle.MONTHLY.value else 365)
    license_row = License(
        product_id=product.id,
        customer_id=customer.id,
        reseller_id=reseller_id,
        license_key=generate_license_key(),
        status=LicenseStatus.ACTIVE,
        starts_at=starts_at,
        expires_at=expires_at,
    )
    db.add(license_row)
    db.commit()
    db.refresh(license_row)
    return license_row


def verify_license(db: Session, license_key: str, hwid: str, app_version: str = "", ip_address: str = "") -> tuple[bool, str, License | None]:
    row = db.query(License).filter(License.license_key == license_key).first()
    if not row:
        return False, "Lisans bulunamadı.", None

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if row.expires_at < now:
        row.status = LicenseStatus.EXPIRED
        db.commit()
        return False, "Lisans süresi dolmuş.", row

    if row.status != LicenseStatus.ACTIVE:
        return False, f"Lisans pasif durumda: {row.status.value}", row

    if row.hwid and row.hwid != hwid:
        return False, "HWID eşleşmedi.", row

    if not row.hwid:
        row.hwid = hwid
        db.add(LicenseActivation(license_id=row.id, hwid=hwid, app_version=app_version, ip_address=ip_address))
        db.commit()

    return True, "Lisans geçerli.", row


def verify_license_by_identity(
    db: Session,
    identity_no: str,
    hwid: str,
    app_version: str = "",
    ip_address: str = "",
) -> tuple[bool, str, License | None, str | None]:
    raw = (identity_no or "").strip()
    normalized = "".join(ch for ch in raw if ch.isdigit())
    if not raw:
        return False, "Kimlik/Vergi no boş olamaz.", None, None

    row = (
        db.query(License)
        .join(Customer, Customer.id == License.customer_id)
        .filter(
            or_(
                Customer.tc_no == normalized,
                Customer.tax_no == normalized,
                Customer.tc_no == raw,
                Customer.tax_no == raw,
            )
        )
        .order_by(License.expires_at.desc(), License.created_at.desc())
        .first()
    )

    if not row:
        return False, "Bu T.C./Vergi no için lisans bulunamadı.", None, None

    valid, message, verified = verify_license(
        db=db,
        license_key=row.license_key,
        hwid=hwid,
        app_version=app_version,
        ip_address=ip_address,
    )
    return valid, message, verified, row.license_key
