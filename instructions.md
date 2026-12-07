# mailsender · instrucciones para agentes

Este archivo es parte del contrato operativo de un producto administrado por
GoodMorning Factory. La sección entre los marcadores `FACTORY MANAGED` es
generada por Factory desde el manifiesto versionado y puede cambiar cuando
cambia el contrato de la plataforma.

<!-- GOODMORNING FACTORY: MANAGED START -->
## Contexto administrado · contrato v1

GoodMorning Factory administra este producto. El repositorio del producto es la fuente de verdad de la aplicación; Factory es la fuente de verdad de su provisionamiento y operación.

- Producto: `mailsender`
- Repositorio: `goodmorning-mx/mailsender`
- Topología: `resources-v3`
- Rama de desarrollo integrada: `dev`
- DEV frontend: `dev.mailsender.goodmorning.mx`
- PROD esperado: `https://mailsender.goodmorning.mx`
- Perfil frontend: `hybrid` (react por defecto; next/hybrid son explícitos)

### Cómo trabajar

1. Inspecciona primero el estado real del repositorio y lee `AGENTS.md`, `CLAUDE.md`, README, contratos y documentación aplicables.
2. Trabaja desde una rama de feature/fix/chore creada desde `dev`; integra mediante pull request hacia `dev`.
3. Mantén `main` como producción. La promoción a producción usa el flujo de release de Factory y no se hace con pushes directos.
4. Preserva compatibilidad, migraciones, autenticación, APIs, módulos core, healthchecks, datos y despliegues existentes.
5. Verifica con los comandos del repositorio y con los flujos reales de CI/DEV. No inventes comportamiento de GitHub, Coolify ni secretos.
6. Completa el goal de punta a punta y reporta archivos, validaciones, riesgos, impacto de configuración y rollback.

### Operación DEV/PROD

- DEV sigue `dev`, usa recursos aislados y auto-deploy de Coolify cuando el contrato lo declara.
- PROD sigue `main`, requiere promoción explícita, validación previa y backup verificado cuando hay base de datos.
- Las aplicaciones se observan por sus healthchecks; una configuración no verificada debe detener la reconciliación.
- PostgreSQL es privado. Las URLs de base de datos, secretos administrados y valores generados se inyectan en runtime; nunca se escriben en este archivo.
- Las bases persistentes conservan backups externos cuando el manifiesto los declara.

### Arquitectura y recursos

#### Aplicaciones

#### Routing frontend

- Perfil `hybrid` · metadata de routing `hybrid` · host `https://dev.mailsender.goodmorning.mx`
- En hybrid, Factory compone el gateway público y mantiene React/Next como upstreams internos; no se crea un subdominio `app`.

- `api` · rol `api` · puerto `8000` · healthcheck `/health` · dominio `https://api.dev.mailsender.goodmorning.mx` · auto-deploy `True`
  - Variables declaradas (sin valores): `DATABASE_URL` [database_url, resource=postgres, driver=psycopg], `APP_ENV` [literal], `MAILSENDER_PROCESS` [literal], `MAILSENDER_OPERATOR_TOKEN` [generated_secret], `MAILSENDER_EVENT_TOKEN` [generated_secret], `MAIL_SENDING_ENABLED` [literal], `MAIL_TRANSPORT` [literal]
- `frontend` · rol `frontend` · puerto `80` · healthcheck `/` · dominio `privado` · auto-deploy `True`
  - Variables declaradas (sin valores): `VITE_API_URL` [literal], `VITE_BASE_PATH` [literal]
- `seo` · rol `frontend` · puerto `3000` · healthcheck `/health` · dominio `privado` · auto-deploy `True`
  - Variables declaradas (sin valores): `NEXT_PUBLIC_API_URL` [literal]
- `frontend-gateway` · rol `gateway` · puerto `80` · healthcheck `/health` · dominio `https://dev.mailsender.goodmorning.mx` · auto-deploy `True`
- `mailpit` · rol `worker` · puerto `8000` · healthcheck `/` · dominio `privado` · auto-deploy `True`
- `worker` · rol `worker` · puerto `8000` · healthcheck `/health` · dominio `privado` · auto-deploy `True`
  - Variables declaradas (sin valores): `DATABASE_URL` [database_url, resource=postgres, driver=psycopg], `APP_ENV` [literal], `MAILSENDER_PROCESS` [literal], `MAIL_SENDING_ENABLED` [literal], `MAIL_TRANSPORT` [literal], `SMTP_PORT` [literal]

#### Bases de datos

- `postgres` · versión `16` · privado `True` · persistencia/backups declarados en el manifiesto

### Validación y Definition of Done

- Ejecutar los checks documentados del producto: typecheck/lint, tests unitarios e integración, build, `docker compose config` o builds de servicios cuando apliquen.
- Todo módulo GoodMorning nuevo o actualizado debe usar un release aprobado y un `source_commit` SHA completo coincidente con el registry de Factory; instala desde la URL Git fijada al SHA, no desde una rama ni un tag mutable.
- Validar healthchecks y smoke checks de DEV después de cambios de despliegue; no afirmar que un entorno está funcionando sin evidencia.
- Confirmar que no se agregaron secretos, tokens, credenciales, UUIDs privados ni identificadores de infraestructura.
- Confirmar que las capacidades existentes y las migraciones siguen siendo compatibles.
- Documentar cualquier check omitido, riesgo restante y procedimiento de rollback.

### Límites importantes

No modifiques contratos de Resources V3, bindings, managed secrets, ownership, healthchecks, auto-deploy, backups o migraciones sin entender su efecto en DEV y PROD. Prefiere cambiar el manifiesto y el reconciliador versionado antes que realizar pasos manuales en Coolify.
<!-- GOODMORNING FACTORY: MANAGED END -->

<!-- GOODMORNING PRODUCT: CUSTOM START -->
DEV mail delivery is enabled only to the private Mailpit service. Production stays disabled until SES identity, DNS, credentials, EventBridge events, and controlled delivery have passed review. Never enable general production delivery from a product credential or manifest change alone.

The public frontend gateway serves the operator page from `services/mailsender/frontend`; it proxies `/api/*` to FastAPI at `services/mailsender/backend`. API and worker use the same backend Dockerfile as separate processes. DEV Mailpit and PostgreSQL remain private. Use `services/mailsender/compose.yaml` for local validation. Coolify deployment is reconciled by Factory as independent applications; do not deploy the local Compose stack directly.
<!-- GOODMORNING PRODUCT: CUSTOM END -->
