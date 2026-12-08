from __future__ import annotations

import hashlib
import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Response
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.auth import EventAuth, Operator, authenticate_product
from app.config import get_settings
from app.database import make_session_factory
from app.models import Message, ProviderEvent
from app.models import ProductCredential
from app.operator_schemas import ProductProvisionRequest, ProductProvisionResponse
from app.schemas import MessageAccepted, MessageRequest
from app.ses_events import apply_ses_event, parse_ses_event
from app.templates import RenderedTemplate, render_template

settings = get_settings()
engine, Session = make_session_factory(settings.database_url)
app = FastAPI(title="GoodMorning Mail Sender", version="0.2.0", openapi_url=None, docs_url=None, redoc_url=None)


@app.get("/health")
def health() -> dict[str, str | bool]:
    with engine.connect() as connection:
        schema = connection.execute(text("SELECT to_regclass('public.messages'), to_regclass('public.product_credentials')")).one()
        if not all(schema):
            raise HTTPException(status_code=503, detail="Database schema is not ready")
    return {"status": "ok", "service": "goodmorning-mailsender", "environment": settings.environment,
            "version": "0.2.0", "mail_sending_enabled": settings.mail_sending_enabled}


@app.get("/version")
def version() -> dict[str, str]:
    import os
    with engine.connect() as connection:
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    return {"service": "goodmorning-mailsender", "commit_sha": os.getenv("SOURCE_COMMIT", "unknown"),
            "schema_revision": revision}


def _payload_hash(payload: MessageRequest) -> str:
    canonical = json.dumps(payload.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _queue_health_payload(pending_count: int, oldest_queued_at: datetime | None) -> dict[str, int]:
    now = datetime.now(timezone.utc)
    age = max(0, int((now - oldest_queued_at).total_seconds())) if oldest_queued_at else 0
    return {"pending_count": pending_count, "oldest_pending_age_seconds": age}


@app.post("/v1/messages", status_code=202, response_model=MessageAccepted)
def enqueue_message(
    payload: MessageRequest,
    response: Response,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=255)],
    identity: Annotated[tuple[str, dict], Depends(authenticate_product)],
) -> MessageAccepted:
    product, config = identity
    allowed_senders = config.get("senders", [])
    if not isinstance(allowed_senders, list) or payload.sender.lower() not in {str(item).lower() for item in allowed_senders}:
        raise HTTPException(status_code=403, detail="Sender is not authorized for this product")
    if not settings.mail_sending_enabled:
        raise HTTPException(status_code=503, detail="Mail delivery is disabled")
    rendered: RenderedTemplate | None = render_template(payload.template) if payload.template else None
    subject = rendered.subject if rendered else payload.subject
    text_body = rendered.text_body if rendered else payload.text_body
    html_body = rendered.html_body if rendered else payload.html_body
    template_name = rendered.name if rendered else None
    template_version = rendered.version if rendered else None
    digest = _payload_hash(payload)
    try:
        with Session.begin() as session:
            session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:product_id))"), {"product_id": product})
            existing = session.scalar(select(Message).where(Message.product_id == product, Message.idempotency_key == idempotency_key))
            if existing:
                if existing.payload_hash != digest:
                    raise HTTPException(status_code=409, detail="Idempotency key was already used with different content")
                response.status_code = 200
                return MessageAccepted(id=str(existing.id), status=existing.status)
            quota = int(config.get("daily_quota", 1000))
            today_count = session.scalar(select(func.count()).select_from(Message).where(
                Message.product_id == product, Message.queued_at >= func.date_trunc("day", func.now()))) or 0
            if today_count >= quota:
                raise HTTPException(status_code=429, detail="Product daily quota exceeded")
            message = Message(product_id=product, message_type=payload.message_type, idempotency_key=idempotency_key,
                              payload_hash=digest, sender=payload.sender.lower(), recipient=payload.recipient.lower(),
                              subject=subject, text_body=text_body, html_body=html_body,
                              template_name=template_name, template_version=template_version, status="queued")
            session.add(message)
            session.flush()
            session.execute(text("SELECT pg_notify('mailsender_queue', :message_id)"), {"message_id": str(message.id)})
            message_id = str(message.id)
        return MessageAccepted(id=message_id)
    except IntegrityError:
        with Session() as session:
            existing = session.scalar(select(Message).where(Message.product_id == product, Message.idempotency_key == idempotency_key))
            if not existing:
                raise
            if existing.payload_hash != digest:
                raise HTTPException(status_code=409, detail="Idempotency key was already used with different content")
            response.status_code = 200
            return MessageAccepted(id=str(existing.id), status=existing.status)


