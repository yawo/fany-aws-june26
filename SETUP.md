# Fany — Developer Setup

> Full, step-by-step setup for a developer to run Fany locally: prerequisites,
> environment, infra, every service, portal, LLM provider, Presidio,
> embeddings, Stripe/Google/SSO, tests, and the M9 E2E gate. If something
> below disagrees with the repo, the repo is right — file an issue. For the
> project overview and feature list, see `README.md`.

---

## 1. Prerequisites

| Tool | Minimum version | Why |
| :-- | :-- | :-- |
| **Python** | 3.12 (3.13 also works) | `pyproject.toml` pins `requires-python = ">=3.12"`; `target-version = "py312"` |
| **uv** | 0.5.11+ (0.10.x used in CI) | workspace + dependency management; the `uv` binary is also baked into the service Docker images |
| **Node.js** | 20 LTS (24 tested) | the React 19 + Vite 6 portal |
| **npm** | 10+ | comes with Node |
| **Docker Engine** | 24+ (28.x tested) | the compose stack (postgres+pgvectorscale, FalkorDB, MinIO, Redis, arq) |
| **Docker Compose** | v2 (2.37.x tested) | `docker compose` (not the legacy `docker-compose`) |
| **make** | any | all developer flows go through the `Makefile` |
| **git** | any | cloning + the post-MVP Damodaran fetcher (if used) |

On Linux you may also need `build-essential` / `curl` / `ca-certificates` (the
service `Dockerfile`s install them; your host needs them only if you run
services natively outside Docker).

### 1.1 Install uv

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
# or, with Homebrew
brew install uv

