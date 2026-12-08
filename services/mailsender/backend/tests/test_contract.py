import sys
import types

import pytest
from pydantic import ValidationError

from app.main import _payload_hash, _queue_health_payload
from app.schemas import CVPurchaseConfirmationTemplate, MessageRequest
from app.templates import render_template
from app.transport import DefinitiveDeliveryError, deliver
from app.config import Settings
from app.ses_events import apply_ses_event, parse_ses_event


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


def test_queue_health_reports_the_oldest_pending_age_without_message_data():
    from datetime import datetime, timedelta, timezone

    payload = _queue_health_payload(3, datetime.now(timezone.utc) - timedelta(seconds=95))
    assert payload["pending_count"] == 3
    assert payload["oldest_pending_age_seconds"] >= 95
    assert _queue_health_payload(0, None) == {
        "pending_count": 0,
        "oldest_pending_age_seconds": 0,
    }


def test_email_validation_rejects_invalid_sender():
    with pytest.raises(ValidationError):
        sample_message(sender="not-an-email")


def test_versioned_cv_purchase_template_escapes_html_and_keeps_revision():
    template = CVPurchaseConfirmationTemplate.model_validate({
        "name": "cv_purchase_confirmation",
        "version": "1",
        "variables": {
            "customer_name": "Ana <script>alert(1)</script>",
            "order_id": "order-123",
            "product_name": "CV Profesional",
            "amount": "499.00",
            "currency": "mxn",
            "cv_url": "https://dev.cv.goodmorning.mx/cv/abc/export",
        },
    })
    rendered = render_template(template)
    assert rendered.name == "cv_purchase_confirmation"
    assert rendered.version == "1"
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered.html_body
    assert "<script>alert(1)</script>" not in rendered.html_body
    assert "CV Profesional" in rendered.text_body


def test_versioned_cv_purchase_template_rejects_unsupported_version_and_http_url():
    payload = {
        "name": "cv_purchase_confirmation",
        "version": "1",
        "variables": {
            "customer_name": "Ana",
            "order_id": "order-123",
            "product_name": "CV Profesional",
            "amount": "499.00",
            "currency": "MXN",
            "cv_url": "http://dev.cv.goodmorning.mx/cv/abc/export",
        },
    }
    with pytest.raises(ValidationError):
        CVPurchaseConfirmationTemplate.model_validate(payload)
    with pytest.raises(ValidationError):
        CVPurchaseConfirmationTemplate.model_validate({**payload, "version": "2"})
    with pytest.raises(ValidationError):
        CVPurchaseConfirmationTemplate.model_validate({
            **payload,
            "variables": {**payload["variables"], "cv_url": "https://example.net/cv/abc"},
        })
    with pytest.raises(ValidationError):
        CVPurchaseConfirmationTemplate.model_validate({
            **payload,
            "variables": {**payload["variables"], "product_name": "CV\nBcc: attacker@example.net"},
        })


def test_transport_refuses_to_deliver_when_disabled():
    settings = Settings(
        database_url="postgresql+psycopg://x:x@localhost/x", environment="production",
        mail_transport="disabled", mail_sending_enabled=False, smtp_host="mailpit", smtp_port=1025,
        ses_region="", operator_token="", event_token="", product_credentials={},
    )
    with pytest.raises(DefinitiveDeliveryError):
        deliver(sample_message(), settings)


def test_ses_transport_uses_the_configured_event_publishing_set(monkeypatch):
    requests = []

    class FakeSesClient:
        def send_email(self, **request):
            requests.append(request)
            return {"MessageId": "ses-message-123"}

    boto3 = types.ModuleType("boto3")
    boto3.client = lambda service, region_name: FakeSesClient()
    botocore = types.ModuleType("botocore")
    exceptions = types.ModuleType("botocore.exceptions")
    exceptions.ClientError = type("ClientError", (Exception,), {})
    botocore.exceptions = exceptions
    monkeypatch.setitem(sys.modules, "boto3", boto3)
    monkeypatch.setitem(sys.modules, "botocore", botocore)
    monkeypatch.setitem(sys.modules, "botocore.exceptions", exceptions)
    settings = Settings(
        database_url="postgresql+psycopg://x:x@localhost/x", environment="production",
        mail_transport="ses", mail_sending_enabled=True, smtp_host="mailpit", smtp_port=1025,
        ses_region="us-east-1", operator_token="", event_token="", product_credentials={},
        ses_configuration_set="goodmorning-mailsender-production",
    )

    assert deliver(sample_message(), settings) == "ses-message-123"
    assert requests[0]["ConfigurationSetName"] == "goodmorning-mailsender-production"
    assert requests[0]["FromEmailAddress"] == "hello@example.net"


def test_ses_eventbridge_event_type_is_normalized():
    event = {"id": "evt-1", "detail": {"eventType": "DeliveryDelay", "mail": {"messageId": "ses-1"}}}
    assert parse_ses_event(event) == ("evt-1", "ses-1", "deliverydelay")


def test_ses_event_parser_rejects_missing_provider_ids_and_unknown_types():
    with pytest.raises(ValueError):
        parse_ses_event({"id": "evt-1", "detail": {"eventType": "delivery"}})
    with pytest.raises(ValueError):
        parse_ses_event({"id": "evt-1", "detail": {"eventType": "open", "mail": {"messageId": "ses-1"}}})


def test_ses_events_do_not_regress_a_message_when_arriving_out_of_order():
    from types import SimpleNamespace

    message = SimpleNamespace(status="bounced")
    apply_ses_event(message, "delivery")
    assert message.status == "bounced"
    apply_ses_event(message, "complaint")
    assert message.status == "complained"
