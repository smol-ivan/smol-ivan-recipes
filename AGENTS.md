# AGENTS.md

## Project plan

[`docs/PLAN.md`](docs/PLAN.md) is the source of truth for the project's vision, decisions and
phased roadmap. Read it before starting any task, and stay within the current phase unless told
otherwise.

## Repository layout

pnpm workspaces monorepo:

- `apps/web`: Astro frontend (Tailwind CSS v4, TypeScript). The UI text is in Spanish.
- `services/api`: FastAPI service (planned for Phase 1; Python and not part of the pnpm workspace).
- `docs/`: plan and status reports.

Code, API and docs are written in English. The UI is in Spanish.

## Commands

Run these from the repository root:

- `pnpm lint`: ESLint plus a Prettier format check
- `pnpm format`: format every file with Prettier
- `pnpm check`: `astro check` type-check
- `pnpm build`: static build of `apps/web`

Run all three of `pnpm lint`, `pnpm check` and `pnpm build` before you consider a task done; CI
runs the same steps.

Always check the exit code of every command; never pipe the output of a check through `tail` or
`head`.

## Conventions

- **Conventional Commits** (`feat:`, `fix:`, `chore:`, `docs:`, `ci:`, `refactor:`, `test:`,
  `style:`), with an optional scope such as `feat(web):` or `fix(api):`. Keep commits small and
  focused.
- **One branch per task**, named after the commit type: `feat/...`, `fix/...`, `chore/...`,
  `docs/...`. Never commit directly to `main`.
- **Update the plan when you finish:** tick the task in `docs/PLAN.md` and record any new decision
  in its "Decisiones" table.
- **Migrations must be backward compatible** (first add, then remove), because they are applied before the new code is deployed.
- A lefthook pre-commit hook runs Prettier and ESLint on staged files. Don't bypass it.
- Fetch main branch to check if is merged already

## Infrastructure rules

- Never run `terraform apply` or `terraform destroy`. You may run `terraform fmt`, `terraform validate`,
  `tflint` and `terraform plan`; the owner runs apply.
- No secret goes in a versioned file: no API keys, passwords or connection strings in code, Terraform,
  workflows, docs or examples. Secrets live in `.envrc.local` (git-ignored) locally and in SSM
  Parameter Store in AWS.

## Development

When starting the dev server, use background mode from `apps/web`:

```
cd apps/web && pnpm astro dev --background
```

Manage the background server with `astro dev stop`, `astro dev status` and `astro dev logs` (also
from `apps/web`).

## Astro documentation

Full documentation: https://docs.astro.build

Consult these guides before working on related tasks:

- [Adding pages, dynamic routes, or middleware](https://docs.astro.build/en/guides/routing/)
- [Working with Astro components](https://docs.astro.build/en/basics/astro-components/)
- [Using React, Vue, Svelte, or other framework components](https://docs.astro.build/en/guides/framework-components/)
- [Adding or managing content](https://docs.astro.build/en/guides/content-collections/)
- [Adding styles or using Tailwind](https://docs.astro.build/en/guides/styling/)
- [Supporting multiple languages](https://docs.astro.build/en/guides/internationalization/)
