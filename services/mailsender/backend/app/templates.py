from __future__ import annotations

from dataclasses import dataclass
from html import escape

from app.schemas import CVPurchaseConfirmationTemplate


@dataclass(frozen=True)
class RenderedTemplate:
    name: str
    version: str
    subject: str
    text_body: str
    html_body: str


def render_template(template: CVPurchaseConfirmationTemplate) -> RenderedTemplate:
    """Render an immutable, explicitly versioned transactional template."""
    values = template.variables.model_dump(mode="json")
    name = escape(values["customer_name"])
    order_id = escape(values["order_id"])
    product_name = escape(values["product_name"])
    amount = escape(values["amount"])
    currency = escape(values["currency"])
    cv_url = escape(values["cv_url"], quote=True)

    return RenderedTemplate(
        name=template.name,
        version=template.version,
        subject=f"Confirmación de compra: {values['product_name']}",
        text_body=(
            f"Hola {values['customer_name']},\n\n"
            f"Confirmamos tu compra de {values['product_name']}.\n"
            f"Orden: {values['order_id']}\n"
            f"Total: {values['amount']} {values['currency']}\n\n"
            f"Puedes abrir tu CV aquí: {values['cv_url']}\n"
        ),
        html_body=(
            "<!doctype html><html lang=\"es\"><body>"
            f"<p>Hola {name},</p>"
            f"<p>Confirmamos tu compra de <strong>{product_name}</strong>.</p>"
            f"<p>Orden: <strong>{order_id}</strong><br>"
            f"Total: <strong>{amount} {currency}</strong></p>"
            f"<p><a href=\"{cv_url}\">Abrir mi CV</a></p>"
            "</body></html>"
        ),
    )
