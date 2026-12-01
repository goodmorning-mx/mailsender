import pytest
from pydantic import ValidationError

from app.main import _payload_hash
from app.schemas import MessageRequest
from app.transport import DefinitiveDeliveryError, deliver
from app.config import Settings


def sample_message(**changes):
    values = {
        "message_type": "test",
        "sender": "hello@example.net",
        "recipient": "qa@example.net",
        "subject": "Mail Sender test",
        "text_body": "test body",
    }
    values.update(changes)
    return MessageRequest(**values)


def test_idempotency_hash_is_stable_and_content_sensitive():
    first = sample_message()
    reordered = MessageRequest(**dict(reversed(list(first.model_dump().items()))))
    changed = sample_message(subject="different")
    assert _payload_hash(first) == _payload_hash(reordered)
    assert _payload_hash(first) != _payload_hash(changed)


def test_email_validation_rejects_invalid_sender():
    with pytest.raises(ValidationError):
        sample_message(sender="not-an-email")


def test_transport_refuses_to_deliver_when_disabled():
    settings = Settings(
        database_url="postgresql+psycopg://x:x@localhost/x", environment="production",
        mail_transport="disabled", mail_sending_enabled=False, smtp_host="mailpit", smtp_port=1025,
        ses_region="", operator_token="", event_token="", product_credentials={},
    )
    with pytest.raises(DefinitiveDeliveryError):
        deliver(sample_message(), settings)
