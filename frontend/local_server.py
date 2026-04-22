from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent
STORE_FILE = BASE_DIR / ".pcpos_license_store.json"


DEFAULT_STORE = {
    "resellers": [],
    "customers": [],
    "licenses": [],
    "pricing": {
        "monthly": 1500.0,
        "yearly": 15000.0,
        "perpetual": 25000.0,
    },
    "payments": [],
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def normalize_identity(value: str | None) -> str:
    if not value:
        return ""
    return "".join(ch for ch in str(value) if ch.isdigit())


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def to_iso(dt: datetime | None) -> str | None:
    if not dt:
        return None
    return dt.astimezone(timezone.utc).isoformat()


def load_store() -> dict:
    if not STORE_FILE.exists():
        return json.loads(json.dumps(DEFAULT_STORE))
    try:
        loaded = json.loads(STORE_FILE.read_text(encoding="utf-8"))
        store = json.loads(json.dumps(DEFAULT_STORE))
        store.update(loaded or {})
        store["pricing"] = {**DEFAULT_STORE["pricing"], **(loaded.get("pricing") or {})}
        store["payments"] = loaded.get("payments") or []
        key_changes = _normalize_all_license_keys(store)
        if key_changes or apply_pending_license_updates(store):
            save_store(store)
        return store
    except Exception:
        return json.loads(json.dumps(DEFAULT_STORE))


def save_store(payload: dict) -> None:
    STORE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def json_response(handler: SimpleHTTPRequestHandler, status: int, payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def get_pricing(store: dict) -> dict:
    p = store.get("pricing") or {}
    return {
        "monthly": float(p.get("monthly") or 1500),
        "yearly": float(p.get("yearly") or 15000),
        "perpetual": float(p.get("perpetual") or 25000),
    }


def merge_licenses(existing: list[dict], incoming: list[dict]) -> list[dict]:
    existing_by_id = {str(x.get("id")): x for x in (existing or [])}
    merged: list[dict] = []
    seen_ids = set()

    for inc in incoming or []:
        lic_id = str(inc.get("id"))
        seen_ids.add(lic_id)
        prev = existing_by_id.get(lic_id)
        if not prev:
            merged.append(inc)
            continue

        row = dict(inc)
        prev_type = str(prev.get("type") or "").lower()
        prev_end = parse_dt(prev.get("endDate"))
        inc_end = parse_dt(inc.get("endDate"))

        # Sunucuda daha uzun/süresiz lisans varsa client verisi bunu ezmesin.
        if prev_type == "perpetual":
            row["type"] = "perpetual"
            row["endDate"] = None
            row["termCount"] = prev.get("termCount", row.get("termCount", 1))
        elif prev_end and (not inc_end or prev_end > inc_end):
            row["type"] = prev.get("type", row.get("type"))
            row["termCount"] = prev.get("termCount", row.get("termCount"))
            row["startDate"] = prev.get("startDate", row.get("startDate"))
            row["endDate"] = prev.get("endDate")

        # Ödeme uygulama alanlarını koru.
        for k in ("lastPayment", "manualStatus"):
            if k in prev and k not in row:
                row[k] = prev[k]

        merged.append(row)

    # Client'tan gelmeyen ama sunucuda var olan lisanslar kaybolmasın.
    for prev in (existing or []):
        prev_id = str(prev.get("id"))
        if prev_id and prev_id not in seen_ids:
            merged.append(prev)

    return merged


def _latest_license_for_customer(store: dict, customer_id):
    licenses = [x for x in store.get("licenses", []) if str(x.get("customerId")) == str(customer_id)]
    if not licenses:
        return None
    licenses.sort(
        key=lambda row: (
            datetime.max.replace(tzinfo=timezone.utc)
            if str(row.get("type") or "").lower() == "perpetual"
            else (parse_dt(row.get("endDate")) or datetime.min.replace(tzinfo=timezone.utc))
        ),
        reverse=True,
    )
    return licenses[0]


def _generate_license_key(store: dict) -> str:
    existing = {str(x.get("licenseKey") or "").strip() for x in (store.get("licenses") or [])}
    prefix = now_utc().strftime("%Y%m")
    for _ in range(1000):
        suffix = "".join(secrets.choice("0123456789") for _ in range(10))
        candidate = f"{prefix}{suffix}"
        if candidate not in existing:
            return candidate
    # Çok düşük olasılıklı çakışma için güvenli fallback
    fallback = f"{prefix}{(int(now_utc().timestamp() * 1000) % 10_000_000_000):010d}"
    if fallback not in existing:
        return fallback
    i = 2
    while True:
        candidate = f"{fallback}{i}"
        if candidate not in existing:
            return candidate
        i += 1


def _is_new_style_license_key(key: str | None) -> bool:
    k = str(key or "").strip()
    if len(k) != 16 or not k.isdigit():
        return False
    month = int(k[4:6])
    return 1 <= month <= 12


def _is_legacy_license_key(key: str | None) -> bool:
    k = str(key or "").strip().upper()
    if k.startswith("PCPOS-TC-"):
        return True
    return not _is_new_style_license_key(k)


def _normalize_license_key_format(store: dict, lic: dict) -> bool:
    if not lic:
        return False
    current = str(lic.get("licenseKey") or "").strip()
    if current and not _is_legacy_license_key(current):
        return False
    lic["licenseKey"] = _generate_license_key(store)
    return True


def _create_license_for_customer(store: dict, customer: dict, identity_norm: str) -> dict:
    now = now_utc()
    lic = {
        "id": f"lic-{int(now.timestamp() * 1000)}",
        "customerId": customer.get("id"),
        "type": "monthly",
        "termCount": 1,
        "startDate": to_iso(now),
        "endDate": to_iso(now),
        "licenseKey": _generate_license_key(store),
        "manualStatus": "active",
    }
    store.setdefault("licenses", []).append(lic)
    return lic


def _ensure_customer_license(store: dict, customer: dict, identity_norm: str):
    lic = _latest_license_for_customer(store, customer.get("id"))
    created = False
    if not lic:
        lic = _create_license_for_customer(store, customer, identity_norm)
        created = True
    else:
        _normalize_license_key_format(store, lic)
    return lic, created


def _ensure_all_customers_have_license(store: dict) -> int:
    changed_count = 0
    for customer in store.get("customers", []) or []:
        identity_norm = normalize_identity(customer.get("tcNo") or customer.get("tc_no") or customer.get("taxNo") or customer.get("tax_no"))
        lic, created = _ensure_customer_license(store, customer, identity_norm)
        changed = _normalize_license_key_format(store, lic)
        if created or changed:
            changed_count += 1
    return changed_count


def _normalize_all_license_keys(store: dict) -> int:
    changed = 0
    for lic in store.get("licenses", []) or []:
        if _normalize_license_key_format(store, lic):
            changed += 1
    return changed


def _ensure_default_reseller(store: dict) -> dict:
    resellers = store.setdefault("resellers", [])
    if resellers:
        return resellers[0]
    now = now_utc()
    reseller = {
        "id": f"res-{int(now.timestamp() * 1000)}",
        "company": "PCPOS WEB",
        "email": "system@pcpos.local",
        "phone": "",
        "tcNo": "",
        "taxNo": "",
    }
    resellers.append(reseller)
    return reseller


def _create_customer_for_identity(
    store: dict,
    identity_norm: str,
    company: str,
    contact: str,
    email: str,
    phone: str = "",
    first_name: str = "",
    last_name: str = "",
):
    if not identity_norm:
        return None, False, "T.C. / Vergi No zorunludur."

    customers = store.setdefault("customers", [])
    for c in customers:
        tc = normalize_identity(c.get("tcNo") or c.get("tc_no"))
        tax = normalize_identity(c.get("taxNo") or c.get("tax_no"))
        if identity_norm and (identity_norm == tc or identity_norm == tax):
            if company:
                c["company"] = company
            if contact:
                c["contact"] = contact
            if email:
                c["email"] = email
            if phone:
                c["phone"] = phone
            if first_name:
                c["firstName"] = first_name
            if last_name:
                c["lastName"] = last_name
            return c, False, None

    reseller = _ensure_default_reseller(store)
    now = now_utc()
    tc_no = identity_norm if len(identity_norm) == 11 else ""
    tax_no = identity_norm if len(identity_norm) != 11 else ""
    full_name = f"{first_name} {last_name}".strip()
    customer = {
        "id": f"cus-{int(now.timestamp() * 1000)}",
        "resellerId": reseller.get("id"),
        "company": company or f"Müşteri {identity_norm}",
        "contact": contact or full_name or "Yetkili",
        "firstName": first_name or "",
        "lastName": last_name or "",
        "email": email or f"{identity_norm}@pcpos.local",
        "phone": phone or "",
        "tcNo": tc_no,
        "taxNo": tax_no,
    }
    customers.append(customer)
    return customer, True, None


def _find_customer_by_id(store: dict, customer_id):
    for c in store.get("customers", []):
        if str(c.get("id")) == str(customer_id):
            return c
    return None


def _customer_identity_matches(customer: dict | None, identity_norm: str) -> bool:
    if not customer or not identity_norm:
        return False
    tc = normalize_identity(customer.get("tcNo") or customer.get("tc_no"))
    tax = normalize_identity(customer.get("taxNo") or customer.get("tax_no"))
    return identity_norm == tc or identity_norm == tax


def _find_target_license_for_payment(store: dict, payment: dict):
    identity_norm = normalize_identity(payment.get("identityNo") or payment.get("identity_no"))
    payment_license_key = str(payment.get("licenseKey") or payment.get("license_key") or "").strip()
    customer_id = payment.get("customerId")
    customer = _find_customer_by_id(store, customer_id) if customer_id else None

    if payment_license_key:
        target = None
        for lic in store.get("licenses", []):
            if str(lic.get("licenseKey") or "").strip() == payment_license_key:
                target = lic
                break
        if not target:
            return None, "Lisans numarası bulunamadı."

        target_customer = _find_customer_by_id(store, target.get("customerId"))
        if customer_id and str(target.get("customerId")) != str(customer_id):
            return None, "Lisans numarası seçilen müşteri ile eşleşmiyor."
        if identity_norm and not _customer_identity_matches(target_customer, identity_norm):
            return None, "T.C./Vergi No ile lisans numarası eşleşmiyor."
        return target, None

    if customer_id:
        if identity_norm and not _customer_identity_matches(customer, identity_norm):
            return None, "T.C./Vergi No seçilen müşteri ile eşleşmiyor."
        return _latest_license_for_customer(store, customer_id), None

    if identity_norm:
        matched_customer, selected, _ = find_customer_and_latest_license(store, identity_norm)
        if not matched_customer:
            return None, "Bu T.C./Vergi No için müşteri bulunamadı."
        return selected, None

    return None, "Ödeme kaydı için müşteri veya lisans eşleşmesi yok."


def _apply_payment_to_license(store: dict, payment: dict) -> bool:
    payment_type = str(payment.get("paymentType") or "").strip().lower()
    if payment_type not in {"monthly", "yearly", "perpetual"}:
        payment["licenseApplied"] = True
        return False

    lic, match_error = _find_target_license_for_payment(store, payment)
    if not lic:
        customer = _find_customer_by_id(store, payment.get("customerId"))
        identity_norm = normalize_identity(payment.get("identityNo") or payment.get("identity_no"))
        if customer and (not identity_norm or _customer_identity_matches(customer, identity_norm)):
            lic, created = _ensure_customer_license(store, customer, identity_norm)
            if created:
                payment["licenseCreated"] = True
                payment["licenseKey"] = lic.get("licenseKey")
        if not lic:
            payment["licenseApplyError"] = match_error or "Hedef lisans bulunamadı."
            return False

    pricing = get_pricing(store)
    amount = float(payment.get("amount") or 0)
    month_count = max(1, int(payment.get("monthCount") or payment.get("month_count") or 1))
    now = now_utc()
    end_dt = parse_dt(lic.get("endDate"))
    # Müşteri talebine göre süre her zaman mevcut bitiş tarihinin üstüne eklenir.
    # Bitiş tarihi yoksa veya geçersizse mevcut zamandan başlatılır.
    base = end_dt if end_dt else now

    if payment_type == "perpetual":
        if amount < float(pricing["perpetual"]):
            return False
        lic["type"] = "perpetual"
        lic["termCount"] = 1
        lic["startDate"] = to_iso(now)
        lic["endDate"] = None
    elif payment_type == "yearly":
        if amount < float(pricing["yearly"]):
            return False
        lic["type"] = "yearly"
        lic["termCount"] = 1
        lic["startDate"] = to_iso(now)
        lic["endDate"] = to_iso(base + timedelta(days=365))
    else:
        monthly_price = float(pricing["monthly"])
        # Ay adedi gönderilmediyse veya 1 geldiyse tutardan otomatik ay hesapla.
        if month_count <= 1 and amount > monthly_price:
            inferred = int(round(amount / monthly_price))
            if inferred > 1 and amount >= (monthly_price * inferred):
                month_count = inferred

        expected = monthly_price * month_count
        if amount < expected:
            return False
        lic["type"] = "monthly"
        lic["termCount"] = month_count
        lic["startDate"] = to_iso(now)
        lic["endDate"] = to_iso(base + timedelta(days=30 * month_count))

    lic["manualStatus"] = "active"
    payment["licenseApplied"] = True
    payment.pop("licenseApplyError", None)
    payment["licenseAppliedAt"] = to_iso(now)
    return True


def apply_pending_license_updates(store: dict) -> bool:
    changed = False
    seen_keys = set()
    payments = store.get("payments") or []
    payments.sort(key=lambda x: str(x.get("paidAt") or ""))

    for p in payments:
        key = (
            str(p.get("customerId") or ""),
            normalize_identity(p.get("identityNo") or p.get("identity_no")),
            str(p.get("licenseKey") or p.get("license_key") or ""),
            str(p.get("providerPaymentId") or ""),
            str(p.get("paymentType") or ""),
            str(p.get("amount") or ""),
            str(p.get("monthCount") or p.get("month_count") or ""),
        )
        if key in seen_keys:
            p["licenseApplied"] = True
            continue
        seen_keys.add(key)

        if p.get("licenseApplied") is True:
            continue
        if _apply_payment_to_license(store, p):
            changed = True
    return changed


def rebuild_license_updates(store: dict) -> bool:
    for p in store.get("payments") or []:
        p["licenseApplied"] = False
    return apply_pending_license_updates(store)


def find_customer_and_latest_license(store: dict, identity_no: str):
    identity_norm = normalize_identity(identity_no)
    if not identity_norm:
        return None, None, "T.C. veya Vergi No zorunludur."

    customers = store.get("customers", [])
    licenses = store.get("licenses", [])

    matched_customer = None
    for c in customers:
        tc = normalize_identity(c.get("tcNo") or c.get("tc_no"))
        tax = normalize_identity(c.get("taxNo") or c.get("tax_no"))
        if identity_norm and (identity_norm == tc or identity_norm == tax):
            matched_customer = c
            break

    if not matched_customer:
        return None, None, "Bu T.C./Vergi No için müşteri bulunamadı."

    customer_id = matched_customer.get("id")
    customer_licenses = [x for x in licenses if x.get("customerId") == customer_id]
    if not customer_licenses:
        return matched_customer, None, "Müşteri için lisans kaydı yok."

    def sort_key(row: dict):
        ltype = str(row.get("type") or "monthly").lower()
        if ltype == "perpetual":
            return datetime.max.replace(tzinfo=timezone.utc)
        end_dt = parse_dt(row.get("endDate"))
        return end_dt or datetime.min.replace(tzinfo=timezone.utc)

    customer_licenses.sort(key=sort_key, reverse=True)
    return matched_customer, customer_licenses[0], None


def remaining_text_for_license(license_row: dict | None) -> str:
    if not license_row:
        return "-"
    ltype = str(license_row.get("type") or "monthly").lower()
    if ltype == "perpetual":
        return "Süresiz"
    end_dt = parse_dt(license_row.get("endDate"))
    if not end_dt:
        return "Belirsiz"
    diff = end_dt - now_utc()
    if diff.total_seconds() <= 0:
        return "Süresi Doldu"
    days = int(diff.total_seconds() // 86400)
    hours = int((diff.total_seconds() % 86400) // 3600)
    if days > 0:
        return f"{days} gün {hours} saat"
    return f"{max(1, hours)} saat"


def calculate_customer_metrics(store: dict, customer: dict, license_row: dict | None) -> dict:
    payments = store.get("payments") or []
    customer_id = customer.get("id")
    customer_payments = [p for p in payments if p.get("customerId") == customer_id]
    total_paid = sum(float(p.get("amount") or 0) for p in customer_payments)
    last_payment = None
    if customer_payments:
        customer_payments.sort(key=lambda x: str(x.get("paidAt") or ""), reverse=True)
        last_payment = customer_payments[0].get("paidAt")

    ltype = str((license_row or {}).get("type") or "monthly").lower()
    end_dt = parse_dt((license_row or {}).get("endDate"))
    now = now_utc()

    if ltype == "perpetual":
        pre = "Süresiz - Güncel"
        status = "active"
    elif end_dt and end_dt < now:
        pre = "Vadesi Geçmiş"
        status = "expired"
    elif total_paid <= 0:
        pre = "Tahsilat Bekliyor"
        status = "pending"
    else:
        pre = "Aktif"
        status = "active"

    return {
        "total_paid": round(total_paid, 2),
        "last_payment_at": last_payment,
        "pre_accounting_status": pre,
        "license_status": status,
    }


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/state":
            store = load_store()
            return json_response(self, 200, {
                "ok": True,
                "resellers": store.get("resellers", []),
                "customers": store.get("customers", []),
                "licenses": store.get("licenses", []),
                "pricing": get_pricing(store),
                "payments": store.get("payments", []),
            })
        return super().do_GET()

    def do_POST(self):
        path = (urlparse(self.path).path or "/").rstrip("/") or "/"
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(length) if length > 0 else b"{}"
        try:
            payload = json.loads(body.decode("utf-8"))
        except Exception:
            payload = {}

        if path == "/api/sync":
            previous = load_store()
            store = {
                "resellers": payload.get("resellers", []),
                "customers": payload.get("customers", []),
                "licenses": merge_licenses(previous.get("licenses") or [], payload.get("licenses", [])),
                "pricing": previous.get("pricing") or DEFAULT_STORE["pricing"],
                "payments": previous.get("payments") or [],
            }
            auto_created = _ensure_all_customers_have_license(store)
            apply_pending_license_updates(store)
            save_store(store)
            return json_response(self, 200, {"ok": True, "counts": {
                "resellers": len(store["resellers"]),
                "customers": len(store["customers"]),
                "licenses": len(store["licenses"]),
                "payments": len(store["payments"]),
                "auto_created_licenses": auto_created,
            }})

        if path == "/api/verify-by-identity":
            identity_no = str(payload.get("identity_no") or "").strip()
            if not normalize_identity(identity_no):
                return json_response(self, 400, {
                    "valid": False,
                    "status": "invalid_identity",
                    "message": "T.C. veya Vergi No zorunludur."
                })

            store = load_store()
            matched_customer, selected, error_message = find_customer_and_latest_license(store, identity_no)
            if not matched_customer:
                return json_response(self, 200, {
                    "valid": False,
                    "status": "not_found",
                    "message": error_message or "Bu T.C./Vergi No için lisans bulunamadı.",
                    "expires_at": None,
                    "customer_name": None,
                    "tenant_id": None,
                    "license_key": None,
                })

            if not selected:
                return json_response(self, 200, {
                    "valid": False,
                    "status": "not_found",
                    "message": error_message or "Müşteri için lisans kaydı yok.",
                    "expires_at": None,
                    "customer_name": matched_customer.get("company") or matched_customer.get("company_name"),
                    "tenant_id": None,
                    "license_key": None,
                })
            customer_id = matched_customer.get("id")

            manual_status = str(selected.get("manualStatus") or "active").lower()
            if manual_status == "passive":
                return json_response(self, 200, {
                    "valid": False,
                    "status": "passive",
                    "message": "Lisans pasif durumda.",
                    "expires_at": selected.get("endDate"),
                    "customer_name": matched_customer.get("company") or matched_customer.get("company_name"),
                    "tenant_id": abs(hash(str(customer_id))) % 2000000000 + 1,
                    "license_key": selected.get("licenseKey"),
                })

            ltype = str(selected.get("type") or "monthly").lower()
            end_dt = parse_dt(selected.get("endDate"))
            if ltype != "perpetual":
                if not end_dt:
                    return json_response(self, 200, {
                        "valid": False,
                        "status": "invalid",
                        "message": "Lisans bitiş tarihi geçersiz.",
                        "expires_at": selected.get("endDate"),
                        "customer_name": matched_customer.get("company") or matched_customer.get("company_name"),
                        "tenant_id": abs(hash(str(customer_id))) % 2000000000 + 1,
                        "license_key": selected.get("licenseKey"),
                    })
                if end_dt < now_utc():
                    return json_response(self, 200, {
                        "valid": False,
                        "status": "expired",
                        "message": "Lisans süresi dolmuş.",
                        "expires_at": selected.get("endDate"),
                        "customer_name": matched_customer.get("company") or matched_customer.get("company_name"),
                        "tenant_id": abs(hash(str(customer_id))) % 2000000000 + 1,
                        "license_key": selected.get("licenseKey"),
                    })

            return json_response(self, 200, {
                "valid": True,
                "status": "active",
                "message": "Lisans geçerli.",
                "expires_at": selected.get("endDate"),
                "customer_name": matched_customer.get("company") or matched_customer.get("company_name"),
                "tenant_id": abs(hash(str(customer_id))) % 2000000000 + 1,
                "license_key": selected.get("licenseKey"),
            })

        if path == "/api/license-payment/quote":
            identity_no = str(payload.get("identity_no") or "").strip()
            store = load_store()
            pricing = get_pricing(store)
            matched_customer, selected, error_message = find_customer_and_latest_license(store, identity_no)
            if not matched_customer:
                return json_response(self, 404, {
                    "ok": False,
                    "status": "customer_not_found",
                    "needs_registration": True,
                    "identity_no": normalize_identity(identity_no),
                    "message": error_message or "Müşteri bulunamadı. Önce kayıt oluşturunuz."
                })
            identity_norm = normalize_identity(identity_no)
            created = False
            if not selected:
                selected, created = _ensure_customer_license(store, matched_customer, identity_norm)
                if created:
                    save_store(store)

            return json_response(self, 200, {
                "ok": True,
                "identity_no": identity_no,
                "customer_name": matched_customer.get("company") or matched_customer.get("company_name"),
                "license_key": selected.get("licenseKey"),
                "current_type": selected.get("type") or "monthly",
                "expires_at": selected.get("endDate"),
                "remaining_text": remaining_text_for_license(selected),
                "prices": pricing,
                "license_created": created,
            })

        if path == "/api/license-payment/register-customer":
            identity_no = str(payload.get("identity_no") or "").strip()
            identity_norm = normalize_identity(identity_no)
            company = str(payload.get("company") or "").strip()
            contact = str(payload.get("contact") or "").strip()
            email = str(payload.get("email") or "").strip()
            phone = str(payload.get("gsm") or payload.get("phone") or "").strip()
            first_name = str(payload.get("first_name") or "").strip()
            last_name = str(payload.get("last_name") or "").strip()
            if not identity_norm:
                return json_response(self, 400, {"ok": False, "message": "T.C. / Vergi No zorunludur."})

            store = load_store()
            customer, customer_created, err = _create_customer_for_identity(
                store,
                identity_norm,
                company,
                contact,
                email,
                phone,
                first_name,
                last_name,
            )
            if err or not customer:
                return json_response(self, 400, {"ok": False, "message": err or "Müşteri oluşturulamadı."})

            lic, license_created = _ensure_customer_license(store, customer, identity_norm)
            # Güvenlik için store içindeki tüm müşterilerde lisans var mı kontrol et.
            _ensure_all_customers_have_license(store)
            save_store(store)
            return json_response(self, 200, {
                "ok": True,
                "message": "Müşteri kaydı oluşturuldu." if customer_created else "Müşteri kaydı zaten vardı.",
                "customer_created": customer_created,
                "license_created": license_created,
                "customer_name": customer.get("company") or customer.get("company_name"),
                "license_key": (lic or {}).get("licenseKey") if lic else None,
                "identity_no": identity_norm,
            })

        if path == "/api/license-payment/complete":
            identity_no = str(payload.get("identity_no") or "").strip()
            license_key = str(payload.get("license_key") or "").strip()
            payment_type = str(payload.get("payment_type") or "monthly").strip().lower()
            month_count = int(payload.get("month_count") or 1)
            provider_payment_id = str(payload.get("provider_payment_id") or "").strip()
            amount = float(payload.get("amount") or 0)
            if not provider_payment_id:
                return json_response(self, 400, {"ok": False, "message": "Ödeme ID zorunludur."})

            store = load_store()
            matched_customer, selected, error_message = find_customer_and_latest_license(store, identity_no)
            if not matched_customer:
                return json_response(self, 404, {
                    "ok": False,
                    "status": "customer_not_found",
                    "needs_registration": True,
                    "identity_no": normalize_identity(identity_no),
                    "message": error_message or "Müşteri bulunamadı. Önce kayıt oluşturunuz."
                })
            identity_norm = normalize_identity(identity_no)
            created = False
            if not selected:
                selected, created = _ensure_customer_license(store, matched_customer, identity_norm)
            if license_key:
                licenses = [x for x in (store.get("licenses") or []) if str(x.get("customerId")) == str(matched_customer.get("id"))]
                by_key = None
                for row in licenses:
                    if str(row.get("licenseKey") or "").strip() == license_key:
                        by_key = row
                        break
                if not by_key:
                    return json_response(self, 409, {"ok": False, "message": "T.C./Vergi No ile lisans no eşleşmiyor."})
                selected = by_key

            pricing = get_pricing(store)
            if payment_type not in pricing:
                return json_response(self, 400, {"ok": False, "message": "Geçersiz ödeme tipi."})

            expected_amount = pricing[payment_type] * max(1, month_count if payment_type == "monthly" else 1)
            if abs(amount - expected_amount) > 0.01:
                return json_response(self, 400, {
                    "ok": False,
                    "message": f"Tutar hatalı. Beklenen tutar: {expected_amount:.2f} TL"
                })

            now = now_utc()
            end_dt = parse_dt(selected.get("endDate"))
            # Süre uzatma mevcut bitiş tarihinin üstüne yapılır.
            base = end_dt if end_dt else now

            if payment_type == "perpetual":
                selected["type"] = "perpetual"
                selected["endDate"] = None
            elif payment_type == "yearly":
                selected["type"] = "yearly"
                selected["termCount"] = 1
                selected["startDate"] = to_iso(now)
                selected["endDate"] = to_iso(base + timedelta(days=365))
            else:
                selected["type"] = "monthly"
                selected["termCount"] = max(1, month_count)
                selected["startDate"] = to_iso(now)
                selected["endDate"] = to_iso(base + timedelta(days=30 * max(1, month_count)))

            selected["manualStatus"] = "active"
            payment_row = {
                "id": f"pay-{int(now.timestamp() * 1000)}",
                "paidAt": to_iso(now),
                "customerId": matched_customer.get("id"),
                "customerName": matched_customer.get("company") or matched_customer.get("company_name"),
                "identityNo": normalize_identity(identity_no),
                "licenseKey": selected.get("licenseKey"),
                "providerPaymentId": provider_payment_id,
                "provider": str(payload.get("provider") or "manual"),
                "authCode": payload.get("auth_code") or "",
                "rrn": payload.get("rrn") or "",
                "paymentType": payment_type,
                "monthCount": max(1, month_count),
                "amount": amount,
                "currency": str(payload.get("currency") or "TRY"),
                "note": str(payload.get("note") or ""),
                "licenseApplied": True,
                "licenseAppliedAt": to_iso(now),
            }
            store.setdefault("payments", []).append(payment_row)

            save_store(store)
            return json_response(self, 200, {
                "ok": True,
                "message": "Ödeme işlendi, yeni lisans oluşturuldu." if created else "Ödeme işlendi, lisans güncellendi.",
                "license_key": selected.get("licenseKey"),
                "customer_name": matched_customer.get("company") or matched_customer.get("company_name"),
                "payment_type": payment_type,
                "month_count": max(1, month_count),
                "amount": amount,
                "expires_at": selected.get("endDate"),
                "remaining_text": remaining_text_for_license(selected),
                "license_created": created,
            })

        if path == "/api/finance/pricing/get":
            store = load_store()
            return json_response(self, 200, {"ok": True, "pricing": get_pricing(store)})

        if path == "/api/finance/pricing/set":
            store = load_store()
            store["pricing"] = {
                "monthly": float(payload.get("monthly") or 1500),
                "yearly": float(payload.get("yearly") or 15000),
                "perpetual": float(payload.get("perpetual") or 25000),
            }
            save_store(store)
            return json_response(self, 200, {"ok": True, "pricing": get_pricing(store)})

        if path == "/api/finance/customers/list":
            store = load_store()
            rows = []
            for c in store.get("customers", []):
                tc = normalize_identity(c.get("tcNo") or c.get("tc_no"))
                tax = normalize_identity(c.get("taxNo") or c.get("tax_no"))
                identity = tc or tax
                matched_customer, lic, _ = find_customer_and_latest_license(store, identity) if identity else (c, None, None)
                metrics = calculate_customer_metrics(store, c, lic)
                rows.append({
                    "customer_id": c.get("id"),
                    "company": c.get("company") or c.get("company_name"),
                    "contact": c.get("contact") or c.get("contact_name") or "",
                    "tc_no": tc,
                    "tax_no": tax,
                    "license_key": (lic or {}).get("licenseKey") if lic else None,
                    "license_type": (lic or {}).get("type") if lic else None,
                    "expires_at": (lic or {}).get("endDate") if lic else None,
                    "remaining_text": remaining_text_for_license(lic),
                    "total_paid": metrics["total_paid"],
                    "last_payment_at": metrics["last_payment_at"],
                    "pre_accounting_status": metrics["pre_accounting_status"],
                    "license_status": metrics["license_status"],
                })
            rows.sort(key=lambda x: (x.get("company") or ""))
            return json_response(self, 200, {"ok": True, "items": rows})

        if path == "/api/finance/payments/list":
            store = load_store()
            items = sorted(store.get("payments") or [], key=lambda x: str(x.get("paidAt") or ""), reverse=True)
            return json_response(self, 200, {"ok": True, "items": items})

        if path == "/api/finance/payment/add":
            store = load_store()
            customer_id = payload.get("customer_id")
            amount = float(payload.get("amount") or 0)
            if amount <= 0:
                return json_response(self, 400, {"ok": False, "message": "Tutar 0'dan büyük olmalıdır."})

            customer = None
            for c in store.get("customers", []):
                if str(c.get("id")) == str(customer_id):
                    customer = c
                    break
            if not customer:
                return json_response(self, 404, {"ok": False, "message": "Müşteri bulunamadı."})

            now = now_utc()
            latest_lic = _latest_license_for_customer(store, customer.get("id"))
            payment = {
                "id": f"pay-{int(now.timestamp() * 1000)}",
                "paidAt": to_iso(now),
                "customerId": customer.get("id"),
                "customerName": customer.get("company") or customer.get("company_name"),
                "identityNo": normalize_identity(
                    payload.get("identity_no")
                    or customer.get("tcNo")
                    or customer.get("tc_no")
                    or customer.get("taxNo")
                    or customer.get("tax_no")
                ),
                "licenseKey": str(payload.get("license_key") or (latest_lic or {}).get("licenseKey") or "").strip(),
                "providerPaymentId": str(payload.get("provider_payment_id") or f"manual-{int(now.timestamp())}"),
                "provider": str(payload.get("provider") or "manual"),
                "authCode": str(payload.get("auth_code") or ""),
                "rrn": str(payload.get("rrn") or ""),
                "paymentType": str(payload.get("payment_type") or "manual"),
                "monthCount": int(payload.get("month_count") or 1),
                "amount": amount,
                "currency": str(payload.get("currency") or "TRY"),
                "note": str(payload.get("note") or ""),
            }
            store.setdefault("payments", []).append(payment)
            apply_pending_license_updates(store)
            if payment.get("paymentType") in {"monthly", "yearly", "perpetual"} and not payment.get("licenseApplied"):
                save_store(store)
                return json_response(self, 409, {
                    "ok": False,
                    "message": payment.get("licenseApplyError") or "Ödeme lisansa uygulanamadı.",
                    "payment": payment,
                })

            save_store(store)
            return json_response(self, 200, {"ok": True, "payment": payment})

        if path == "/api/finance/reports/summary":
            store = load_store()
            days = int(payload.get("days") or 30)
            if days <= 0:
                days = 30
            since = now_utc() - timedelta(days=days)
            payments = [p for p in (store.get("payments") or []) if (parse_dt(p.get("paidAt")) or now_utc()) >= since]
            total_amount = round(sum(float(p.get("amount") or 0) for p in payments), 2)

            by_method: dict[str, float] = {}
            by_customer: dict[str, float] = {}
            for p in payments:
                method = str(p.get("paymentType") or p.get("provider") or "unknown")
                customer_name = str(p.get("customerName") or "Bilinmeyen")
                amt = float(p.get("amount") or 0)
                by_method[method] = by_method.get(method, 0.0) + amt
                by_customer[customer_name] = by_customer.get(customer_name, 0.0) + amt

            method_rows = [{"method": k, "amount": round(v, 2)} for k, v in sorted(by_method.items(), key=lambda x: x[1], reverse=True)]
            customer_rows = [{"customer": k, "amount": round(v, 2)} for k, v in sorted(by_customer.items(), key=lambda x: x[1], reverse=True)]

            return json_response(self, 200, {
                "ok": True,
                "days": days,
                "payment_count": len(payments),
                "total_amount": total_amount,
                "by_method": method_rows,
                "by_customer": customer_rows,
            })

        if path == "/api/finance/rebuild-license-updates":
            store = load_store()
            changed = rebuild_license_updates(store)
            save_store(store)
            return json_response(self, 200, {"ok": True, "changed": changed})

        return json_response(self, 404, {"detail": "Not Found"})


def main() -> None:
    server = ThreadingHTTPServer(("0.0.0.0", 8020), Handler)
    print("PCPOS web+license server running on http://127.0.0.1:8020")
    server.serve_forever()


if __name__ == "__main__":
    main()