@app.get("/v1/operator/messages", dependencies=[Operator])
def operator_messages(limit: int = 100, status_filter: str | None = None) -> list[dict[str, object]]:
    limit = min(max(limit, 1), 500)
    with Session() as session:
        query = select(Message).order_by(Message.queued_at.desc()).limit(limit)
        if status_filter:
            query = query.where(Message.status == status_filter)
        rows = session.scalars(query).all()
        now = datetime.now(timezone.utc)
        return [{"id": str(item.id), "product": item.product_id, "type": item.message_type,
                 "status": item.status, "queued_at": item.queued_at.isoformat(),
                 "queue_age_seconds": max(0, int((now - item.queued_at).total_seconds())),
                 "attempt_count": item.attempt_count, "provider_message_id": item.provider_message_id,
                 "template": f"{item.template_name}@{item.template_version}" if item.template_name else None}
                for item in rows]


@app.get("/v1/operator/queue-health", dependencies=[Operator])
def operator_queue_health() -> dict[str, int]:
    pending = Message.status.in_(("queued", "sending", "uncertain"))
    with Session() as session:
        pending_count = session.scalar(select(func.count()).select_from(Message).where(pending)) or 0
        oldest_queued_at = session.scalar(select(func.min(Message.queued_at)).where(pending))
    return _queue_health_payload(int(pending_count), oldest_queued_at)


@app.post("/v1/operator/products", response_model=ProductProvisionResponse, dependencies=[Operator])
def provision_product(payload: ProductProvisionRequest) -> ProductProvisionResponse:
    credential_hash = hashlib.sha256(payload.credential.get_secret_value().encode()).hexdigest()
    senders = [sender.lower() for sender in payload.senders]
    if len(senders) != len(set(senders)):
        raise HTTPException(status_code=422, detail="Sender list contains duplicates")
    with Session.begin() as session:
        session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:product_id))"), {"product_id": payload.product_id})
        product = session.get(ProductCredential, payload.product_id, with_for_update=True)
        if product:
            if product.token_hash != credential_hash:
                raise HTTPException(status_code=409, detail="Existing product credential cannot be replaced by provisioning")
            product.senders = senders
            product.daily_quota = payload.daily_quota
            product.enabled = True
        else:
            product = ProductCredential(product_id=payload.product_id, token_hash=credential_hash,
                                        senders=senders, daily_quota=payload.daily_quota, enabled=True)
            session.add(product)
    return ProductProvisionResponse(product_id=payload.product_id,
        mail_url=f"https://{'dev.' if settings.environment == 'dev' else ''}mailsender.goodmorning.mx/api/v1/messages",
        senders=senders, daily_quota=payload.daily_quota)


@app.post("/v1/events/ses", dependencies=[EventAuth])
def ses_event(event: dict) -> dict[str, bool]:
    try:
        event_id, provider_id, event_type = parse_ses_event(event)
    except ValueError:
        raise HTTPException(status_code=400, detail="Unsupported SES event")
    try:
        with Session.begin() as session:
            existing_event = session.get(ProviderEvent, event_id)
            message = session.scalar(select(Message).where(Message.provider_message_id == provider_id).with_for_update())
            if existing_event:
                if existing_event.provider_message_id != provider_id or existing_event.event_type != event_type:
                    raise HTTPException(status_code=409, detail="SES event ID was reused with different content")
                if message and existing_event.payload.get("linked") is not True:
                    apply_ses_event(message, existing_event.event_type)
                    existing_event.payload = {"linked": True}
                return {"accepted": True, "duplicate": True}
            session.add(ProviderEvent(event_id=event_id, provider_message_id=provider_id,
                                      event_type=event_type, payload={"linked": message is not None}))
            if message:
                apply_ses_event(message, event_type)
            session.flush()
    except IntegrityError:
        with Session.begin() as session:
            existing_event = session.get(ProviderEvent, event_id)
            if existing_event:
                if existing_event.provider_message_id != provider_id or existing_event.event_type != event_type:
                    raise HTTPException(status_code=409, detail="SES event ID was reused with different content")
                message = session.scalar(select(Message).where(Message.provider_message_id == provider_id).with_for_update())
                if message and existing_event.payload.get("linked") is not True:
                    apply_ses_event(message, existing_event.event_type)
                    existing_event.payload = {"linked": True}
                return {"accepted": True, "duplicate": True}
        raise
    return {"accepted": True, "duplicate": False}
