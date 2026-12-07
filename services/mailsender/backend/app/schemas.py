from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, StringConstraints, field_validator, model_validator


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class MessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_type: Annotated[str, Field(min_length=1, max_length=100)]
    sender: EmailStr
    recipient: EmailStr
    subject: Annotated[str, Field(min_length=1, max_length=998)] | None = None
    text_body: Annotated[str, Field(min_length=1, max_length=500_000)] | None = None
    html_body: Annotated[str | None, Field(max_length=1_000_000)] = None
    template: CVPurchaseConfirmationTemplate | None = None

    @model_validator(mode="after")
    def validate_content_source(self):
        if self.template is None:
            if self.subject is None or self.text_body is None:
                raise ValueError("subject and text_body are required when template is omitted")
        else:
            if self.subject is not None or self.text_body is not None or self.html_body is not None:
                raise ValueError("template messages cannot include pre-rendered content")
            if self.message_type != "purchase_confirmation":
                raise ValueError("cv_purchase_confirmation requires message_type purchase_confirmation")
        return self


class CVPurchaseConfirmationVariables(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    order_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    product_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    amount: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    currency: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z]{3}$")]
    cv_url: HttpUrl

    @field_validator("customer_name", "order_id", "product_name", "amount", "currency")
    @classmethod
    def reject_control_characters(cls, value: str) -> str:
        if re.search(r"[\x00-\x1f\x7f]", value):
            raise ValueError("template variables must not contain control characters")
        return value

    @field_validator("cv_url")
    @classmethod
    def require_https_cv_url(cls, value: HttpUrl) -> HttpUrl:
        if value.scheme != "https" or value.host not in {"cv.goodmorning.mx", "dev.cv.goodmorning.mx"}:
            raise ValueError("cv_url must use HTTPS on a GoodMorning CV domain")
        return value


class CVPurchaseConfirmationTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Literal["cv_purchase_confirmation"]
    version: Literal["1"]
    variables: CVPurchaseConfirmationVariables


MessageRequest.model_rebuild()


class MessageAccepted(BaseModel):
    id: str
    status: str = "queued"
