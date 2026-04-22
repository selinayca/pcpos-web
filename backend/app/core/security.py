from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from typing import Any

from jose import jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(raw: str) -> str:
    return pwd_context.hash(raw)


def verify_password(raw: str, hashed: str) -> bool:
    return pwd_context.verify(raw, hashed)


def create_access_token(subject: str, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_expire_min)).timestamp()),
    }
    return jwt.encode(payload, settings.app_secret, algorithm=settings.jwt_algorithm)


def sign_request(body: bytes, timestamp: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), msg=timestamp.encode("utf-8") + b"." + body, digestmod=hashlib.sha256).hexdigest()


def verify_request_signature(body: bytes, timestamp: str, incoming_signature: str, secret: str) -> bool:
    expected = sign_request(body=body, timestamp=timestamp, secret=secret)
    return hmac.compare_digest(expected, incoming_signature)

