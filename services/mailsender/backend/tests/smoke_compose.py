"""Black-box queue, idempotency, worker recovery, and Mailpit smoke check."""
from __future__ import annotations

import concurrent.futures
from email import policy
from email.parser import BytesParser
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
import uuid

BASE = os.getenv("MAILSENDER_BASE_URL", "http://127.0.0.1:8080")
COMPOSE = ["docker", "compose", "-p", os.getenv("MAILSENDER_COMPOSE_PROJECT", "mailsender-service"),
           "-f", "services/mailsender/compose.yaml"]
PRODUCT_TOKEN = "local-product-only"
OPERATOR_TOKEN = "local-operator-only"
EVENT_TOKEN = "local-event-only"


def request(path: str, *, method="GET", payload=None, token=None, key=None):
    headers = {}
    if payload is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if key:
        headers["Idempotency-Key"] = key
    req = urllib.request.Request(BASE + path, data=json.dumps(payload).encode() if payload is not None else None,
                                 headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            raw = response.read().decode()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        return exc.code, json.loads(raw) if raw.startswith("{") else raw


def message(subject: str):
    return {"message_type": "compose-smoke", "sender": "hello@example.net", "recipient": "qa@example.net",
            "subject": subject, "text_body": "Mail Sender smoke delivery", "html_body": "<p>smoke</p>"}


def mailpit_count_for_id(message_id: str) -> int:
    source = r'''import json, urllib.request
with urllib.request.urlopen("http://mailpit:8025/api/v1/messages", timeout=5) as r: data=json.load(r)
found=0
for item in data.get("messages", []):
    with urllib.request.urlopen("http://mailpit:8025/api/v1/message/" + item["ID"] + "/raw", timeout=5) as r: raw=r.read().decode(errors="replace")
    if "X-GM-Message-ID: " + __import__("sys").argv[1] in raw: found += 1
print(found)
'''
    result = subprocess.run([*COMPOSE, "exec", "-T", "api", "python", "-c", source, message_id],
                            capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        return 0
    return int(result.stdout.strip())


def mailpit_content_for_id(message_id: str) -> dict[str, str]:
    source = r'''import json, sys, urllib.request
with urllib.request.urlopen("http://mailpit:8025/api/v1/messages", timeout=5) as r: data=json.load(r)
for item in data.get("messages", []):
    with urllib.request.urlopen("http://mailpit:8025/api/v1/message/" + item["ID"] + "/raw", timeout=5) as r: raw=r.read()
    if ("X-GM-Message-ID: " + sys.argv[1]).encode() in raw:
        sys.stdout.buffer.write(raw)
        break
'''
    result = subprocess.run([*COMPOSE, "exec", "-T", "api", "python", "-c", source, message_id],
                            capture_output=True, timeout=30)
    if result.returncode != 0 or not result.stdout:
        return {}
    parsed = BytesParser(policy=policy.default).parsebytes(result.stdout)
    return {part.get_content_type(): part.get_content() for part in parsed.walk()
            if part.get_content_type() in {"text/plain", "text/html"}}


def wait_for_message(message_id: str, timeout=20):
    started = time.monotonic()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if mailpit_count_for_id(message_id) > 0:
            return time.monotonic() - started
        time.sleep(.25)
    raise AssertionError("Mailpit did not receive the queued message")


def deliver_once(key: str, title: str):
    status, body = request("/api/v1/messages", method="POST", payload=message(title), token=PRODUCT_TOKEN, key=key)
    assert status == 202, (status, body)
    return body["id"]


status, health = request("/api/health")
assert status == 200 and health["status"] == "ok" and health["mail_sending_enabled"] is True, health
status, version = request("/api/version")
assert status == 200 and version["schema_revision"] == "202612070001", version
for path in ("/", "/version.json", "/app/version.json"):
    with urllib.request.urlopen(BASE + path, timeout=10) as response:
        assert response.status == 200, path

# Ensure multiple independent workers can claim a single notification queue.
subprocess.run([*COMPOSE, "up", "-d", "--scale", "worker=2"], check=True, capture_output=True, text=True)
subprocess.run([*COMPOSE, "restart", "--timeout", "2", "worker"], check=True, capture_output=True, text=True)

same_key = "smoke-idempotency-" + uuid.uuid4().hex
payload = message("Idempotent smoke")
time.sleep(2)  # Let each restarted worker finish its startup scan before LISTEN/NOTIFY.
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
    results = list(pool.map(lambda _: request("/api/v1/messages", method="POST", payload=payload,
        token=PRODUCT_TOKEN, key=same_key), range(8)))
assert all(status in {200, 202} for status, _ in results), results
same_ids = {body["id"] for _, body in results}
assert len(same_ids) == 1, results
message_id = same_ids.pop()
notification_latency = wait_for_message(message_id)
assert mailpit_count_for_id(message_id) == 1
assert notification_latency < 5, notification_latency

changed_status, _ = request("/api/v1/messages", method="POST", payload={**payload, "subject": "Changed"},
                            token=PRODUCT_TOKEN, key=same_key)
assert changed_status == 409, changed_status
wrong_sender_status, _ = request("/api/v1/messages", method="POST",
    payload={**message("Wrong sender"), "sender": "other@example.net"}, token=PRODUCT_TOKEN,
    key="smoke-forbidden-sender-" + uuid.uuid4().hex)
assert wrong_sender_status == 403

# Persist an accepted item while workers are stopped, recreate containers but
# keep the PostgreSQL volume, and verify one delivery after recovery.
subprocess.run([*COMPOSE, "stop", "worker"], check=True, capture_output=True, text=True)
pending_key = "smoke-recovery-" + uuid.uuid4().hex
pending_payload = message("Recovery after restart")
first_status, first = request("/api/v1/messages", method="POST", payload=pending_payload, token=PRODUCT_TOKEN, key=pending_key)
replay_status, replay = request("/api/v1/messages", method="POST", payload=pending_payload, token=PRODUCT_TOKEN, key=pending_key)
assert first_status == 202 and replay_status == 200 and first["id"] == replay["id"], (first_status, replay_status)
subprocess.run([*COMPOSE, "restart", "postgres", "api"], check=True, capture_output=True, text=True)
subprocess.run([*COMPOSE, "up", "-d", "--scale", "worker=2"], check=True, capture_output=True, text=True)
wait_for_message(first["id"])
assert mailpit_count_for_id(first["id"]) == 1

panel_status, rows = request("/api/v1/operator/messages", token=OPERATOR_TOKEN)
assert panel_status == 200 and any(row["id"] == first["id"] for row in rows), panel_status
denied_status, _ = request("/api/v1/operator/messages", token=PRODUCT_TOKEN)
assert denied_status == 403, denied_status

template_payload = {
    "message_type": "purchase_confirmation",
    "sender": "hello@example.net",
    "recipient": "qa@example.net",
    "template": {
        "name": "cv_purchase_confirmation",
        "version": "1",
        "variables": {
            "customer_name": "Ana <script>alert(1)</script>",
            "order_id": "smoke-order-" + uuid.uuid4().hex,
            "product_name": "CV Profesional",
            "amount": "499.00",
            "currency": "mxn",
            "cv_url": "https://dev.cv.goodmorning.mx/cv/smoke/export",
        },
    },
}
template_status, template_message = request("/api/v1/messages", method="POST", payload=template_payload,
    token=PRODUCT_TOKEN, key="smoke-template-" + uuid.uuid4().hex)
assert template_status == 202, (template_status, template_message)
wait_for_message(template_message["id"])
rendered = mailpit_content_for_id(template_message["id"])
assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered.get("text/html", "")
assert "<script>alert(1)</script>" in rendered.get("text/plain", "")
panel_status, rows = request("/api/v1/operator/messages", token=OPERATOR_TOKEN)
template_row = next((row for row in rows if row["id"] == template_message["id"]), None)
assert panel_status == 200 and template_row and template_row["template"] == "cv_purchase_confirmation@1"
assert not {"text_body", "html_body", "recipient", "sender"}.intersection(template_row)

# Accept an SES event before the worker has committed the provider ID, then
# reconcile it after the provider ID becomes available. EventBridge retries
# must remain idempotent throughout that ordering window.
provider_id = "ses-compose-smoke-" + uuid.uuid4().hex
event = {"id": "ses-event-" + uuid.uuid4().hex, "source": "aws.ses",
         "detail-type": "Email Bounced",
         "detail": {"eventType": "Bounce", "mail": {"messageId": provider_id}}}
event_status, event_result = request("/api/v1/events/ses", method="POST", payload=event, token=EVENT_TOKEN)
assert event_status == 200 and event_result == {"accepted": True, "duplicate": False}, (event_status, event_result)
duplicate_status, duplicate_result = request("/api/v1/events/ses", method="POST", payload=event, token=EVENT_TOKEN)
assert duplicate_status == 200 and duplicate_result == {"accepted": True, "duplicate": True}, (duplicate_status, duplicate_result)

set_provider_id_source = '''import sys
from app.database import make_session_factory
from app.models import Message
from app.config import get_settings
_, Session = make_session_factory(get_settings().database_url)
with Session.begin() as session:
    session.get(Message, sys.argv[1]).provider_message_id = sys.argv[2]
'''
subprocess.run([*COMPOSE, "exec", "-T", "api", "python", "-c", set_provider_id_source,
                template_message["id"], provider_id], check=True, capture_output=True, text=True)
reconcile_source = '''from app.config import get_settings
from app.database import make_session_factory
from app.worker import reconcile_provider_events
_, Session = make_session_factory(get_settings().database_url)
reconcile_provider_events(Session)
'''
subprocess.run([*COMPOSE, "exec", "-T", "worker", "python", "-c", reconcile_source],
               check=True, capture_output=True, text=True)
panel_status, rows = request("/api/v1/operator/messages", token=OPERATOR_TOKEN)
event_row = next((row for row in rows if row["id"] == template_message["id"]), None)
assert panel_status == 200 and event_row and event_row["status"] == "bounced", (panel_status, event_row)
duplicate_status, duplicate_result = request("/api/v1/events/ses", method="POST", payload=event, token=EVENT_TOKEN)
assert duplicate_status == 200 and duplicate_result == {"accepted": True, "duplicate": True}, (duplicate_status, duplicate_result)

print(json.dumps({"status": "ok", "concurrent_idempotency": "one_id", "mailpit_deliveries": "verified_by_message_id",
                  "notification_latency_seconds": round(notification_latency, 2),
                  "recovery_after_container_restart": "ok", "operator_panel": "ok",
                  "versioned_template": "rendered_and_audited", "ses_orphan_event": "reconciled_idempotently"}))
