from __future__ import annotations

import json
import os
from urllib.parse import urlparse
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    environment: str
    mail_transport: str
    mail_sending_enabled: bool
    smtp_host: str
    smtp_port: int
    ses_region: str
    operator_token: str
    event_token: str
    product_credentials: dict[str, dict[str, object]]
    ses_configuration_set: str = ""
    max_attempts: int = 5
    reservation_seconds: int = 120
    retry_seconds: int = 30
    queue_scan_interval_seconds: int = 30


def get_settings() -> Settings:
    credentials = json.loads(os.getenv("MAILSENDER_PRODUCT_CREDENTIALS", "{}"))
    if not isinstance(credentials, dict):
        raise ValueError("MAILSENDER_PRODUCT_CREDENTIALS must be a JSON object")
    transport = os.getenv("MAIL_TRANSPORT", "disabled")
    if transport not in {"disabled", "mailpit", "ses"}:
        raise ValueError("MAIL_TRANSPORT must be disabled, mailpit, or ses")
    smtp_url = os.getenv("SMTP_URL", "")
    parsed_smtp_url = urlparse(smtp_url) if smtp_url else None
    if parsed_smtp_url and parsed_smtp_url.scheme not in {"smtp", "http"}:
        raise ValueError("SMTP_URL must use smtp:// or http://")
    return Settings(
        database_url=os.getenv("DATABASE_URL", "postgresql+psycopg://mailsender:mailsender@postgres:5432/mailsender"),
        environment=os.getenv("APP_ENV", "local"),
        mail_transport=transport,
        mail_sending_enabled=os.getenv("MAIL_SENDING_ENABLED", "false").lower() == "true",
        smtp_host=(parsed_smtp_url.hostname if parsed_smtp_url else os.getenv("SMTP_HOST", "mailpit")) or "mailpit",
        smtp_port=(parsed_smtp_url.port if parsed_smtp_url else int(os.getenv("SMTP_PORT", "1025"))) or 1025,
        ses_region=os.getenv("SES_REGION", "us-east-1"),
        ses_configuration_set=os.getenv("SES_CONFIGURATION_SET", ""),
        operator_token=os.getenv("MAILSENDER_OPERATOR_TOKEN", ""),
        event_token=os.getenv("MAILSENDER_EVENT_TOKEN", ""),
        product_credentials=credentials,
        max_attempts=int(os.getenv("MAIL_MAX_ATTEMPTS", "5")),
        reservation_seconds=int(os.getenv("MAIL_RESERVATION_SECONDS", "120")),
        retry_seconds=int(os.getenv("MAIL_RETRY_SECONDS", "30")),
        queue_scan_interval_seconds=int(os.getenv("MAIL_QUEUE_SCAN_INTERVAL_SECONDS", "30")),
    )
