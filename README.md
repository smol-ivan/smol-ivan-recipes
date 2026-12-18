# smol-ivan-recipes

A personal recipe book that I actually use, with AI-assisted recipe ingestion (text copied from
social media or screenshots) and meal-prep support.

It is also a portfolio project: the focus is on architecture, AWS infrastructure and engineering
practices.

> **Status:** early stage. The frontend is a static Astro prototype backed by mock data. The API,
> database and cloud infrastructure come in later phases (see [Roadmap](#roadmap)).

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
Auth: Cognito (single editor; public or private reading, to be decided)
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

Locally, everything will run with Docker Compose (Postgres + API) next to the Astro dev server.

The full plan, with every decision and its rationale, is in [`docs/PLAN.md`](docs/PLAN.md) (in
Spanish).

## Repository layout

```
apps/
  web/          Astro frontend (Tailwind CSS v4, TypeScript)
services/
  api/          FastAPI service (planned, Phase 1)
docs/           Project plan and status reports
```

## Running locally

Requirements: Node.js ≥ 22.12 and pnpm (the version is pinned in `package.json`). If you use Nix,
`direnv allow` (or `nix develop`) gives you a shell with both.

```sh
pnpm install
pnpm dev        # Astro dev server on http://localhost:4321
```

Other commands, all run from the repository root:

| Command        | What it does                                |
| -------------- | ------------------------------------------- |
| `pnpm lint`    | ESLint and a Prettier format check          |
| `pnpm format`  | Format every file with Prettier             |
| `pnpm check`   | Type-check with `astro check`               |
| `pnpm build`   | Build the static site into `apps/web/dist/` |
| `pnpm preview` | Serve the production build                  |

A Git pre-commit hook ([lefthook](https://github.com/evilmartians/lefthook)) runs Prettier and
ESLint on staged files. `pnpm install` installs it.

## Roadmap

- **Phase 0: Cleanup and foundations.** Monorepo layout, lint and format tooling, CI, docs.
- **Phase 1: Backend and data model.** FastAPI, SQLAlchemy 2, Alembic and `uv`; Postgres in Docker
  Compose; the ingredient-based model with computed nutrition; seed data; CRUD endpoints; pytest.
- **Phase 2: Connect the UI and real auth.** The frontend consumes the API, real authentication
  replaces the mock admin mode, recipes are created and edited from the UI, and images are
  self-hosted.
- **Phase 3: Meal prep.** Cooking blocks, dishes and servings per block, aggregated shopping lists,
  and fridge and freezer shelf life.
- **Phase 4: Deployment.** Choose the database (Aurora Serverless v2 or Neon), write the Terraform
  for the whole stack, set up CD with GitHub Actions and OIDC, and add alarms and a budget.
- **Phase 5: AI ingestion.** Turn text or a screenshot into a structured recipe draft with Bedrock,
  map ingredients to the catalog, and add an editable preview before saving.

Later: uBite consuming the API, and an MCP server for the personal agent.
