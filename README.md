# GoodMorning Mail Sender

Mail Sender is an independent GoodMorning service managed by GoodMorning
Factory. This first release provides a minimal status page and health API; mail
sending is disabled.

## Service layout

- `services/mailsender/frontend`: public Nginx gateway and static status page.
- `services/mailsender/backend`: FastAPI health and version endpoints.
- `services/mailsender/compose.yaml`: local Compose stack with separate API and
  web health checks plus the private hybrid frontend surfaces required by the
  Factory runtime version contract.
- `/frontend` and `/seo`: private hybrid surfaces retained for Factory version
  verification; the public root page is served by the Mail Sender gateway.

## Local run

```bash
MAILSENDER_PORT=38129 docker compose -f services/mailsender/compose.yaml up --build --wait
```

Open `http://localhost:38129/` and `http://localhost:38129/api/health`. The
API service is not published directly to the host. Set `MAILSENDER_PORT` to an
available port as needed.

## API

- `GET /health` reports `mail_sending_enabled: false`.
- `GET /version` reports the runtime source commit.
- On the public gateway, `/api/health` proxies to the API health endpoint.
- No send endpoint, mail provider, mail credentials, or database schema is
  included in this release.

## Coolify and promotion

Factory deploys the API and public gateway as independent applications. HTTPS
terminates at Coolify; the gateway serves `/` and routes `/api/*` to FastAPI.
DEV follows `dev` at `https://dev.mailsender.goodmorning.mx`. Production
follows `main` at `https://mailsender.goodmorning.mx` and is promoted by the
Factory release workflow after the DEV version is validated.

Email sending remains disabled in both environments. There are no database
migrations or persistent service data. Roll back by reverting the reviewed
release and promoting it through Factory, or selecting the last healthy
deployment in Coolify.
