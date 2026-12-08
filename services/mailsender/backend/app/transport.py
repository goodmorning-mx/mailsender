from __future__ import annotations

import smtplib
from email.message import EmailMessage

from app.config import Settings
from app.models import Message


class DefinitiveDeliveryError(Exception):
    def __init__(self, code: int):
        self.code = code
        super().__init__(f"provider_rejected_{code}")


class UncertainDeliveryError(Exception):
    pass


def deliver(message: Message, settings: Settings) -> str | None:
    if not settings.mail_sending_enabled:
        raise DefinitiveDeliveryError(503)
    if settings.mail_transport == "mailpit":
        email = EmailMessage()
        email["From"] = message.sender
        email["To"] = message.recipient
        email["Subject"] = message.subject
        email["X-GM-Message-ID"] = str(message.id)
        email.set_content(message.text_body)
        if message.html_body:
            email.add_alternative(message.html_body, subtype="html")
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
                refused = smtp.send_message(email)
                if refused:
                    raise DefinitiveDeliveryError(550)
            return None
        except smtplib.SMTPResponseException as exc:
            raise DefinitiveDeliveryError(exc.smtp_code) from None
        except DefinitiveDeliveryError:
            raise
        except Exception as exc:
            raise UncertainDeliveryError("smtp_outcome_uncertain") from exc
    if settings.mail_transport == "ses":
        try:
            import boto3
            from botocore.exceptions import ClientError
            client = boto3.client("sesv2", region_name=settings.ses_region)
            body: dict[str, dict[str, str]] = {"Text": {"Data": message.text_body, "Charset": "UTF-8"}}
            if message.html_body:
                body["Html"] = {"Data": message.html_body, "Charset": "UTF-8"}
            request = dict(FromEmailAddress=message.sender,
                Destination={"ToAddresses": [message.recipient]},
                Content={"Simple": {"Subject": {"Data": message.subject, "Charset": "UTF-8"}, "Body": body}})
            if settings.ses_configuration_set:
                request["ConfigurationSetName"] = settings.ses_configuration_set
            result = client.send_email(**request)
            return str(result["MessageId"])
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", "ProviderError"))
            raise DefinitiveDeliveryError(400 if code in {"MessageRejected", "MailFromDomainNotVerifiedException"} else 500) from None
        except Exception as exc:
            raise UncertainDeliveryError("ses_outcome_uncertain") from exc
    raise DefinitiveDeliveryError(503)
