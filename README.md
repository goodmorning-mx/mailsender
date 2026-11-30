# GoodMorning Mail Sender

Mail Sender is an independent GoodMorning transactional mail service managed
by GoodMorning Factory. Development accepts authenticated requests into
PostgreSQL and delivers them to private Mailpit. Production keeps delivery
disabled until SES, DNS, authenticated events, and a controlled send have been
verified.

## Service layout

- `services/mailsender/backend`: FastAPI, Alembic migrations, and a separate
  PostgreSQL `LISTEN` worker. API and worker use the same Docker image.
- `services/mailsender/frontend`: public operator page and gateway for `/api`.
- `services/mailsender/mailpit`: DEV-only private SMTP service.
- `services/mailsender/compose.yaml`: isolated local stack with PostgreSQL
  volume and health checks.
- `/frontend` and `/seo`: private hybrid surfaces kept for Factory runtime
  version verification.

## Local run and integration check

```bash
docker compose -p mailsender-service \
  -f services/mailsender/compose.yaml up --build --wait
python services/mailsender/backend/tests/smoke_compose.py
```

Open `http://localhost:8080/` and `http://localhost:8080/api/health`. Compose
does not publish FastAPI, PostgreSQL, or Mailpit's SMTP/UI ports. Set
`MAILSENDER_PORT` when host port 8080 is occupied.

The local operator token is `local-operator-only`; the local demo product
credential is `local-product-only`, allowed to send from `hello@example.net`.
These placeholders exist only in Compose and are not deployment secrets.

## API

- `POST /api/v1/messages` requires a product bearer token and `Idempotency-Key`.
  It returns `202` only after commit. A replay with identical content returns
  the same ID; changed content under that key returns `409`.
- `POST /api/v1/operator/products` provisions a product credential, sender
  allowlist, and daily quota. Credentials are hashed in Postgres; reprovisioning
  preserves an existing credential and refuses implicit rotation.
- `GET /api/v1/operator/messages` requires the operator token and exposes ID,
  product, type, status, queue age, provider ID, and attempt count. Product
  credentials cannot access the panel.
- `POST /api/v1/events/ses` authenticates and idempotently records SES events.
- `/api/health` checks both the database connection and required schema.

Message bodies, credentials, and tokens are omitted from request and worker
logs. Delivery outcomes that may have reached a provider become `uncertain`
and are not retried automatically.

## Coolify

Factory owns resource creation and promotion. It deploys separate API, worker,
gateway, and PostgreSQL resources from the reviewed manifests. DEV adds private
Mailpit and uses SMTP only. PROD sets both transport and delivery to disabled.
The application code contains an SES HTTPS adapter and an authenticated
EventBridge endpoint, but production sending remains closed until the external
provider configuration and mailbox/bounce checks are completed.

Expected public URLs:

- DEV: <https://dev.mailsender.goodmorning.mx>
- PROD: <https://mailsender.goodmorning.mx>

Keep the PostgreSQL volume and external backups during rollback. Revert code
through a pull request and let Factory promote the same validated source SHA.
