from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

import psycopg
from sqlalchemy import select, text

from app.config import get_settings
from app.database import make_session_factory
from app.models import Attempt, Message, ProviderEvent
from app.ses_events import apply_ses_event
from app.transport import DefinitiveDeliveryError, UncertainDeliveryError, deliver

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("mailsender.worker")


def reconcile_provider_events(Session) -> None:
    """Link events received just before their provider message ID was committed."""
    with Session.begin() as session:
        provider_ids = session.scalars(select(ProviderEvent.provider_message_id).where(
            text("payload ->> 'linked' = 'false'")
        ).distinct()).all()
        # Always lock the message before its events. process_one follows the
        # same order when it commits the SES response, avoiding deadlocks.
        for provider_id in provider_ids:
            message = session.scalar(select(Message).where(
                Message.provider_message_id == provider_id
            ).with_for_update(skip_locked=True))
            if not message:
                continue
            pending = session.scalars(select(ProviderEvent).where(
                ProviderEvent.provider_message_id == provider_id,
                text("payload ->> 'linked' = 'false'"),
            ).order_by(ProviderEvent.received_at).with_for_update(skip_locked=True)).all()
            for event in pending:
                apply_ses_event(message, event.event_type)
                event.payload = {"linked": True}


def _psycopg_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def recover_expired(Session, reservation_seconds: int) -> None:
    now = datetime.now(timezone.utc)
    with Session.begin() as session:
        stale = session.scalars(select(Message).where(Message.status == "sending", Message.reserved_until < now).with_for_update(skip_locked=True)).all()
        for message in stale:
            attempt = session.scalar(select(Attempt).where(Attempt.message_id == message.id, Attempt.status == "sending").order_by(Attempt.attempt_number.desc()).limit(1).with_for_update())
            if attempt:
                attempt.status = "uncertain"
                attempt.error_code = "reservation_expired_during_delivery"
                attempt.finished_at = now
            message.status = "uncertain"
            message.last_error_code = "delivery_outcome_uncertain"
            message.reserved_until = None
        session.execute(text("UPDATE messages SET status='queued', reserved_until=NULL WHERE status='reserved' AND reserved_until < now()"))


def claim_one(Session, settings):
    now = datetime.now(timezone.utc)
    with Session.begin() as session:
        message = session.scalar(select(Message).where(Message.status == "queued", Message.available_at <= now,
            Message.attempt_count < settings.max_attempts).order_by(Message.queued_at).with_for_update(skip_locked=True).limit(1))
        if not message:
            return None
        message.status = "sending"
        message.reserved_until = now + timedelta(seconds=settings.reservation_seconds)
        message.attempt_count += 1
        attempt = Attempt(message_id=message.id, attempt_number=message.attempt_count, status="sending")
        session.add(attempt)
        session.flush()
        claimed_id = str(message.id)
    return claimed_id


def process_one(Session, message_id: str, settings) -> None:
    with Session() as session:
        message = session.get(Message, message_id)
        if not message:
            return
        # Keep a detached copy; the provider call happens outside the DB transaction.
        payload = Message(id=message.id, product_id=message.product_id, message_type=message.message_type, sender=message.sender,
                          recipient=message.recipient, subject=message.subject, text_body=message.text_body,
                          html_body=message.html_body)
        attempt_number = message.attempt_count
    try:
        provider_id = deliver(payload, settings)
    except DefinitiveDeliveryError as exc:
        now = datetime.now(timezone.utc)
        retry = exc.code < 500 and attempt_number < settings.max_attempts
        with Session.begin() as session:
            message = session.get(Message, message_id, with_for_update=True)
            attempt = session.scalar(select(Attempt).where(Attempt.message_id == message_id, Attempt.attempt_number == attempt_number).with_for_update())
            if message and attempt:
                attempt.status = "retryable_failure" if retry else "failed"
                attempt.error_code = f"provider_rejected_{exc.code}"
                attempt.finished_at = now
                message.status = "queued" if retry else "failed"
                message.last_error_code = attempt.error_code
                message.available_at = now + timedelta(seconds=settings.retry_seconds)
                message.reserved_until = None
    except UncertainDeliveryError as exc:
        now = datetime.now(timezone.utc)
        with Session.begin() as session:
            message = session.get(Message, message_id, with_for_update=True)
            attempt = session.scalar(select(Attempt).where(Attempt.message_id == message_id, Attempt.attempt_number == attempt_number).with_for_update())
            if message and attempt:
                attempt.status = "uncertain"
                attempt.error_code = str(exc)[:100]
                attempt.finished_at = now
                message.status = "uncertain"
                message.last_error_code = str(exc)[:100]
                message.reserved_until = None
    else:
        now = datetime.now(timezone.utc)
        with Session.begin() as session:
            message = session.get(Message, message_id, with_for_update=True)
            attempt = session.scalar(select(Attempt).where(Attempt.message_id == message_id, Attempt.attempt_number == attempt_number).with_for_update())
            if message and attempt:
                attempt.status = "accepted"
                attempt.provider_message_id = provider_id
                attempt.finished_at = now
                message.provider_message_id = provider_id
                message.status = "accepted"
                message.reserved_until = None
                if provider_id:
                    pending = session.scalars(select(ProviderEvent).where(
                        ProviderEvent.provider_message_id == provider_id
                    ).order_by(ProviderEvent.received_at).with_for_update(skip_locked=True)).all()
                    for event in pending:
                        if event.payload.get("linked") is not True:
                            apply_ses_event(message, event.event_type)
                            event.payload = {"linked": True}


def run() -> None:
    settings = get_settings()
    _, Session = make_session_factory(settings.database_url)
    listen = _psycopg_url(settings.database_url)
    # Subscribe before checking the queue to close the startup/reconnect race.
    while True:
        try:
            with psycopg.connect(listen, autocommit=True) as connection:
                connection.execute("LISTEN mailsender_queue")
                logger.info("Queue listener connected")
                last_sweep = 0.0
                while True:
                    now = time.monotonic()
                    if last_sweep == 0.0 or now - last_sweep >= settings.queue_scan_interval_seconds:
                        recover_expired(Session, settings.reservation_seconds)
                        reconcile_provider_events(Session)
                        last_sweep = now
                    message_id = claim_one(Session, settings)
                    if message_id:
                        process_one(Session, message_id, settings)
                        continue
                    # Sleep until PostgreSQL wakes this connection or the
                    # periodic recovery/queue scan interval expires.
                    for _notification in connection.notifies(timeout=settings.queue_scan_interval_seconds, stop_after=1):
                        pass
        except Exception:
            logger.exception("Queue listener failed; reconnecting")
            time.sleep(2)


if __name__ == "__main__":
    run()
