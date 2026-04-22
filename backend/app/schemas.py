from datetime import datetime
from pydantic import BaseModel, Field, model_validator


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class VerifyLicenseRequest(BaseModel):
    license_key: str = Field(min_length=10)
    hwid: str = Field(min_length=3)
    app_version: str = ""


class VerifyByIdentityRequest(BaseModel):
    identity_no: str = Field(min_length=5)
    hwid: str = Field(min_length=3)
    app_version: str = ""


class VerifyLicenseResponse(BaseModel):
    valid: bool
    status: str
    message: str
    expires_at: datetime | None = None
    customer_name: str | None = None
    product_name: str | None = None
    tenant_id: int | None = None
    license_key: str | None = None


class CreateCustomerRequest(BaseModel):
    company_name: str
    contact_name: str
    email: str
    phone: str = ""
    tc_no: str = ""
    tax_no: str = ""

    @model_validator(mode="after")
    def validate_identity(self):
        if not (self.tc_no or "").strip() and not (self.tax_no or "").strip():
            raise ValueError("T.C. No veya Vergi No zorunludur.")
        return self


class CreateLicenseRequest(BaseModel):
    customer_id: int
    product_id: int
    cycle: str = "monthly"
    starts_at: datetime


class LicenseSummary(BaseModel):
    id: int
    license_key: str
    status: str
    expires_at: datetime
    customer_name: str
