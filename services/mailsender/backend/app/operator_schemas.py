from pydantic import BaseModel, EmailStr, Field, SecretStr


class ProductProvisionRequest(BaseModel):
    product_id: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")
    credential: SecretStr = Field(min_length=24, max_length=256)
    senders: list[EmailStr] = Field(min_length=1, max_length=20)
    daily_quota: int = Field(default=1000, ge=1, le=100_000)


class ProductProvisionResponse(BaseModel):
    product_id: str
    mail_url: str
    senders: list[str]
    daily_quota: int
    credential_configured: bool = True
