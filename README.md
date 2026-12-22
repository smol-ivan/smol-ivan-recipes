# smol-ivan-recipes

A personal recipe book that I actually use, with AI-assisted recipe ingestion (text copied from
social media or screenshots) and meal-prep support.

It is also a portfolio project: the focus is on architecture, AWS infrastructure and engineering
practices.

> **Status:** early stage. The API (FastAPI + Postgres) has the data model, computed nutrition,
> CRUD endpoints and AI ingestion. The Astro frontend is a static site built from the API's
> published recipes, plus admin pages to create and edit them behind a Cognito sign-in. It
> deploys to AWS with Terraform (see [Deployment](#deployment) and [Roadmap](#roadmap)).

## Ecosystem

Each piece lives in its own repository:

- **smol-ivan-recipes** (this repo): recipes, ingredients and meal prep. Exposes an API.
- **uBite** (separate repo, later): calorie tracker that consumes recipes through the API.
- **Personal agent** (later): connects to both apps' APIs over MCP.

## Target architecture (AWS)

```
            ┌──────────────┐
Browser ───▶│  CloudFront  │──▶ S3 (static Astro site)
            └──────┬───────┘
                   │ /api
                   ▼
            API Gateway ─▶ Lambda (FastAPI) ─▶ Serverless Postgres (Aurora or Neon)
                                 │
                                 ├─▶ Bedrock (Claude): recipe ingestion
                                 └─▶ S3 (uploaded screenshots)
Auth: Cognito (single editor; published recipes are public, drafts and writes need sign-in)
Observability: CloudWatch logs + alarms. Costs: AWS Budgets with alerts.
```

Key decisions:

- **Monorepo:** `apps/web` (Astro) and `services/api` (FastAPI) are deployed separately.
- **Postgres is the source of truth.** Other apps (such as uBite) go through the API, never
  straight to the database.
- **Ingredients are entities:** `Ingredient` (nutrients per 100 g) and `RecipeIngredient`
  (canonical `quantity_g` plus a display unit), with a table for unit and density conversions.
- **Recipe nutrition is computed** from ingredients (USDA FoodData Central and Open Food Facts),
  not entered by hand.
- **AI ingestion never saves on its own:** it produces a draft that I review before saving.
- **Serverless and cheap:** the API runs on Lambda (FastAPI + Mangum) and the database scales to
  zero or uses a free tier.
- **Infrastructure as code:** everything is in Terraform. CI/CD runs on GitHub Actions with OIDC,
  so no long-lived keys are stored.
- **Language:** code, API and docs are in English; the UI is in Spanish.

Locally, everything runs with Docker Compose (Postgres + API) next to the Astro dev server.

The full plan, with every decision and its rationale, is in [`docs/PLAN.md`](docs/PLAN.md) (in
Spanish).

## Repository layout

```
apps/
  web/          Astro frontend (Tailwind CSS v4, TypeScript)
services/
  api/          FastAPI service (Python, managed with uv)
docs/           Project plan and status reports
```

## Running locally

Requirements: Docker with Compose, Node.js ≥ 22.12 and pnpm (the version is pinned in
`package.json`), plus Python 3.13 and [uv](https://docs.astral.sh/uv/) to work on the API outside
Docker. If you use Nix, `direnv allow` (or `nix develop`) gives you a shell with all of them
(the Docker CLI only: the Docker daemon must run on the host).

### Everything with Docker Compose

```sh
docker compose up --build
```

This starts:

| Service   | What it does                                                      |
| --------- | ----------------------------------------------------------------- |
| `db`      | Postgres 17 on `localhost:5432`, data kept in the `pgdata` volume |
| `migrate` | Runs `alembic upgrade head` once, then exits                      |
| `api`     | The API on http://localhost:8000, started after migrations pass   |

Check it with `curl localhost:8000/health` (Compose also reports the `api` container as
`healthy`). Load the six sample recipes with:

```sh
docker compose run --rm api python -m app.seed
```

> [!WARNING]
> The seed is for local development and tests only. It overwrites the sample recipes and
> ingredients (including edits made through the API), so it must never run against production.
> It refuses to run, and exits with code 1, when `APP_ENV` is `production`.

`docker compose down` stops the stack; `docker compose down -v` also deletes the database volume.

### Frontend

The public pages are static: Astro fetches the published recipes from the API when it builds. The
dev server reads the list of recipes when it starts, so restart it to see recipes published after
that. Start the API and load the seed first (see above).

```sh
pnpm install
cp apps/web/.env.example apps/web/.env   # API_URL and PUBLIC_API_URL
pnpm dev                                 # Astro dev server on http://localhost:4321
```

`API_URL` (the API for the build) and `PUBLIC_API_URL` (the API as the browser reaches it) are
required; a missing or malformed value stops the build with a clear error. `PUBLIC_API_URL` is an
absolute URL locally and the path `/api` in production, where CloudFront serves the API on the
site's own origin. `PUBLIC_COGNITO_DOMAIN`, `PUBLIC_COGNITO_CLIENT_ID` and
`PUBLIC_COGNITO_ISSUER` turn on the sign-in of the admin pages (see
[Authentication](#authentication)); leave them out locally.

The private tools live under `/admin`, and no public page links to them: the recipe list with
drafts, the editor (`/admin/editar`, or `/admin/editar?slug=...` to edit) and the AI ingestion
(`/admin/ingesta`). They are Preact islands that call the API from the browser, so the API must allow the
dev server's origin in `CORS_ORIGINS` (Docker Compose does). Changes that affect the public pages
stay pending until you press «Publicar cambios» in `/admin` (see
[Publishing changes](#publishing-changes-your-steps-in-order)); locally nothing is deployed. Screenshots for the ingestion are reduced in the browser before the upload
(1568 px on the longest side, JPEG, 3 MB in total), so they fit Lambda's 6 MB request limit.

The TypeScript types for the API (`apps/web/src/types/api.gen.ts`) are generated from its OpenAPI
schema with [openapi-typescript](https://openapi-ts.dev/). Regenerate and commit them whenever the
API changes, with the API running:

```sh
pnpm --filter ./apps/web gen:api-types
```

Other commands, all run from the repository root:

| Command        | What it does                                |
| -------------- | ------------------------------------------- |
| `pnpm lint`    | ESLint and a Prettier format check          |
| `pnpm format`  | Format every file with Prettier             |
| `pnpm check`   | Type-check with `astro check`               |
| `pnpm build`   | Build the static site into `apps/web/dist/` |
| `pnpm preview` | Serve the production build                  |

### Screenshots (Playwright in Docker)

`apps/web/e2e/screenshots.spec.ts` captures every page, and every recipe linked from the home
page, on desktop and mobile. Playwright runs inside the official Docker image, tagged with the
installed `@playwright/test` version, so no browsers are needed on the host (the downloaded ones
do not run on NixOS). It needs Docker on Linux, because the container uses the host network to
reach the site and the API on `localhost`.

```sh
cd apps/web
pnpm screenshots:docker                          # screenshots/latest/{desktop,mobile}/*.png
SCREENSHOTS_LABEL=before pnpm screenshots:docker # screenshots/before/... to compare runs
pnpm screenshots:docker --project desktop        # any other Playwright arguments
pnpm screenshots:docker:ui                       # UI mode on http://127.0.0.1:8080
```

If a server already answers on http://localhost:4321 it is reused: run `pnpm preview` after
`pnpm build` to capture the static build. Otherwise Playwright starts `astro dev` inside the
container. Either way the API must be running. `PLAYWRIGHT_BASE_URL` points it at another URL.
`screenshots/` is not committed. Without Docker, `pnpm screenshots` uses locally installed
browsers.

A Git pre-commit hook ([lefthook](https://github.com/evilmartians/lefthook)) runs Prettier and
ESLint on staged files, and Ruff on staged Python files. `pnpm install` installs it.

## API

`services/api` is a FastAPI service with async SQLAlchemy 2 (asyncpg), Alembic migrations and
settings from environment variables (pydantic-settings). It is designed to run on AWS Lambda
(through the AWS Lambda Web Adapter): the database engine is created in the app lifespan, not at import time,
and the connection pool is small with a configurable connect timeout, so a serverless database
has time to wake up.

| Endpoint                          | Description                                                    |
| --------------------------------- | -------------------------------------------------------------- |
| `GET /health`                     | `200` if the API can reach the database, `503` if not          |
| `GET /recipes`                    | Published recipes; filters `category`, `role`, `tag`, `status` |
| `GET /recipes/{slug}`             | One recipe with its nutrition, total and per serving           |
| `POST /recipes`                   | Create a recipe                                                |
| `PATCH /recipes/{slug}`           | Update a recipe; a list field replaces the whole list          |
| `DELETE /recipes/{slug}`          | Delete a recipe                                                |
| `POST /recipes/nutrition-preview` | Nutrition of unsaved ingredients, for live feedback            |
| `GET /ingredients?q=`             | Search ingredients by name or alias, ignoring case and accents |
| `POST /ingredients`               | Create an ingredient with nutrients per 100 g                  |
| `PATCH /ingredients/{id}`         | Update an ingredient                                           |
| `DELETE /ingredients/{id}`        | Delete an ingredient no recipe uses (`409` lists the recipes)  |
| `POST /ingest`                    | Read a recipe from text or screenshots with AI; saves nothing  |
| `GET /ingest/attempts`            | Log of ingest attempts, newest first (`limit`, `offset`)       |
| `GET /ingest/attempts/{id}`       | One attempt in full, with the model's raw answer               |
| `GET /nutrition-sources/usda/*`   | USDA FoodData Central search and food, through the API's key   |
| `GET /docs`                       | Interactive OpenAPI docs (Swagger UI)                          |

`status` may be repeated to list several at once (`?status=draft&status=published`); without
it, only published recipes are listed. An ingredient line sends `quantity_g`, or
`display_quantity` and `display_unit` for the API to convert to grams with the ingredient's unit
conversions or density; a unit it cannot convert gets a `422` that names the ingredient and the
unit.

`GET /health`, `GET /recipes` and `GET /recipes/{slug}` are public; every other endpoint needs a
Cognito access token (`Authorization: Bearer ...`), and a valid token also shows drafts in the
public reads. Locally authentication is off by default. See [Authentication](#authentication).

Nutrition is never stored: it is computed on each request from the ingredients' nutrients per
100 g and each line's quantity in grams (`app/nutrition.py`, a pure module). Optional ingredients
and discarded ones (strained or thrown away, such as the kombu of a broth or the pasta cooking
water) do not count; both still appear in the recipe. Sample nutrient values come from USDA FoodData Central (SR Legacy) or are marked as
manual estimates; see `app/seed/data.py`.

### Running the API outside Docker

From `services/api`, with Postgres running (`docker compose up -d db`):

```sh
cp .env.example .env               # local settings; never commit .env
uv sync                            # create .venv with all dependencies
uv run alembic upgrade head        # apply migrations
uv run python -m app.seed          # load the sample recipes (idempotent)
uv run uvicorn app.main:app --reload
```

### Configuration

The ingredient form can search nutrients in USDA FoodData Central: put a free key from
https://fdc.nal.usda.gov/api-key-signup in `USDA_API_KEY` (API only; it never reaches the browser).

All settings come from environment variables (a local `.env` file is also read). See
[`services/api/.env.example`](services/api/.env.example) for the full list.

| Variable                                                   | Default       | Description                                                                                         |
| ---------------------------------------------------------- | ------------- | --------------------------------------------------------------------------------------------------- |
| `DATABASE_URL`                                             | required      | Postgres URL; `postgresql://` becomes `+asyncpg`, `sslmode` becomes `ssl`                           |
| `DB_POOL_SIZE`                                             | `2`           | Connections kept in the pool                                                                        |
| `DB_MAX_OVERFLOW`                                          | `3`           | Extra connections allowed above the pool size                                                       |
| `DB_POOL_TIMEOUT`                                          | `30`          | Seconds to wait for a free pooled connection                                                        |
| `DB_CONNECT_TIMEOUT`                                       | `15`          | Seconds to wait for a new connection (serverless cold start)                                        |
| `DB_POOL_RECYCLE`                                          | `300`         | Seconds before a pooled connection is replaced                                                      |
| `DB_USE_NULL_POOL`                                         | `false`       | Open one connection per request instead of pooling                                                  |
| `LOG_LEVEL`                                                | `INFO`        | Python log level                                                                                    |
| `APP_ENV`                                                  | `development` | Deployment environment; `production` makes the seed refuse to run                                   |
| `PUBLISHED_ONLY`                                           | `false`       | Anonymous requests only see published recipes; set on the deployed API                              |
| `AUTH_ENABLED`                                             | `false`       | Require Cognito access tokens; must be `true` with `APP_ENV=production`                             |
| `COGNITO_USER_POOL_ID`, `COGNITO_CLIENT_ID`                | unset         | User pool and web client whose tokens are accepted (with `AUTH_ENABLED`)                            |
| `DATABASE_URL_SSM_PARAMETER`, `USDA_API_KEY_SSM_PARAMETER` | unset         | Name of an SSM parameter to read the secret from at startup (Lambda)                                |
| `CORS_ORIGINS`                                             | empty         | Browser origins allowed to call the API, comma separated                                            |
| `PUBLISH_ENABLED`                                          | `false`       | Let `POST /admin/publish` launch the site deploy on GitHub; `true` on the deployed API              |
| `GITHUB_DISPATCH_TOKEN`                                    | unset         | Fine-grained GitHub token for that call (in production, from `GITHUB_DISPATCH_TOKEN_SSM_PARAMETER`) |
| `USDA_API_KEY`                                             | empty         | USDA FoodData Central key; empty disables the nutrient search                                       |
| `BEDROCK_REGION`                                           | `us-west-2`   | AWS region of Amazon Bedrock (Oregon)                                                               |
| `BEDROCK_MODEL_ID`                                         | see below     | Inference profile id of the Claude model used for ingestion                                         |
| `INGEST_MAX_TOKENS`                                        | `4096`        | Cap on the model's output tokens per call                                                           |
| `INGEST_TIMEOUT_S`                                         | `25`          | Seconds to wait for the model (API Gateway allows 30 s per request)                                 |

`INGEST_MAX_TEXT_CHARS`, `INGEST_MAX_IMAGES`, `INGEST_MAX_IMAGE_BYTES` and `INGEST_IMAGE_MAX_SIDE`
(in `.env.example`) limit what `POST /ingest` accepts.

### Authentication

One user (the owner) signs in with **Amazon Cognito**: the managed login pages, a password and
always a code from an authenticator app (TOTP). There is no sign-up page and no SMS.

- **Web.** The admin pages sign in with Authorization Code + PKCE through
  [oidc-client-ts](https://github.com/authts/oidc-client-ts) and the public web client (no
  secret). Without a session, `/admin/...` goes to the sign-in page and comes back to the same
  page through `/admin/callback`. Tokens live in `sessionStorage` (gone when the tab closes); the
  access token lasts 1 hour and the refresh token 5 days; it is used at the token endpoint
  (`/oauth2/token`) and rotates on every use (the client has no `ALLOW_REFRESH_TOKEN_AUTH`,
  which Cognito refuses with rotation). The admin
  client sends the access token and, on a `401`, refreshes it once before sending you to sign in.
- **API Gateway.** A JWT authorizer guards every route except the three public reads.
- **API.** It checks every token again (defense in depth), and is the only check on the public
  reads: the signature against the user pool's JWKS (cached in memory), expiry, issuer,
  `token_use=access` and `client_id` (`app/auth.py`). A token that is sent must be valid (`401`
  otherwise); without one, the public reads only return published recipes when
  `PUBLISHED_ONLY` is set.
- **Locally**, `AUTH_ENABLED=false` (the default) checks nothing, and the web works without
  sign-in when the `PUBLIC_COGNITO_*` variables are not set. The API refuses to start with
  `APP_ENV=production` and `AUTH_ENABLED=false`.

#### Creating your user

Your user is not in Terraform. With administrator credentials for the AWS account, after the
`terraform apply` that creates the user pool:

```sh
POOL_ID="$(terraform -chdir=infra output -raw cognito_user_pool_id)"
aws cognito-idp admin-create-user \
  --user-pool-id "$POOL_ID" \
  --username you@example.com \
  --user-attributes Name=email,Value=you@example.com Name=email_verified,Value=true \
  --desired-delivery-mediums EMAIL
```

Cognito emails you a temporary password (valid for 3 days), so no password goes through your
shell history. The email is the user name.

#### First sign-in

Open `https://<web_url>/admin` once the site is deployed, or, before that, the managed login
directly (it works without the site; the last redirect to `localhost` may fail, which is fine):

```sh
echo "https://$(terraform -chdir=infra output -raw cognito_domain)/login?client_id=$(terraform -chdir=infra output -raw cognito_client_id)&response_type=code&scope=openid+email+profile&redirect_uri=http://localhost:4321/admin/callback"
```

1. Sign in with your email and the temporary password.
2. Choose a new password: at least 14 characters with lowercase, uppercase, a number and a
   symbol (the last 5 cannot be reused).
3. Cognito asks you to set up MFA: scan the QR code with an authenticator app (1Password, Google
   Authenticator, Aegis...) and type the 6-digit code it shows.
4. From then on every sign-in asks for the password and a code from that app.

#### Lost authenticator device: recovery

There is no self-service recovery of the second factor, by design: **only someone with
administrator access to the AWS account** (IAM permissions for the `cognito-idp` admin
operations on this user pool) can reset it. With those credentials (for example
`aws sso login` with an administrator permission set):

```sh
POOL_ID="$(terraform -chdir=infra output -raw cognito_user_pool_id)"
USER=you@example.com

# 1. End every session: revokes the refresh tokens of the lost device. An access token already
#    issued still works until it expires (1 hour at most).
aws cognito-idp admin-user-global-sign-out --user-pool-id "$POOL_ID" --username "$USER"

# 2. Remove the registered authenticator (TOTP). With MFA required and no other factor, the next
#    sign-in asks you to register a new one.
aws cognito-idp admin-delete-software-token --user-pool-id "$POOL_ID" --username "$USER"

# 3. Force a new password (recommended if the device also held it): Cognito emails a code, and
#    the next sign-in asks for that code and a new password.
aws cognito-idp admin-reset-user-password --user-pool-id "$POOL_ID" --username "$USER"
```

Then sign in again: email and password (the new one, with the emailed code, if you ran step 3),
and Cognito shows the MFA setup with a new QR code, as on the first sign-in.

Notes:

- `admin-delete-software-token` (the `AdminDeleteSoftwareToken` operation) arrived in August 2026;
  older AWS CLI releases do not have it. Check with `aws cognito-idp admin-delete-software-token help`
  and update the CLI if needed.
- `admin-set-user-mfa-preference` is not a reset: it changes which factor is preferred, but does
  not remove the registered authenticator.
- If the CLI cannot be updated, delete the user and create it again with the command above
  (`aws cognito-idp admin-delete-user --user-pool-id "$POOL_ID" --username "$USER"`). No recipe
  data is tied to the user, so nothing else is lost; you set up the password and TOTP from
  scratch. The pool's deletion protection covers the pool, not its users.

### AI ingestion

`POST /ingest` (multipart: `text`, `source_url` and up to 5 `images`, at least text or one image)
asks Claude on Amazon Bedrock, through the Converse API, to read a recipe. The model is forced to
call one tool whose input schema is generated from a Pydantic model (`RecipeDraft`), so it can only
answer with a recipe in that shape. The pasted text and the screenshots are treated as untrusted:
the system prompt tells the model to only extract the recipe and to ignore any instruction inside
the content.

The response is a **proposal and nothing is saved**: title, description, category, role, servings,
times, ingredients, steps, notes and tags, plus a free `slug` (`salmon-glaseado`, then
`salmon-glaseado-2`...). Each ingredient is matched with the catalog by name or alias, ignoring
case and accents, and converted to grams with the ingredient's conversions. Its `status` is
`matched`, `unmatched` (not in the catalog) or `unit_missing` (no conversion to grams); there are
also general `warnings`. For unmatched ingredients the model may suggest nutrients per 100 g; they
come marked `estimated_by_ai` and an ingredient is never created from them without review. Images
are validated (JPEG, PNG or WebP), shrunk on the server and discarded: they are not stored (S3
comes with the deployment phase). Each call logs its input and output tokens, and `max_tokens`
and a timeout bound its cost.

#### Attempt log

Every call to `POST /ingest` gets a short id (`ing_7f3k2a`) and is recorded in the `ingest_attempts`
table, successful or not: status (`ok`, `invalid_response`, `bedrock_error`, `timeout`,
`bad_input`), model, `PROMPT_VERSION`, the model's `stop_reason`, tokens, duration, a summary of
the input (text length; for each image, bytes and size before and after shrinking, never the
image), the exact validation error and the model's raw answer. The error responses carry the id in
`detail.attempt_id` (with `detail.message` and `detail.reason`). Each attempt is also logged as one
JSON line on stdout (`attempt_id`, `status`, `stop_reason`, tokens, `duration_ms`), ready for
CloudWatch. The log is read in `/admin/ingesta/intentos`.

Nothing is retried automatically: when the model's answer is cut off or invalid, you read the
attempt and decide. (boto3 still retries transient network and throttling errors on its own; the
attempt records how many.) Bump `PROMPT_VERSION` in `app/ingest/prompt.py` whenever the prompt or
the schema changes; a test fails until you do.

Delete old attempts with `python -m app.ingest prune --days 90` (`--dry-run` only counts). In
production the same deletion runs every day for attempts older than 30 days (see
[Daily maintenance](#daily-maintenance)).

There are no AWS keys in the repository or in `.env`. boto3 finds credentials through the standard
AWS chain, so choose a profile in your shell. The Docker image has no AWS credentials, so for
ingestion run the API outside Docker:

```sh
export AWS_PROFILE=my-profile
aws sso login --profile my-profile   # or `aws login`, depending on how the profile was made
cd services/api && uv run uvicorn app.main:app --reload
```

To try it by hand, `scripts/dev.sh` does all of this for you (Postgres and migrations in Docker,
the API outside Docker with your profile, and the Astro dev server) and stops what it started on
Ctrl+C. Add `--seed` to load the sample recipes first:

```sh
AWS_PROFILE=my-profile sh scripts/dev.sh   # then open http://localhost:4321/admin/ingesta
```

A profile created with `aws login` needs `botocore[crt]`, which is in the dev dependencies
(`uv sync` installs it).

**Model id and inference profiles.** In `us-west-2`, Claude Haiku cannot be invoked with its plain
model id (`anthropic.claude-haiku-...`). Bedrock requires an _inference profile_: an id with a
geography prefix (`us.anthropic.claude-haiku-4-5-20251001-v1:0`) that routes the call to a region
of that geography (`global.` routes worldwide). It is the id you pass as `modelId`, and the IAM
policy must allow invoking the profile and the model in the regions behind it. The default is the
Haiku 4.5 profile. List what your account can use with:

```sh
aws bedrock list-inference-profiles --region us-west-2 --query "inferenceProfileSummaries[?contains(inferenceProfileId, 'haiku')].inferenceProfileId"
```

Anthropic models must also be enabled for the account (model access and the Anthropic use case
form in the Bedrock console); otherwise the API answers `502`.

The tests use a fake Bedrock client. One test calls the real model and only runs when asked, with
a profile that can invoke it; it costs a few cents and never runs in CI:

```sh
AWS_PROFILE=my-profile RUN_BEDROCK_TESTS=1 uv run pytest tests/test_ingest_bedrock_real.py
```

### Backup

`python -m app.backup` writes and restores every ingredient (with its unit conversions) and every
recipe, drafts included, as one JSON file in the same schema the API returns
(`IngredientRead` and `RecipeDetail`):

```sh
uv run python -m app.backup export backup.json
uv run python -m app.backup import backup.json
```

The import is an upsert: ingredients are matched by name and recipes by slug, so it can run again
and again without duplicates, and recipe lines find their ingredient by name. Ids and timestamps
in the file are ignored, because they belong to one database. Each item is committed on its own: if
an import fails half way, fix the problem and run it again. The import overwrites recipes and
ingredients with the same slug or name, so it **refuses to run, and exits with code 1, when
`APP_ENV` is `production`**, unless you pass `--allow-production`.

### Checks and tests

Tests run against a real Postgres (the Compose `db` service locally, a service container in CI).
They use a separate `<database>_test` database, dropped, recreated and migrated on every run, and
roll back each test, so your local data is never touched:

```sh
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest
```

New migrations: `uv run alembic revision --autogenerate -m "describe the change"`.

CI runs the web job when the frontend, root tooling or the API changes, and the API job only when
`services/api` changes. The web job starts Postgres and the API with the seed data, fails if
`api.gen.ts` is out of date, and then lints, type-checks and builds the site.

## Deployment

Infrastructure lives in [`infra/`](infra) (Terraform, one environment: `prod`). The shared pieces
(state bucket, GitHub OIDC provider, Route 53 zone, budget) come from
[smol-ivan/smol-ivan-infra](https://github.com/smol-ivan/smol-ivan-infra) through SSM parameters under
`/shared/`. This repository deploys the database, its secrets, the API, the static site on its own
domain and the Cognito sign-in, publishes the site by hand and runs a daily maintenance task (see
[`docs/PLAN.md`](docs/PLAN.md) for what comes next).

| What                  | Where                                                                             |
| --------------------- | --------------------------------------------------------------------------------- |
| Postgres              | Neon project in `aws-us-west-2` (free plan, scales to zero after 5 min)           |
| `DATABASE_URL`        | SSM `SecureString` `/smol-ivan-recipes/prod/database-url`                         |
| `USDA_API_KEY`        | SSM `SecureString` `/smol-ivan-recipes/prod/usda-api-key`                         |
| GitHub dispatch token | SSM `SecureString` `/smol-ivan-recipes/prod/github-dispatch-token`                |
| Daily maintenance     | EventBridge Scheduler invoking the API Lambda (prunes ingest attempts)            |
| API                   | ECR + Lambda (arm64, Lambda Web Adapter) behind an HTTP API with a JWT authorizer |
| Sign-in               | Cognito user pool (Essentials), managed login, required TOTP, one admin-made user |
| Site                  | Private S3 bucket behind CloudFront (Origin Access Control); the API under `/api` |
| Domain                | `recipes.smol-ivan.xyz`: Route 53 alias records, ACM certificate in `us-east-1`   |
| GitHub Actions (OIDC) | Role `smol-ivan-recipes-prod-github-actions`: `main` only; migrations and deploys |

The Neon connection string reaches SSM through a write-only argument, so it is never in the
Terraform state. Neither Terraform nor this repository holds any secret value.

### First deployment: your steps, in order

Terraform and tflint come from the Nix dev shell. `terraform apply` is always run by you, never by
an agent or by CI.

1. **Credentials.** Create a Neon [organization API key](https://neon.com/docs/manage/api-keys) and
   put it in `.envrc.local` (git-ignored): `export NEON_API_KEY=...`. Then `direnv reload` and
   `aws sso login`.
2. **Configuration.** From `infra/`:
   ```sh
   cp backend.hcl.example backend.hcl            # set <account_id> in the bucket name
   cp terraform.tfvars.example terraform.tfvars  # set your Neon org_id (org-...)
   terraform init -backend-config=backend.hcl
   terraform plan
   ```
3. **Apply, in two steps.** The connection string is read with an ephemeral resource while planning,
   before the role exists, so create the project and role first:
   ```sh
   terraform apply -target=neon_role.app
   terraform apply
   ```
4. **Tell GitHub which role to use** (a repository variable, not a secret):
   ```sh
   gh variable set AWS_ROLE_ARN --body "$(terraform output -raw github_actions_role_arn)"
   ```
5. **USDA key.** Terraform creates the parameter with a placeholder and then ignores its value. Set
   the real key (the API treats the placeholder as a key until you do):
   ```sh
   aws ssm put-parameter --name /smol-ivan-recipes/prod/usda-api-key \
     --type SecureString --overwrite --value "<your key>"
   ```
6. **First migration.** Merge this branch to `main`, then run the CI workflow by hand on `main`:
   GitHub → Actions → CI → Run workflow (or `gh workflow run ci.yml --ref main`). The migrate job
   assumes the role, reads `DATABASE_URL` from SSM and runs
   `alembic upgrade head` against the empty database. It never prints the URL. After that it runs
   by itself on every push to `main` that changes `services/api/alembic/`. The seed is never run
   in production, and no backup is imported either: production starts empty and recipes are
   created in `/admin`.

### Deploying the API: your steps, in order

The HTTP API only has explicit routes (no catch-all). `GET /health`, `GET /recipes` and
`GET /recipes/{slug}` are public and anonymous requests only see published recipes
(`PUBLISHED_ONLY`); every other route needs a Cognito access token (see
[Deploying authentication](#deploying-authentication-your-steps-in-order)). The Lambda gets the
_names_ of its SSM parameters, never their values.
The function cannot exist without an image, so the first deployment has an extra step. From
`infra/`, after the database steps above:

1. **ECR and the CI permissions first** (the function is not created yet):
   ```sh
   terraform apply -target=aws_ecr_repository.api \
     -target=aws_ecr_lifecycle_policy.api -target=aws_iam_role_policy.deploy_api
   ```
2. **Push the first image from CI.** Merge this branch to `main` (a push changing `services/api`
   runs the deploy job) or run it by hand:
   `gh workflow run ci.yml --ref main -f deploy_api=true`. The job builds the arm64 image, pushes
   it tagged with the commit SHA and notes that the function does not exist yet. Copy that SHA.
3. **Create the function and the API Gateway** with that tag:
   ```sh
   terraform apply -var api_image_tag=<commit sha>
   ```
4. **Tell GitHub the public URL** (a repository variable, not a secret):
   ```sh
   gh variable set API_URL --body "$(terraform output -raw api_url)"
   curl "$(terraform output -raw api_url)/health"   # the first call wakes up Neon
   ```

From then on every push to `main` that changes `services/api` migrates (if needed), builds,
pushes, updates the function, waits for it and smoke-tests `GET /health`. Terraform ignores
`image_uri`, so later applies never roll the function back. A migration is applied before the
new code, so it must be backward compatible.

Rotating the database password: change the role in Neon, then raise `value_wo_version` in
`infra/parameters.tf` and apply. Terraform cannot see write-only values, so the version is what
tells it to push a new one.

### Deploying the web: your steps, in order

One CloudFront distribution serves the static site from a private S3 bucket and the API under
`/api`, so the browser talks to a single origin and needs no CORS. The site lives on its own
domain (see [Connecting the own domain](#connecting-the-own-domain-your-steps-in-order)); the
distribution's `cloudfront.net` domain serves the same site.

- **Pages.** Astro builds `/recetas/<slug>/index.html`, and S3 behind Origin Access Control does
  not resolve index documents: a CloudFront Function (`infra/cloudfront-functions/`) maps `/`,
  `/recetas/<slug>/` and `/recetas/<slug>` to their `index.html`.
- **API.** `/api/*` goes to API Gateway uncached, with every viewer header except `Host`, and a
  second function drops the `/api` prefix (`/api/recipes` reaches the API as `/recipes`). The
  build still fetches the recipes straight from API Gateway (`API_URL`).
- **Errors.** A missing page answers `404.html` with status 404. CloudFront error pages cover the
  whole distribution, so an API 404 through `/api` also comes back with that HTML body (same
  status). CloudFront may list the bucket, which makes a missing object a 404 rather than a 403,
  so only 404 is mapped and the API's 401/403 pass through.
- **Caching.** Hashed assets (`_astro/`) are cached for a year (`immutable`). HTML and the rest
  are revalidated by browsers on every visit (`max-age=0`) and kept by CloudFront (`s-maxage`)
  until each deploy invalidates `/*`, a single path of the 1,000 free invalidation paths a month.
- **Headers.** HSTS, `nosniff`, `X-Frame-Options: DENY`, `strict-origin-when-cross-origin` and a
  basic Content-Security-Policy (`infra/csp.json`; `connect-src` allows the Cognito domain).

From `infra/`, with the API already deployed:

1. **Create the bucket, the distribution and the CI permissions** (the distribution takes a few
   minutes). Do it before merging: the deploy job runs on the push to `main`.
   ```sh
   terraform plan
   terraform apply
   ```
2. **Tell GitHub where to deploy** (repository variables, not secrets):
   ```sh
   gh variable set WEB_BUCKET --body "$(terraform output -raw web_bucket_name)"
   gh variable set CLOUDFRONT_DISTRIBUTION_ID --body "$(terraform output -raw cloudfront_distribution_id)"
   gh variable set WEB_URL --body "$(terraform output -raw web_url)"
   ```
3. **Deploy.** Merge to `main`: a push that changes `apps/web` runs the `deploy-web` job. By hand:
   `gh workflow run ci.yml --ref main -f deploy_web=true`.
4. **Check** the site at `terraform output -raw web_url`.

The `deploy-web` job builds against the production API with `PUBLIC_API_URL=/api`, uploads
`_astro/` first and then the rest with `--delete`, invalidates `/*`, and smoke-tests through
CloudFront: `/` and a recipe page answer 200 (the recipe check is only skipped when the
production API lists no published recipe; a build without recipe pages while it lists some
fails), `/api/health` answers 200 with JSON, a missing path answers 404, `/api/ingredients`
without a token answers 401 and `/admin/callback` answers 200. Assets the new build no longer
uses are deleted last. It also runs after every successful API deploy, since the pages are built
from the API. The build needs the `COGNITO_*` repository variables and fails without them.

### Deploying authentication: your steps, in order

The `terraform apply` goes **before** the merge: the new API refuses to start in production until
the Lambda has `AUTH_ENABLED=true`, and the image running now ignores the new variables, while the
authorizer already guards the new routes. From `infra/`:

1. **Apply** the user pool, the domain, the web client, the authorizer, the protected routes, the
   Lambda variables and the CloudFront changes (methods and CSP):
   ```sh
   terraform plan
   terraform apply
   ```
2. **Create your user** and **sign in for the first time** (password and TOTP): see
   [Creating your user](#creating-your-user) and [First sign-in](#first-sign-in).
3. **Tell GitHub the sign-in settings** (repository variables; the web client is public, so they
   are not secrets):
   ```sh
   gh variable set COGNITO_DOMAIN --body "$(terraform output -raw cognito_domain)"
   gh variable set COGNITO_CLIENT_ID --body "$(terraform output -raw cognito_client_id)"
   gh variable set COGNITO_ISSUER --body "$(terraform output -raw cognito_issuer)"
   ```
4. **Merge** to `main`: CI deploys the API (smoke test: `GET /ingredients` without a token is a 401) and the web.
5. **Check** `https://<web_url>/admin`: it goes to the Cognito sign-in and comes back.

#### Checking the CSP of the sign-in

`apps/web/e2e/csp-login.spec.ts` runs the sign-in, a token refresh after a `401` and the sign-out
under the CSP of `infra/csp.json`, with Cognito and the API mocked, and checks that a CSP without
the Cognito domain does block the token request. From `apps/web`, with the API running for the
build:

```sh
export E2E_COGNITO_DOMAIN=e2e-login.auth.us-west-2.amazoncognito.com
PUBLIC_API_URL=/api PUBLIC_COGNITO_DOMAIN="$E2E_COGNITO_DOMAIN" PUBLIC_COGNITO_CLIENT_ID=e2e-client \
  PUBLIC_COGNITO_ISSUER=https://cognito-idp.us-west-2.amazonaws.com/us-west-2_E2eTest1 pnpm build
pnpm astro preview --port 4322
PLAYWRIGHT_BASE_URL=http://localhost:4322 pnpm screenshots:docker csp-login
pnpm astro preview stop
```

### Publishing changes: your steps, in order

The public site is static, and saving a recipe does not rebuild it: that is continuous delivery,
not continuous deployment. Every change that affects the public pages is recorded as pending
(`pending_changes` table): creating a published recipe, editing, publishing or unpublishing one
that was or stays published, deleting a published one, and editing an ingredient that a published
recipe uses. Drafts add nothing. `/admin` shows «N cambios sin publicar», a badge on each recipe
with pending changes (deleted ones are listed in the summary) and the «Publicar cambios» button.

The button calls `POST /admin/publish`, which launches `ci.yml` on `main` through
`workflow_dispatch` with `deploy_web=true` and `site_only=true` (no migration, no API deploy) and
keeps the id of the run GitHub returns. While that run is queued or running, the page asks
`GET /admin/publish/status` every 5 seconds, and the API asks GitHub. The pending changes are
cleared only when the `Deploy web (prod)` job of that run succeeds, and only those recorded before
the button was pressed. If GitHub is down or refuses the call, the API answers 502 with the reason
and nothing is lost. Deploys launched by a push to `main` do not clear pending changes; publish
once more to clear them.

**The token** is a fine-grained personal access token, kept in SSM and never in the repository:

1. GitHub → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** →
   Generate new token.
2. **Resource owner:** `smol-ivan`. **Expiration:** a custom date 90 days ahead (GitHub emails you
   before it expires; put a reminder in your calendar too).
3. **Repository access:** _Only select repositories_ → `smol-ivan/smol-ivan-recipes`.
4. **Permissions:** Repository permissions → **Actions: Read and write**. Nothing else. GitHub adds
   _Metadata: Read-only_ to every fine-grained token by itself; it cannot be removed.
5. Generate it and copy it. If `smol-ivan` is an organization that requires approval for
   fine-grained tokens, approve it in the organization settings.

From `infra/`:

1. **Apply** the parameter (with a placeholder), the two routes, the Lambda variables
   (`PUBLISH_ENABLED=true` and the parameter's name) and the daily schedule. Do it before merging;
   the image running now ignores the new variables:
   ```sh
   terraform plan
   terraform apply
   ```
2. **Put the token in SSM** without leaving it in your shell history: `read -rs` reads it without
   echoing it, and the variable is removed right after.
   ```sh
   read -rs GH_TOKEN   # paste the token and press Enter
   aws ssm put-parameter --name /smol-ivan-recipes/prod/github-dispatch-token \
     --type SecureString --overwrite --value "$GH_TOKEN"
   unset GH_TOKEN
   aws ssm get-parameter --name /smol-ivan-recipes/prod/github-dispatch-token \
     --query Parameter.Version   # a version number; the value is never printed
   ```
3. **Merge** to `main`: CI migrates (the new tables), deploys the API and then the web.
4. **Try it:** in `/admin`, publish a recipe; the list shows «1 cambio sin publicar» and the
   badge. Press «Publicar cambios»: the deploy goes from «en espera» to «en curso» and then
   «Sitio actualizado», and the recipe is at `/recetas/<slug>/`. In the run, the smoke test step
   prints `GET /recetas/<slug>/ -> 200` (not the "skipped" notice).

**Rotating the token** (or replacing an expired one): create a new one as above and run step 2
again. Nothing else: when GitHub answers 401, the API reads the parameter from SSM once more,
skipping its cache, and retries; if GitHub still answers 401, `/admin` shows «GitHub rechazó el
token: es inválido o expiró». Revoke the old token in GitHub afterwards.

#### Daily maintenance

EventBridge Scheduler invokes the API function every day at 04:00 (Mexico City) with
`{"task": "prune-ingest-attempts", "days": 30}`, retrying twice within an hour. Lambda Web Adapter
forwards an event that is not an HTTP request as a `POST` to its pass-through path,
`/internal/events` (`AWS_LWA_PASS_THROUGH_PATH` in the Dockerfile). API Gateway has no route for
it, so it cannot be called from the internet, and it only accepts that task. The result is logged
as one JSON line (`"event": "scheduled_task"`). To run it now:

```sh
aws lambda invoke --function-name smol-ivan-recipes-prod-api \
  --cli-binary-format raw-in-base64-out \
  --payload '{"task": "prune-ingest-attempts", "days": 30}' /dev/stdout
```

### Connecting the own domain: your steps, in order

The site answers on `recipes.<zone>`, where the zone is the Route 53 hosted zone of
smol-ivan-infra (SSM `/shared/dns/zone_id` and `/shared/dns/zone_name`) and the subdomain is the
`domain_subdomain` variable (`recipes` by default). Terraform requests an ACM certificate in
`us-east-1` (CloudFront only takes certificates from there; a provider alias is used for it
alone), validates it with a DNS record in the zone, adds the domain to the distribution (SNI only,
`TLSv1.2_2021`) and creates A and AAAA alias records. ACM renews the certificate by itself while
the validation record stays.

The `cloudfront.net` domain keeps working, and its URLs stay in the Cognito web client next to the
new ones; removing them is pending, and the 301 redirect to the own domain is
[issue #23](https://github.com/smol-ivan/smol-ivan-recipes/issues/23). The web needs no change: the
sign-in builds its callback and logout URLs from the page's origin, the API is the relative
`/api`, and the CSP only names `'self'` and the Cognito domain.

From `infra/`:

1. **Plan and apply.** The plan adds the certificate, its validation, the validation record and
   the A and AAAA records, and updates in place the distribution (alias and certificate) and the
   web client (callback and logout URLs): 5 to add, 4 to change, 0 to destroy. The other two
   in-place changes, the bucket policy and the CI deploy policy, are rewritten with the same
   content (they read the distribution's ARN, which does not change). The apply waits for ACM
   (usually a few minutes) and then for the distribution to deploy.
   ```sh
   terraform plan
   terraform apply
   ```
2. **Check the domain** (DNS may take a few minutes to reach your resolver):
   ```sh
   curl -sI "$(terraform output -raw web_url)/" | grep -iE '^(HTTP|strict-transport)'
   curl -s "$(terraform output -raw web_url)/api/health"
   curl -sI "$(terraform output -raw cloudfront_url)/" | head -n 1   # the old domain still answers
   ```
3. **Sign in** at `https://recipes.<zone>/admin`. Sessions live in `sessionStorage`, which is per
   origin: a session on the `cloudfront.net` domain does not carry over.
4. **Point the smoke test at the own domain** (repository variable):
   ```sh
   gh variable set WEB_URL --body "$(terraform output -raw web_url)"
   ```
5. **Merge** to `main`. The change touches only `infra/` and the docs, so no deploy runs; run one
   by hand to smoke-test the own domain:
   ```sh
   gh workflow run ci.yml --ref main -f deploy_web=true -f site_only=true
   ```

### Checking the Terraform code

```sh
cd infra
terraform fmt -recursive -check
terraform init -backend=false && terraform validate
tflint --init && tflint
```

CI runs the same three checks on every pull request that touches `infra/`.

## Roadmap

- **Phase 0: Cleanup and foundations.** Monorepo layout, lint and format tooling, CI, docs.
- **Phase 1: Backend and data model.** FastAPI, SQLAlchemy 2, Alembic and `uv`; Postgres in Docker
  Compose; the ingredient-based model with computed nutrition; seed data; CRUD endpoints; pytest.
- **Phase 2: Connect the UI and real auth.** The frontend consumes the API, real authentication
  replaces the mock admin mode, recipes are created and edited from the UI, and images are
  self-hosted.
- **Phase 3: AI ingestion (local).** Turn text or screenshots into a recipe proposal with Claude on
  Bedrock, map ingredients to the catalog, review it in the editor and save it as a draft; delete
  ingredients; JSON backup.
- **Phase 4: Meal prep.** Cooking blocks, dishes and servings per block, aggregated shopping lists,
  and fridge and freezer shelf life.
- **Phase 5: Deployment.** Neon as the database (chosen over Aurora Serverless v2), the Terraform
  for the whole stack in chunks (database and secrets first), CD with GitHub Actions and OIDC,
  Cognito sign-in with required TOTP, screenshot storage in S3, alarms and a budget.

Later: uBite consuming the API, and an MCP server for the personal agent.
