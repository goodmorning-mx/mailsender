# GoodMorning Mail Sender

Mail Sender is an independent transactional email service deployed through
the `mailsender` GoodMorning Factory product. PostgreSQL stores messages and
delivery attempts. The API commits a message before returning `202`; a
separate worker wakes on PostgreSQL notifications and also scans periodically.
DEV sends to private Mailpit. Production delivery stays disabled.

## Local Compose

From this directory, run:

```sh
docker compose up --build --wait
```

Open <http://localhost:8080/> and <http://localhost:8080/api/health>.
Compose exposes the web gateway on 8080 by default; set `MAILSENDER_PORT` if
that port is already occupied. FastAPI stays private on the Compose network.
API and worker share the `goodmorning-mailsender-backend:local` image and run
as separate processes. Postgres data persists in the `mailsender-postgres`
volume; the worker starts after API migrations finish. Mailpit's SMTP and web
ports remain private to the Compose network.

The local operator token is `local-operator-only`; the local demonstration
product credential is `local-product-only` and may send only from
`hello@example.net`. These values exist only in this local Compose file.
Product access is provisioned through authenticated
`POST /api/v1/operator/products`; the credential is hashed before it is stored.

## API contract

`POST /api/v1/messages` requires `Authorization: Bearer <product-credential>`
and an `Idempotency-Key` header. A sender must be authorized for the product.
The service returns `202` after the queue transaction commits, reuses the
message ID for the same key and content, and returns `409` if content changes
under an existing key. When delivery is disabled, it returns `503`.

CV purchase confirmations can supply the versioned template instead of raw
subject/body fields. Version `cv_purchase_confirmation@1` accepts `customer_name`,
`order_id`, `product_name`, `amount`, `currency`, and an HTTPS `cv_url`. The API
renders text and HTML, escapes HTML variables, and stores the template name and
version with the queued message. The operator panel never returns message bodies
or template variables.

`GET /api/v1/operator/messages` requires the operator bearer token and returns
message ID, product, type, state, queue age, and attempt count. Bodies and
credentials do not appear in the operator list or application logs.

## Coolify

Factory deploys the API, worker, and public frontend gateway as independent
applications from this directory. HTTPS terminates at Coolify. The gateway
serves the operator panel at `/` and proxies `/api/*` to FastAPI, stripping the
`/api` prefix. PostgreSQL is private and externally backed up. DEV's Mailpit
SMTP service is private; no Mailpit resource exists in production.

Expected public URLs:

- DEV: <https://dev.mailsender.goodmorning.mx>
- PROD: <https://mailsender.goodmorning.mx>

Production uses the same worker code with transport and delivery disabled
until SES identity, DNS, credentials, event delivery, and a controlled send
have been verified.

## Rollback

Revert the reviewed source change and promote the revert through Factory, or
select the last healthy deployment in Coolify. Keep the additive PostgreSQL
schema and data during application rollback; do not delete its volume.
