from __future__ import annotations

from typing import Any


_EVENT_STATUSES = {
    "send": "accepted",
    "delivery": "delivered",
    "deliverydelay": "accepted",
    "bounce": "bounced",
    "complaint": "complained",
    "reject": "failed",
}

_STATUS_PRIORITY = {
    "queued": 0,
    "reserved": 0,
    "sending": 0,
    "uncertain": 0,
    "accepted": 10,
    "delivered": 20,
    "failed": 30,
    "bounced": 40,
    "complained": 50,
}


def parse_ses_event(event: dict[str, Any]) -> tuple[str, str, str]:
    event_id = str(event.get("id", "")).strip()
    detail = event.get("detail") if isinstance(event.get("detail"), dict) else event
    mail = detail.get("mail", {}) if isinstance(detail.get("mail"), dict) else {}
    provider_id = str(mail.get("messageId", detail.get("mailMessageId", ""))).strip()
    raw_type = str(detail.get("eventType", detail.get("notificationType", "")))
    event_type = "".join(char for char in raw_type.lower() if char.isalnum())
    if not event_id or not provider_id or event_type not in _EVENT_STATUSES:
        raise ValueError("Unsupported SES event")
    return event_id, provider_id, event_type


def apply_ses_event(message: Any, event_type: str) -> None:
    """Apply SES state without allowing delayed events to move it backwards."""
    new_status = _EVENT_STATUSES[event_type]
    current_priority = _STATUS_PRIORITY.get(message.status, 0)
    if _STATUS_PRIORITY[new_status] > current_priority:
        message.status = new_status