# verify
uv --version    # uv 0.10.x
```

### 1.2 Install Node

```bash
# via nvm (recommended)
nvm install --lts
nvm use --lts
node --version  # v20+ (v24 tested)
npm --version   # 10+
```

### 1.3 Verify Docker

```bash
docker --version                 # Docker version 24+
docker compose version           # Docker Compose version v2+
docker run --rm hello-world      # smoke test the daemon
```

If `docker compose` is missing, install the Docker Compose plugin (v2) — the
repo uses the `docker compose` subcommand, not the legacy `docker-compose`
script.

---

## 2. Clone & install

```bash
git clone <repo-url> fany
cd fany
```

Fany is a **uv workspace**: the root `pyproject.toml` declares workspace
members under `packages/` and `services/`. Install everything with one command:

```bash
make install      # = uv sync
# equivalently:
uv sync
```

This creates `.venv/` at the repo root with all shared packages + every
service + dev deps (`ruff`, `mypy`, `pytest`, `pytest-asyncio`, `respx`,
`httpx`, `pypdf`, `reportlab`, `openpyxl`, `types-PyYAML`).

### 2.1 Optional: Docling extras

Docling (PDF/OCR extraction) is an **optional** dependency of the ingestion
service (`[project.optional-dependencies] ingestion` in `pyproject.toml`).
The service imports it lazily and degrades gracefully without it, so the
hermetic test path does not require it. Install it only if you will run
real-document ingestion locally:

```bash
uv sync --extra ingestion          # install Docling into the workspace venv
```

> Note: the Docker image for `ingestion` installs Docling via
> `uv sync --all-extras --all-packages` (see `infra/Dockerfile.ingestion`).

### 2.2 Verify the install

```bash
uv run python -c "import fany_config, fany_llm, fany_obs; print('shared packages ok')"
uv run ruff --version
uv run mypy --version
uv run pytest --version
```

---

## 3. Environment configuration

Fany reads **all** configuration from environment variables (no secrets in the
repo). The canonical template is `infra/.env.example`.

```bash
cp infra/.env.example .env
```

Then edit `.env`. The defaults are safe for local dev (mock LLM endpoints, dev
DB passwords, Presidio disabled, Stripe mock, in-memory platform stores). You
only **must** change values to point at a real LLM provider (§5), Presidio
(§6), Stripe (§9), Google OAuth (§10), or SSO (§11).

### 3.1 What lives in `.env`

`.env.example` is the canonical template for the variables consumed by the
shared packages and services (≈120 keys). A handful of service-specific keys
(`TEAMS_PORT`, `BRANDING_*`, `PORTAL_BASE_URL`, `FANY_DATAROOM_LIVE`) are
declared as inline defaults in `infra/docker-compose.yml` rather than in
`.env.example`; override them in `.env` when needed. Sections:

| Section | Key vars | Notes |
| :-- | :-- | :-- |
| LLM router | `LLM_FAST_EXTRACT_OPENAI_*`, `LLM_JUDGMENT_OPENAI_*`, `LLM_CRITICAL_FLAG_OPENAI_*`, `LLM_EMBEDDINGS_OPENAI_*`, `LLM_RATE_CARD_*`, `LLM_COST_TRACKING_ENABLED` | one OpenAI-compatible endpoint per category |
| Postgres | `POSTGRES_DSN`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT` | timescale + pgvector + pgvectorscale |
| FalkorDB | `FALKORDB_URL`, `FALKORDB_PORT` | graph store, redis-protocol |
| MinIO | `MINIO_ENDPOINT`, `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `MINIO_PORT`, `MINIO_CONSOLE_PORT` | S3-compatible object storage (also used for branding assets) |
| Redis | `REDIS_URL`, `REDIS_PORT`, `FANY_REDIS_URL` | deer-flow state + arq job queue + checkpointer |
| arq | `ARQ_SCHEDULER_ENABLED` | cron scheduler |
| Encryption / anonymisation | `DOCUMENT_ENCRYPTION_KEY`, `PRESIDIO_ENABLED`, `PRESIDIO_ENDPOINT`, `FANY_AUDIT_EXPORT_KEY` | AES envelope + Presidio toggle + signed audit export |
| Observability | `FANY_LOG_LEVEL`, `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME` | OpenTelemetry; empty = no-op tracer |
| Ingestion | `INGESTION_PORT`, `INGESTION_WORKER_CONCURRENCY`, `FANY_DOCUMENTS_BUCKET`, `INGESTION_BASE_URL` | L1 |
| Graph + linker | `GRAPH_PORT`, `FANY_IFRS_DATA_ROOT`, `FANY_CHECKPOINT_DIR`, `USE_COHERE_EMBED`, `COHERE_*`, `FANY_EMBED_DIM` | L2 |
| Agents | `AGENTS_PORT`, `FANY_AGENTS_CHECKPOINT_DIR` | L3 |
| Models | `MODELS_PORT`, `AGENTS_BASE_URL`, `FANY_DAMODARAN_DATA_ROOT`, `DAMODARAN_REFRESH_CRON`, `DAMODARAN_URL`, `DAMODARAN_TIMEOUT` | L5 |
| Audit | `AUDIT_PORT`, `AUDIT_BASE_URL`, `FANY_AUDIT_EXPORT_KEY` | AGENTS_08 |
| Output | `OUTPUT_PORT`, `MODELS_BASE_URL`, `FANY_MATERIALITY_THRESHOLD` | AGENTS_09 |
| Rules | `RULES_PORT`, `TRAINING_EXPORT_ENABLED`, `FANY_RULES_DATA_ROOT` | AGENTS_04 |
| Portal BFF | `PORTAL_PORT`, `FANY_PORTAL_AUTH_KEY`, `FANY_PORTAL_DIST`, all `*_BASE_URL` upstreams | AGENTS_10 |
| Dashboard | `DASHBOARD_PORT`, `DASHBOARD_BASE_URL`, `FANY_LICENSE_TIER`, `FANY_LICENSE_DEALS_INCLUDED` | AGENTS_12 (pure aggregator; no DB) |
| Settings | `SETTINGS_PORT`, `SETTINGS_BASE_URL`, `SETTINGS_DATABASE_URL` | AGENTS_13 |
| Admin | `ADMIN_PORT`, `ADMIN_BASE_URL`, `ADMIN_DATABASE_URL` | AGENTS_14 |
| Auth & RBAC | `AUTH_PORT`, `AUTH_BASE_URL`, `AUTH_DATABASE_URL`, `AUTH_JWT_SECRET`, `AUTH_JWT_ALGORITHM`, `AUTH_ACCESS_TOKEN_EXPIRE_MINUTES`, `AUTH_REFRESH_TOKEN_EXPIRE_DAYS`, `GOOGLE_CLIENT_ID/SECRET/REDIRECT_URI`, `AUTH_ALLOW_SELF_REGISTER` | AGENTS_15 |
| Billing & MFA | `BILLING_PORT`, `BILLING_BASE_URL`, `BILLING_DATABASE_URL`, `STRIPE_SECRET_KEY/PUBLISHABLE_KEY/WEBHOOK_SECRET`, `BILLING_ENCRYPTION_KEY`, `MFA_ENCRYPTION_KEY`, `SSO_ENCRYPTION_KEY`, `SAML_SP_ENTITY_ID`, `OIDC_REDIRECT_URI`, `PORTAL_BASE_URL`, `NOTIFICATIONS_BASE_URL` | AGENTS_16 |
| Teams | `TEAMS_PORT`, `TEAMS_BASE_URL`, `TEAMS_DATABASE_URL` | AGENTS_17 (in-memory when DB unset) |
| Integrations | `INTEGRATIONS_PORT`, `INTEGRATIONS_BASE_URL`, `INTEGRATIONS_DATABASE_URL`, `WEBHOOK_MAX_RETRIES`, `WEBHOOK_RETRY_DELAYS`, `WEBHOOK_FAILURE_THRESHOLD`, `DATAROOM_SYNC_CONCURRENCY`, `DATAROOM_DOWNLOAD_CHUNK_SIZE`, `API_KEY_SALT`, `FANY_DATAROOM_LIVE` | AGENTS_18 |
| Branding | `BRANDING_PORT`, `BRANDING_BASE_URL`, `BRANDING_DATABASE_URL`, `BRANDING_ASSETS_STORAGE`, `BRANDING_MAX_LOGO_SIZE_MB`, `BRANDING_ALLOWED_LOGO_TYPES`, `CUSTOM_DOMAIN_BASE`, `ACME_DIRECTORY`, `ACME_ACCOUNT_KEY_PATH`, `EMAIL_DEFAULT_FROM` | AGENTS_19 |
| Notifications | `NOTIFICATIONS_PORT`, `NOTIFICATIONS_BASE_URL`, `NOTIFICATIONS_DATABASE_URL` | §15 |
| Feature flags | `TRAINING_EXPORT_ENABLED`, `FANY_MATERIALITY_THRESHOLD`, `FANY_RULES_DATA_ROOT`, `FANY_IFRS_DATA_ROOT`, `FANY_DAMODARAN_DATA_ROOT`, `FANY_PORTAL_DIST`, `FANY_PORTAL_AUTH_KEY` | runtime behaviour |
| Integration-test gates | `REQUIRES_INFRA`, `REQUIRES_LOAD_TEST`, `REQUIRES_AGENTS_08`, `REQUIRES_CHAOS` | `=1` to enable |

`.env` is gitignored (`/.env` and `/infra/.env`). **Never commit it.**

### 3.2 Validate settings at boot

`packages/fany-config` uses Pydantic settings with `env_file=".env"` and fails
fast on missing required vars. A quick sanity check:

```bash
uv run python -c "from fany_config import get_settings; s = get_settings(); print('postgres:', s.postgres_dsn[:40] + '...')"
```

> Tests inject a complete dummy env via `tests/conftest.py` (`_dummy_env`), so
> unit tests run without a `.env`. The `.env` matters when you run services or
> infra-gated tests.
>
> The platform services (`auth`, `billing`, `teams`, `integrations`,
> `branding`, `notifications`, `settings`, `admin`) deliberately do **not**
> import `fany_config.Settings` (which requires DB/MinIO creds they do not
> own). Each ships its own env-driven `Settings` class that reads only the
> keys it needs, so each service stays focused on its domain and boots
> hermetically when its `*_DATABASE_URL` is unset.

---

## 4. Start the infrastructure

### 4.1 Base infra (containers)

```bash
make up           # = docker compose -f infra/docker-compose.yml up -d
```

This starts: `postgres` (timescale + pgvector + pgvectorscale), `falkordb`,
`minio`, `redis`, `arq-scheduler`, `smoke`, and the `deer-flow` placeholder.

Verify everything came up healthy:

```bash
make ps                                   # container status
docker compose -f infra/docker-compose.yml ps --format json | jq -r '.[].Service + ": " + .State'
make smoke                                # GET /healthz + /readyz on :8080
```

The Postgres init scripts in `infra/init/` run on first boot and create every
service's schema: `00-extensions.sql` (vector + vectorscale + pg_trgm),
`audit_schema.sql`, `rules_schema.sql`, `settings_schema.sql`,
`admin_schema.sql`, `auth_schema.sql`, `billing_schema.sql`,
`teams_schema.sql`, `integrations_schema.sql`, `branding_schema.sql`,
`notifications_schema.sql`, and `falkor_schema.cypher` — mounted via
`./init:/docker-entrypoint-initdb.d:ro`.

### 4.2 Dev overrides (hot-reload)

For day-to-day development with hot-reload on the python services:

```bash
make up-dev       # = docker compose -f ... -f docker-compose.dev.yml up -d
```

`docker-compose.dev.yml` mounts `packages/` + each `services/*` source tree
read-only and runs uvicorn with `--reload` (currently wired for `smoke`,
`ingestion`, `rules`, `graph`, `teams`, `integrations`), plus exposes
postgres/falkordb/minio ports to the host and sets `FANY_LOG_LEVEL: DEBUG`.

### 4.3 Build / rebuild service images

```bash
make build       # build all service images (Dockerfile.* per service, 20 images)
```

Rebuild after changing a `Dockerfile`, `pyproject.toml`, or `uv.lock`:

```bash
docker compose -f infra/docker-compose.yml build
```

### 4.4 Stop / logs

```bash
make down         # stop containers
make logs         # tail -f --tail=100 across all services
```

### 4.5 Validate the compose file

```bash
docker compose -f infra/docker-compose.yml config --quiet && echo "compose ok"
```

---

## 5. Configure the LLM provider

Every LLM call goes through `packages/fany-llm` (`get_client(category)` /
`chat_complete(...)`). There are three chat categories, each independently
configurable to any **OpenAI-compatible** endpoint, plus an optional
embeddings category:

| Category | Use | Env vars |
| :-- | :-- | :-- |
| `fast_extract` | cheap, fast extraction (Docling-assist, simple fields) | `LLM_FAST_EXTRACT_OPENAI_BASE_URL` / `_MODEL` / `_API_KEY` |
| `judgment` | reasoning / analysis (specialist agents, router decisions) | `LLM_JUDGMENT_OPENAI_*` |
| `critical_flag` | high-stakes red-flag detection (highest quality model) | `LLM_CRITICAL_FLAG_OPENAI_*` |
| `embeddings` | Cohere embed-v3 via OpenAI-compatible API (only when `USE_COHERE_EMBED=1`) | `LLM_EMBEDDINGS_OPENAI_*` |

### 5.1 Default (mock — no real LLM)

The `.env.example` defaults point at `http://deer-flow:8000/v1` with dummy keys.
This is intentional: the **hermetic test path** uses a deterministic
`judgment_fn` stand-in (`tests/e2e/conftest.py::judgment_fn`) and never calls a
real model. You can develop and run the M9 gate without any LLM credentials.

### 5.2 Real OpenAI

```bash
# .env
LLM_FAST_EXTRACT_OPENAI_BASE_URL=https://api.openai.com/v1
LLM_FAST_EXTRACT_OPENAI_MODEL=gpt-4o-mini
LLM_FAST_EXTRACT_OPENAI_API_KEY=sk-...

LLM_JUDGMENT_OPENAI_BASE_URL=https://api.openai.com/v1
LLM_JUDGMENT_OPENAI_MODEL=gpt-4o
LLM_JUDGMENT_OPENAI_API_KEY=sk-...

LLM_CRITICAL_FLAG_OPENAI_BASE_URL=https://api.openai.com/v1
LLM_CRITICAL_FLAG_OPENAI_MODEL=gpt-4o
LLM_CRITICAL_FLAG_OPENAI_API_KEY=sk-...
```

### 5.3 Any OpenAI-compatible provider

Point the `*_BASE_URL` at your provider (vLLM, Ollama, Together, Mistral,
Azure OpenAI with the `/v1` suffix, a local `deer-flow`-style shim, etc.). The
router uses the `openai` python client, so anything speaking the OpenAI chat
completions API works.

### 5.4 Optional cost tracking

```bash
LLM_COST_TRACKING_ENABLED=true           # default
# optional per-category rate cards (USD per 1k tokens); built-in defaults if unset
LLM_RATE_CARD_FAST_EXTRACT_INPUT=0.00015
LLM_RATE_CARD_FAST_EXTRACT_OUTPUT=0.0006
# ... etc
```

### 5.5 Verify the router

```bash
uv run python - <<'PY'
from fany_llm import get_client
c = get_client("fast_extract")
print("client base_url:", c.base_url)
PY
```

---

## 6. Configure Presidio (anonymisation)

Presidio anonymisation is **off by default** (`PRESIDIO_ENABLED=false`); a
mock redactor (`packages/fany-config/presidio_fixture.py`) redacts known PII
patterns (emails, IBANs) so the contract surface is testable without the real
service.

### 6.1 Default (mock)

```bash
# .env
PRESIDIO_ENABLED=false
PRESIDIO_ENDPOINT=http://presidio:5000
```

The mock is GDPR-strict by default and returns a re-identification mapping.
The hermetic E2E run uses the mock.

### 6.2 Real Presidio

Stand up a Presidio analyzer + anonymizer (the official docker images or a
self-hosted service), then:

```bash
PRESIDIO_ENABLED=true
PRESIDIO_ENDPOINT=http://presidio:5000   # or wherever it lives
```

The audit service (`services/audit/src/fany_audit/anonymise/service.py`) calls
the HTTP backend when enabled; otherwise the in-process mock is used. PII
patterns are configurable; the default roster is EU/GDPR-focused. See
`docs/audit/presidio_config.md`.

---

## 7. Configure embeddings (optional)

The cross-document linker (`services/graph/src/fany_graph/linker/embeddings.py`)
uses **BGE3 local** by default. When the `sentence-transformers` BGE3 model is
installed it is used; otherwise it degrades to a deterministic feature-hashing
embedder (`LocalHashEmbedder`, name `bge3-local`) so the hermetic test path
needs no model download.

| Env | Default | Notes |
| :-- | :-- | :-- |
| `USE_COHERE_EMBED` | `0` | set `1` to route cross-lingual embedding through Cohere |
| `COHERE_BASE_URL` | `https://api.cohere.ai/v1` | |
| `COHERE_API_KEY` | (empty) | required if `USE_COHERE_EMBED=1` |
| `COHERE_MODEL` | `embed-v3` | |
| `LLM_EMBEDDINGS_OPENAI_*` | (empty) | Cohere embed-v3 via OpenAI-compatible API; only required when `USE_COHERE_EMBED=1` |
| `FANY_EMBED_DIM` | `384` | matches BGE3 small |

For the default hermetic run, leave these untouched.

---

## 8. Run the services

After `make up` (or `make up-dev`), the services are reachable on their host
ports (see README "Services & ports"). Health-check each one:

```bash
make smoke           # smoke service :8080
make graph-smoke     # graph :8082 — /healthz, /schema, POST /ifrs/normalise
make agents-smoke    # agents :8085 — /healthz, /readyz
make models-smoke    # models :8086 — /healthz, /readyz
make output-smoke    # output :8088 — /healthz, /readyz, POST /output/pack
make dashboard-smoke # dashboard :8090 — /healthz, /readyz, GET /dashboard/summary
make settings-smoke  # settings :8091 — /healthz, /readyz, GET /settings
make admin-smoke     # admin :8092 — /healthz, /readyz, GET /admin/users
make auth-smoke      # auth :8093 — /healthz, /readyz, POST /auth/login
make billing-smoke   # billing :8094 — /healthz, /readyz, GET /billing/subscription
make teams-smoke     # teams :8095 — /healthz, /readyz, GET /teams
make integrations-smoke # integrations :8096 — /healthz, /readyz, GET /settings/webhooks
make branding-smoke  # branding :8097 — /healthz, /readyz, GET /settings/branding
make notifications-smoke # notifications :8098 — /healthz, /readyz, GET /notifications/unread-count
make portal-smoke    # portal BFF :8089 — /healthz, /readyz, /bff/health, POST /bff/auth/token
```

You can also hit the audit events endpoint directly:

```bash
curl -fsS "http://localhost:8087/audit/events?limit=1"
```

### 8.1 Running a service natively (no Docker)

For iterative python development you may prefer to run a service in the
workspace venv against the dockerised infra:

```bash
make up                                              # start only the infra containers
uv run uvicorn fany_graph.api.app:app --reload --port 8082
```

Point the service at the host-exposed infra via `.env`
(`POSTGRES_DSN=postgresql://fany:fany_dev_password@localhost:5432/fany`,
`FALKORDB_URL=redis://localhost:7379/0`, etc.). The dev compose file already
publishes these ports.

The platform services follow the same pattern. Each reads its own
`*_DATABASE_URL` (hermetic in-memory store when unset) + `*_PORT`:

```bash
uv run uvicorn fany_auth.api.app:app        --reload --port 8093
uv run uvicorn fany_billing.api.app:app      --reload --port 8094
uv run uvicorn fany_teams.api.app:app        --reload --port 8095
uv run uvicorn fany_integrations.api.app:app --reload --port 8096
uv run uvicorn fany_branding.api.app:app     --reload --port 8097
uv run uvicorn fany_notifications.api.app:app --reload --port 8098
uv run uvicorn fany_dashboard.api.app:app    --reload --port 8090
uv run uvicorn fany_settings.api.app:app     --reload --port 8091
uv run uvicorn fany_admin.api.app:app        --reload --port 8092
```

The dev compose file publishes `postgres:5432`, `falkordb:7379`,
`minio:9000/9001`, and `redis:6379` to the host so a natively-run service can
reach them.

---

## 9. Configure billing (Stripe)

Stripe billing is **hermetic by default**: when `STRIPE_SECRET_KEY` is unset
(or set to the dev sentinel `sk_test_fany_dev_sentinel`) the billing service
uses an in-process `MockStripeClient` so the full webhook/checkout contract is
exercisable without a live Stripe account.

### 9.1 Default (mock — no Stripe account)

```bash
# .env
STRIPE_SECRET_KEY=                       # or sk_test_fany_dev_sentinel
STRIPE_PUBLISHABLE_KEY=
STRIPE_WEBHOOK_SECRET=whsec_fany_dev
BILLING_DATABASE_URL=                    # in-memory store
```

### 9.2 Real Stripe (test mode)

```bash
STRIPE_SECRET_KEY=sk_test_...
STRIPE_PUBLISHABLE_KEY=pk_test_...
STRIPE_WEBHOOK_SECRET=whsec_...          # from the Stripe dashboard webhook
BILLING_DATABASE_URL=postgresql://fany:fany_dev_password@localhost:5432/fany
PORTAL_BASE_URL=http://localhost:8089    # for checkout success/cancel URLs
```

To forward local Stripe webhook events during development:

```bash
stripe listen --forward-to localhost:8094/billing/stripe
```

The webhook handler (`services/billing/src/fany_billing/routes/webhooks.py`)
verifies the signature against `STRIPE_WEBHOOK_SECRET`. When
`NOTIFICATIONS_BASE_URL` is set, the billing `NotificationSink` fans
`billing.payment_failed` + `credit.low` events into
`POST /notifications/emit`; unset → the Null sink logs + drops (hermetic).

---

## 10. Configure Google OAuth (auth service)

Google OAuth 2.0 is **disabled by default** (empty `GOOGLE_CLIENT_ID`). The
auth service stays fully functional with email/password + JWT sessions.

### 10.1 Create Google OAuth credentials

1. Open the [Google Cloud Console](https://console.cloud.google.com/) → APIs &
   Services → Credentials → Create OAuth client ID (Web application).
2. Add the authorised redirect URI:
   `http://localhost:8089/auth/google/callback` (dev) — matches
   `GOOGLE_REDIRECT_URI` in `.env.example`.
3. Copy the Client ID + Client Secret.

### 10.2 Wire them in

```bash
GOOGLE_CLIENT_ID=<your-client-id>.apps.googleusercontent.com
GOOGLE_CLIENT_SECRET=<your-client-secret>
GOOGLE_REDIRECT_URI=http://localhost:8089/auth/google/callback
```

The Google OAuth flow is implemented in
`services/auth/src/fany_auth/services/google_oauth.py` and exposed via
`GET /auth/google` + `GET /auth/google/callback` (+ `POST /auth/google/mobile`
for mobile flows). When the credentials are blank the routes still register
but return `503 Service Unavailable` so the rest of the auth surface works.

---

## 11. Configure SSO (SAML / OIDC)

SSO is **hermetic by default**: SAML + OIDC configuration is managed through
the admin API (`/auth/sso`) and the SSO encryption key defaults to a dev
passphrase. Enable a real IdP only when you have one.

### 11.1 Required keys

```bash
SAML_SP_ENTITY_ID=https://fany.example/sp
OIDC_REDIRECT_URI=http://localhost:8089/auth/sso/callback
SSO_ENCRYPTION_KEY=<32+-char-passphrase>   # AES-256-GCM envelope for SSO secrets
MFA_ENCRYPTION_KEY=<32+-char-passphrase>   # AES-256-GCM envelope for MFA secrets
```

### 11.2 IdP configuration

- **SAML 2.0** — set `SAML_SP_ENTITY_ID` to your service-provider entity id, then
  POST the IdP metadata to `POST /auth/sso` via the admin API; the auth
  service stores the encrypted configuration
  (`services/auth/src/fany_auth/services/saml_service.py`).
- **OIDC** — set `OIDC_REDIRECT_URI`, register that URI with your OIDC provider,
  and store the client credentials via the admin API; the auth service does
  the code exchange (`services/auth/src/fany_auth/services/oidc_service.py`).

The SSO + MFA encryption keys must be ≥32 chars and **must** be overridden in
any non-dev deployment (the dev defaults are named `*-dev-key-32-bytes-*`).
The crypto envelope (`services/auth/src/fany_auth/services/crypto.py`) derives
a 32-byte AES key from each passphrase via PBKDF2-HMAC-SHA256.

---

## 12. Configure branding / white-label

The branding service is hermetic by default: in-memory branding store,
hermetic logo store, and a hermetic ACME client that short-circuits to an
`active` TLS status without issuing a real certificate.

### 12.1 Default (hermetic)

```bash
BRANDING_DATABASE_URL=                      # in-memory store
BRANDING_ASSETS_STORAGE=s3://fany-brand-assets   # default; logo store falls back to MinIO
ACME_ACCOUNT_KEY_PATH=                     # empty -> hermetic ACME short-circuit
CUSTOM_DOMAIN_BASE=custom.fany.ai
```

### 12.2 Real Let's Encrypt + custom domains

For a real deployment with custom domains:

```bash
BRANDING_DATABASE_URL=postgresql://fany:fany_dev_password@localhost:5432/fany
BRANDING_ASSETS_STORAGE=s3://fany-brand-assets
ACME_DIRECTORY=https://acme-v02.api.letsencrypt.org/directory
ACME_ACCOUNT_KEY_PATH=/path/to/acme-account.key   # set -> real ACME issuance
CUSTOM_DOMAIN_BASE=custom.fany.ai
EMAIL_DEFAULT_FROM=Fany <noreply@fany.ai>
```

The branding service verifies custom domains via DNS (`domain_verifier.py`),
provisions TLS via the Let's Encrypt ACME protocol (`tls_provisioner.py`),
renders email templates with Jinja2 (`template_renderer.py`), and serves
uploaded logos from MinIO/S3. See `docs/custom_domains.md`.

---

## 13. Configure integrations (webhooks, data rooms, API keys)

The integrations service is hermetic by default: in-memory store + mock data
room providers when `FANY_DATAROOM_LIVE != "1"`.

```bash
INTEGRATIONS_DATABASE_URL=postgresql://fany:fany_dev_password@localhost:5432/fany
WEBHOOK_MAX_RETRIES=5
WEBHOOK_RETRY_DELAYS=60,300,900,3600,21600
WEBHOOK_FAILURE_THRESHOLD=10
DATAROOM_SYNC_CONCURRENCY=5
DATAROOM_DOWNLOAD_CHUNK_SIZE=10485760
API_KEY_SALT=fany-api-key-dev-salt
FANY_DATAROOM_LIVE=0      # set to 1 to use real provider connectors (Datasite /
                          # Intralinks / Ansarada / Google Drive / SharePoint)
```

The providers live in
`services/integrations/src/fany_integrations/providers/` and share a common
`base.py` interface; each switches to its mock double when
`FANY_DATAROOM_LIVE != "1"`. OAuth-based providers (Google Drive, SharePoint)
read their OAuth client configuration via `oauth_providers.py`.

---

## 14. Run the portal (React + BFF)

### 14.1 Install portal deps

```bash
cd portal
npm install
cd ..
```

### 14.2 Run the BFF

The BFF is the `portal` service (FastAPI, `services/portal/`). With infra up:

```bash
docker compose -f infra/docker-compose.yml up -d portal
# or natively:
uv run uvicorn fany_portal.api.app:app --reload --port 8089
```

The BFF resolves the authenticated principal and proxies every upstream call
through `/bff/*` routes: documents, graph, agents, models, output, audit,
dashboard, settings, admin, billing, teams, integrations, branding, and
notifications — all carrying server-side scoping headers derived from the
bearer token.

### 14.3 Run the SPA dev server

```bash
cd portal
npm run dev          # Vite dev server (proxies /bff to the BFF)
```

Vite serves the SPA on its default port (5173) and proxies `/bff/*` to the BFF
so the browser and BFF share one origin (cookies/CORS-free).

### 14.4 Build + test the portal

```bash
make portal-build    # = cd portal && npm run build  (tsc -b && vite build)
make portal-test     # = cd portal && npm run test   (Vitest)
```

The BFF serves the built bundle from `FANY_PORTAL_DIST` via `StaticFiles` at
`/`; when unset it returns a JSON "BFF is up" placeholder. The portal shell
(`portal/src/App.tsx`) hosts tabs for dashboard, settings, workspace, checklist,
graph, simulator, red flags, audit, admin, teams, and notifications.

---

## 15. Run the tests

### 15.1 Unit tests (hermetic — no infra needed)

```bash
make test
# = uv run pytest tests -m "not integration and not load"
```

This runs ~700+ tests with in-memory backends + a deterministic `judgment`
stand-in. No Docker, no LLM keys required.

### 15.2 The M9 E2E gate

The single source of truth for "done" (`PLAN.md §7`):

```bash
make e2e
# = REQUIRES_INFRA=1 uv run pytest tests/e2e -v
```

The hermetic variant runs every service in-process with in-memory backends;
the live-container variant (`test_wirecard_pipeline_live_containers`) is
skipped unless `REQUIRES_INFRA=1` and the compose stack is up.

```bash
make up
make e2e
```

### 15.3 Infra-gated integration tests

```bash
make test-integration
# = REQUIRES_INFRA=1 uv run pytest tests -m integration
```

Includes `tests/infra/test_compose_health.py` (container health + port checks)
and `tests/infra/test_arq_scheduler.py` (arq container healthy + cron parses +
queue accepts jobs).

### 15.4 Load tests

```bash
make load-test
# = REQUIRES_LOAD_TEST=1 uv run pytest tests -m load
```

### 15.5 Per-service tests

Every service has a matching `tests/<service>/` suite:

```bash
uv run pytest tests/rules         # rules engine
uv run pytest tests/agents        # specialist agents
uv run pytest tests/audit
uv run pytest tests/graph
uv run pytest tests/ingestion
uv run pytest tests/models
uv run pytest tests/output
uv run pytest tests/portal
uv run pytest tests/extraction
uv run pytest tests/e2e
# platform services:
uv run pytest tests/dashboard tests/settings tests/admin
uv run pytest tests/auth tests/billing
uv run pytest tests/teams tests/integrations tests/branding tests/notifications
```

### 15.6 Golden snapshot

`tests/e2e/golden/` guards the one-page PDF text + adjusted-financials JSON
baseline. If you intentionally change the contract:

```bash
FANY_REGEN_GOLDEN=1 uv run pytest tests/e2e/test_golden_snapshot.py
git add tests/e2e/golden/   # commit the new baseline
```

---

## 16. Lint, format, typecheck

```bash
make lint        # uv run ruff check packages services tests
make format      # ruff format + ruff check --fix
make typecheck   # mypy --strict on packages/ + every service (17 services)
```

`mypy --strict` is enforced across all shared packages and all 17 services:
`ingestion`, `graph`, `rules`, `agents`, `models`, `audit`, `output`, `portal`,
`dashboard`, `settings`, `admin`, `auth`, `billing`, `teams`, `integrations`,
`branding`, `notifications`. Optional runtime deps with no type stubs (Docling,
FalkorDB client, `psycopg2`) are declared `ignore_missing_imports = true` in
`pyproject.toml`. `types-PyYAML` is a dev dependency so the rules pack loader
is fully typed.

---

## 17. Working with the rules engine

- **CFI base pack**: `data/rules/cfi/*.yml` (18 rules). Loaded by
  `fany_rules.pack.load_pack`; validated against the `Rule` schema + the frozen
  operator vocabulary at load time.
- **DSL**: Python DSL with declarative YAML manifests. Operator vocabulary in
  `services/rules/src/fany_rules/operators.py`. Decision documented in
  `docs/rules_dsl_decision.md` (the M4 gate).
- **Versioning**: `(rule_id, rule_version)` is the append-only primary key;
  releases are append-only; rollback always available. See
  `docs/rules_engine_versioning.md`.
- **Store backends**: `InMemoryRuleStore` (tests/dev) and `PostgresRuleStore`
  (production; schema in `infra/init/rules_schema.sql`).
- **Feedback**: `POST /rules/feedback` stages a new pending rule version without
  altering the active release.

Seed the store:

```bash
uv run python - <<'PY'
from fany_rules.pack import default_data_root, load_pack
from fany_rules.store import InMemoryRuleStore
store = InMemoryRuleStore()
for r in load_pack(default_data_root() / "cfi"):
    store.upsert_rule(r)
print("seeded", len(store.list_rules()), "rules")
PY
```

---

## 18. Running the Wirecard demo end-to-end

The reference case is Wirecard AG 2016–2018 (`data/datasets/wirecard/`). The
demo surfaces the four PRD red flags:

1. Related-party transaction anomalies in merchant acquiring.
2. Revenue recognition inconsistencies (reported growth vs cash flow).
3. Third-party acquirer balance-sheet exposure under-disclosed.
4. Auditor footnote language deviating from standard confirmatory phrasing.

```bash
# Hermetic (CI-friendly, in-process, no LLM):
uv run pytest tests/e2e -v

# Live containers:
make up
make e2e

# Walk through the output:
#   tests/e2e/golden/one_page.txt          — normalised one-page PDF text
#   tests/e2e/golden/adjusted_financials.json — normalised AdjustedFinancials
```

The demo script for a PE MD is `docs/demo/wirecard_demo.md` (60-second
one-page + drill-down). The compliance evidence pack is
`docs/compliance/eu_ai_act.md`.

---

## 19. Common workflows

### 19.1 "I just want to run the whole thing"

```bash
cp infra/.env.example .env
make install
make up
make lint && make typecheck && make test
make e2e
```

### 19.2 "I'm iterating on one python service"

```bash
make up                                            # infra only
uv run uvicorn fany_rules.api.app:app --reload --port 8084
# in another shell:
uv run pytest tests/rules -f
```

### 19.3 "I'm iterating on the portal"

```bash
make up                          # or at least: docker compose up -d portal
cd portal && npm run dev         # Vite dev server, proxies /bff to :8089
# in another shell:
cd portal && npm run test -- --watch
```

### 19.4 "I added a new env var"

1. Add it to `infra/.env.example` under the owning section (with a default +
   comment). PLAN §6: "`.env.example` documents every var the agent adds."
2. If it's a required setting, add it to the owning settings class (either
   `packages/fany-config` `Settings` or the service-local `*Settings`).
3. If it's consumed by a compose service, add it to `infra/docker-compose.yml`.
4. Add it to `tests/conftest.py::_DUMMY_ENV` if tests must set it.

### 19.5 "I changed the AdjustedFinancials / one-page contract"

Regenerate the golden snapshot and commit it:

```bash
FANY_REGEN_GOLDEN=1 uv run pytest tests/e2e/test_golden_snapshot.py
git add tests/e2e/golden/
```

---

## 20. Troubleshooting

### `make install` / `uv sync` fails

- Ensure `uv` is on your `PATH` and is 0.5.11+ (`uv --version`).
- Delete `.venv/` and re-run `uv sync` (a stale venv after a `pyproject.toml`
  or `uv.lock` change is the usual cause).
- If a workspace member fails to resolve, run `uv sync --all-packages` to make
  sure every member is materialised.

### `docker compose up` exits non-zero

- Check the daemon: `docker run --rm hello-world`.
- Ensure you're using `docker compose` (v2 plugin), not `docker-compose`.
- Port conflict? The defaults are 5432/6379/7379/9000/9001/8080–8098. Override
  via `.env` (`POSTGRES_PORT`, etc.).
- Postgres init failing? The init scripts are idempotent (`CREATE ... IF NOT
  EXISTS`), but a stale volume can confuse pgvector. Reset:
  `docker compose -f infra/docker-compose.yml down -v` then `make up`.

### `make typecheck` fails

- `mypy --strict` is enforced everywhere; all 17 services are wired into
  `make typecheck`. Isolate a failing service:
  `uv run mypy --strict --config-file=pyproject.toml services/<name>/src/fany_<name>`.
- Missing stubs? `types-PyYAML` is already a dev dep. For other optional
  runtime deps, the `pyproject.toml` `[[tool.mypy.overrides]]` block declares
  `ignore_missing_imports = true` (Docling, FalkorDB client, psycopg2).

### Tests fail with `ModuleNotFoundError: fany_config.ids` (or similar)

- You're running outside the `uv` venv. Prefix commands with `uv run`, or
  `source .venv/bin/activate`.
- If a test imports from `tests.*`, run from the repo root (pytest rootdir).

### `REQUIRES_INFRA=1` tests are skipped

- That's expected unless you set `REQUIRES_INFRA=1` **and** the compose stack
  is up. The hermetic variants run without it.

### Presidio / PII redaction does nothing

- `PRESIDIO_ENABLED=false` → the mock redactor is used (intentional for dev).
- Set `PRESIDIO_ENABLED=true` + `PRESIDIO_ENDPOINT` to use the real service.

### LLM calls 401 / connection refused

- The `.env.example` defaults point at `http://deer-flow:8000/v1` with dummy
  keys — that host only resolves inside the docker network. For real calls,
  point `LLM_*_OPENAI_BASE_URL` at a real provider (§5).
- The hermetic test path never calls a real model (deterministic `judgment_fn`).

### Stripe checkout / webhooks do nothing

- `STRIPE_SECRET_KEY` is unset → the `MockStripeClient` is used (intentional
  for dev). Set real test-mode keys + `STRIPE_WEBHOOK_SECRET` (§9) and forward
  events with `stripe listen --forward-to localhost:8094/billing/stripe`.
- Billing → notifications fan-out only fires when `NOTIFICATIONS_BASE_URL` is
  set; otherwise the Null sink logs + drops.

### Google OAuth returns 503

- `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` are blank (§10). Set them and
  ensure the redirect URI matches `GOOGLE_REDIRECT_URI`.

### SSO / SAML / OIDC not configured

- The SSO configuration is managed via the admin API (`POST /auth/sso`) and
  stored encrypted under `SSO_ENCRYPTION_KEY` (§11). Override the dev
  `SAML_SP_ENTITY_ID` + `OIDC_REDIRECT_URI` for any non-dev deployment.

### Custom domain TLS stays "pending"

- `ACME_ACCOUNT_KEY_PATH` is empty → the hermetic ACME client short-circuits to
  `active` without issuing a real certificate (§12). Set a real account key
  path to issue Let's Encrypt certificates.

### Golden snapshot test fails

- If the change is intentional: `FANY_REGEN_GOLDEN=1 uv run pytest
  tests/e2e/test_golden_snapshot.py`, then commit
  `tests/e2e/golden/`.
- If unintentional: you drifted the contract — find the cause before
  regenerating.

### Portal: `npm run dev` can't reach the BFF

- Ensure the BFF is running (`make portal-smoke` should return 200).
- The Vite dev proxy targets the BFF; check `portal/vite.config.ts` if you
  changed the BFF port.

---

## 21. Where to look next

| You want to… | Open |
| :-- | :-- |
| Understand the product thesis | `PRD.md` |
| See the build plan + milestones | `PLAN.md` |
| See the platform-services extension | `PLAN_ADDITION_1.md` |
| See the execution waves | `EXEC.md` |
| Read a single work package | `AGENTS_00.md` … `AGENTS_19.md` |
| Understand the architecture + per-agent slices | `docs/architecture.md` |
| Understand the deer-flow deviation | `docs/adr/0001-deer-flow-in-process-shim.md` |
| See the EU AI Act obligation → artifact map | `docs/compliance/eu_ai_act.md` |
| Read about secrets + rotation | `docs/security.md` |
| Read about portal auth + the OIDC upgrade | `docs/portal_auth.md` |
| Read about billing + MFA + SSO wiring | `docs/billing_mfa.md` |
| Read about custom domains + ACME TLS | `docs/custom_domains.md` |
| Run the Wirecard demo walkthrough | `docs/demo/wirecard_demo.md` |
| Understand the rules DSL + versioning | `docs/rules_dsl_decision.md`, `docs/rules_engine_versioning.md` |
| Understand the audit trail schema | `docs/audit/audit_trail_schema.md` |
| Understand Presidio config | `docs/audit/presidio_config.md` |
| Understand the output stack choice | `docs/output_stack.md` |
| Understand the confidence model | `docs/confidence_model.md` |
| Read the training-data export gate | `docs/training_data_export.md` |
| See the API specs | `docs/api/*.yaml` |

---

## 22. Quick reference

```bash
# install
make install

# env
cp infra/.env.example .env

# infra
make up            # docker compose up -d
make up-dev        # hot-reload overrides
make down
make ps
make logs
make build

# quality
make lint
make format
make typecheck

# tests
make test                        # hermetic unit
make test-integration            # REQUIRES_INFRA=1
make load-test                   # REQUIRES_LOAD_TEST=1
make e2e                         # M9 gate (REQUIRES_INFRA=1 for live variant)
uv run pytest tests/e2e          # hermetic e2e (no infra)
FANY_REGEN_GOLDEN=1 uv run pytest tests/e2e/test_golden_snapshot.py

# portal
cd portal && npm install
cd portal && npm run dev
make portal-build
make portal-test

# smoke endpoints
make smoke
make graph-smoke
make agents-smoke
make models-smoke
make output-smoke
make dashboard-smoke
make settings-smoke
make admin-smoke
make auth-smoke
make billing-smoke
make teams-smoke
make integrations-smoke
make branding-smoke
make notifications-smoke
make portal-smoke

# compose config validation
docker compose -f infra/docker-compose.yml config --quiet
```

---

If a step here is wrong or stale, the repo is authoritative. Prefer the
`Makefile`, `pyproject.toml`, `infra/docker-compose.yml`,
`infra/docker-compose.dev.yml`, and `infra/.env.example` as the source of
truth, and update this file to match.
