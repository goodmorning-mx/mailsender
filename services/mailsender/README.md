# GoodMorning Mail Sender

Mail Sender is an independent service deployed through the `mailsender`
GoodMorning Factory product. The first release is a status-only surface. Mail
delivery is disabled and the API intentionally has no send endpoint.

## Local Compose

From this directory, run:

```sh
docker compose up --build --wait
```

Open <http://localhost:8080/> and <http://localhost:8080/api/health>.
Compose exposes the web gateway on 8080 by default; set `MAILSENDER_PORT` if
that port is already occupied. FastAPI stays private on the Compose network.
The API and web containers have separate health checks.

## Coolify

Factory deploys the API and the public frontend gateway as independent
applications from this directory. HTTPS terminates at Coolify. The gateway
serves the page at `/` and proxies `/api/*` to FastAPI, stripping the `/api`
prefix. The product's hybrid React and Next surfaces remain private and retain
the template's runtime version checks.

Expected public URLs:

- DEV: <https://dev.mailsender.goodmorning.mx>
- PROD: <https://mailsender.goodmorning.mx>

No mail provider configuration or secret is required. Do not add one until a
later reviewed release explicitly enables delivery.

## Rollback

Revert the reviewed source change and promote the revert through Factory, or
select the last healthy deployment in Coolify. The service has no persistent
data or migrations. Mail delivery remains disabled in every version in this
release.
