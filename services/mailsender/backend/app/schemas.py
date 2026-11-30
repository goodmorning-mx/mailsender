from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints
from typing import Annotated


ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class MessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_type: Annotated[str, Field(min_length=1, max_length=100)]
    sender: EmailStr
    recipient: EmailStr
    subject: Annotated[str, Field(min_length=1, max_length=998)]
    text_body: Annotated[str, Field(min_length=1, max_length=500_000)]
    html_body: Annotated[str | None, Field(max_length=1_000_000)] = None


class MessageAccepted(BaseModel):
    id: str
    status: str = "queued"
