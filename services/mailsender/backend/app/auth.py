from __future__ import annotations

import hashlib
import hmac

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select

from app.config import get_settings
from app.database import make_session_factory
from app.models import ProductCredential


def _bearer(value: str | None) -> str:
    if not value or not value.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    return value[7:].strip()


def authenticate_product(authorization: str | None = Header(default=None)) -> tuple[str, dict]:
    supplied = _bearer(authorization)
    settings = get_settings()
    _, Session = make_session_factory(settings.database_url)
    token_hash = hashlib.sha256(supplied.encode()).hexdigest()
    with Session() as session:
        tenant = session.scalar(select(ProductCredential).where(ProductCredential.token_hash == token_hash, ProductCredential.enabled.is_(True)))
        if tenant:
            return tenant.product_id, {"senders": tenant.senders, "daily_quota": tenant.daily_quota}
    for product, config in settings.product_credentials.items():
        expected = str(config.get("token", ""))
        if expected and hmac.compare_digest(hashlib.sha256(supplied.encode()).digest(), hashlib.sha256(expected.encode()).digest()):
            return product, config
    raise HTTPException(status_code=401, detail="Invalid product credentials")


def require_operator(authorization: str | None = Header(default=None)) -> None:
    expected = get_settings().operator_token
    if not expected or not hmac.compare_digest(_bearer(authorization), expected):
        raise HTTPException(status_code=403, detail="Operator access required")


def require_event_auth(authorization: str | None = Header(default=None)) -> None:
    expected = get_settings().event_token
    if not expected or not hmac.compare_digest(_bearer(authorization), expected):
        raise HTTPException(status_code=401, detail="Invalid event credentials")


Operator = Depends(require_operator)
EventAuth = Depends(require_event_auth)
