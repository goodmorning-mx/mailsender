import os

from fastapi import FastAPI

app = FastAPI(
    title="GoodMorning Mail Sender",
    version="0.1.0",
    openapi_url=None,
    docs_url=None,
    redoc_url=None,
)


@app.get("/health")
def health() -> dict[str, str | bool]:
    return {
        "status": "ok",
        "service": "goodmorning-mailsender",
        "environment": os.getenv("APP_ENV", "local"),
        "version": "0.1.0",
        "mail_sending_enabled": False,
    }


@app.get("/version")
def version() -> dict[str, str]:
    return {
        "service": "goodmorning-mailsender",
        "commit_sha": os.getenv("SOURCE_COMMIT", "unknown"),
    }
