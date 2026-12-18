# PLAN — smol-ivan-recipes

> Plan vivo del proyecto. Lo lee cualquier agente que trabaje en este repo.
> Regla: al terminar una tarea, marcarla aquí y anotar decisiones nuevas en "Decisiones".

## Visión

Recetario personal que yo uso de verdad, con ingesta de recetas asistida por IA
(texto copiado de redes o capturas de pantalla) y soporte para meal prep.
También es proyecto de portafolio: lo que más tiene que verse es la arquitectura,
la infraestructura en AWS y las buenas prácticas.

Ecosistema (cada pieza en su propio repo):

- **smol-ivan-recipes** (este repo): recetas, ingredientes, meal prep. Expone un API.
- **uBite** (otro repo, después): tracker de calorías. Consume recetas por el API.
- **Agente personal** (después): se conecta por MCP a los API de ambas apps.

## Decisiones

| #   | Decisión                                                                                                                                                                             | Motivo                                                                                                     |
| --- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------- |
| D1  | Recetario y uBite son repos separados                                                                                                                                                | Cada app tiene su dominio y su ciclo de vida                                                               |
| D2  | Este repo es un monorepo: `apps/web` (Astro) + `services/api` (FastAPI)                                                                                                              | El frontend y el API se despliegan por separado                                                            |
| D3  | Postgres es la fuente de verdad de las recetas. uBite **no** lee esta base de datos directo; usa el API                                                                              | Contrato estable; cada servicio es dueño de sus datos                                                      |
| D4  | Ingredientes como entidades: `Ingredient` (nutrientes por 100 g) + `RecipeIngredient` (`quantity_g` canónico + unidad de despliegue)                                                 | Permite calcular macros por porción, escalar y armar listas de compra                                      |
| D5  | Tabla de conversión: peso por unidad (ej. diente de ajo) y densidad (ml → g)                                                                                                         | Muchas recetas usan unidades no métricas                                                                   |
| D6  | Nutrientes: USDA FoodData Central (ingredientes sueltos) + Open Food Facts (productos empaquetados)                                                                                  | Cubren distintos tipos de alimento                                                                         |
| D7  | Nutrición de la receta se **calcula** a partir de ingredientes, no se captura a mano                                                                                                 | Una sola fuente de verdad                                                                                  |
| D8  | Código, API y docs en inglés; UI en español                                                                                                                                          | Portafolio público                                                                                         |
| D9  | Nube: AWS, todo con Terraform; CI/CD con GitHub Actions (OIDC, sin llaves guardadas)                                                                                                 | Alineado con lo que estoy aprendiendo                                                                      |
| D10 | La ingesta con IA **nunca guarda sola**: genera un borrador, yo lo reviso y guardo                                                                                                   | Control de calidad de los datos                                                                            |
| D11 | Las 6 recetas del mock se quedan como datos semilla / de prueba                                                                                                                      | Son reales (quizá salvo la de salmón)                                                                      |
| D12 | API en Lambda (FastAPI + Mangum), no una instancia siempre encendida                                                                                                                 | Uso personal y esporádico: casi sin costo                                                                  |
| D13 | Base de datos serverless, por decidir entre **Aurora Serverless v2** (escala a cero) y **Neon** (capa gratuita). RDS fijo queda descartado                                           | RDS fijo es un costo mensual constante; ver sección "Base de datos"                                        |
| D14 | Tailwind v4 sigue cargando `tailwind.config.mjs` (sintaxis v3) vía `@config` en `global.css`; no se migra a `@theme` por ahora                                                       | Verificado: los tokens del tema se generan en el CSS del build. Migrar no aporta nada visible hoy          |
| D15 | ESLint, Prettier y lefthook viven en la raíz del monorepo; `services/api` (Python) no entra al workspace de pnpm                                                                     | Un solo config para todo el código JS; Python tendrá sus propias herramientas (`uv`, ruff)                 |
| D16 | El `postinstall` de lefthook está bloqueado en `allowBuilds`; los hooks se instalan con el script `prepare` de la raíz                                                               | pnpm 12 falla si hay build scripts sin aprobar; así no se ejecuta código de terceros al instalar           |
| D17 | El engine de SQLAlchemy se crea en el `lifespan` y vive en `app.state`; no hay engine a nivel de módulo. `DB_USE_NULL_POOL` desactiva el pool (opción para Lambda)                   | Sin estado global ligado a un servidor que vive siempre: corre igual en uvicorn, tests y Lambda con Mangum |
| D18 | Pool pequeño (2 + 3 de overflow), `pool_pre_ping` y `DB_CONNECT_TIMEOUT` de 15 s por defecto, todo configurable por variables de entorno                                             | La base de datos serverless tarda en despertar y cada Lambda tiene su propio pool                          |
| D19 | Las migraciones corren en un servicio `migrate` aparte en Docker Compose (y en un paso de CI), no al arrancar el API                                                                 | Igual que en producción: Alembic desde CI, nunca desde la app                                              |
| D20 | `DATABASE_URL` acepta `postgresql://` y se convierte a `postgresql+asyncpg://`                                                                                                       | Neon y AWS entregan la URL sin driver. Pendiente para la Fase 4: `sslmode` (Neon) no lo entiende asyncpg   |
| D21 | En el entorno Nix, Python 3.13 viene de Nix y uv solo maneja paquetes (`UV_PYTHON_DOWNLOADS=never`); `LD_LIBRARY_PATH` expone `libstdc++` para wheels como greenlet                  | Una sola versión de Python fijada en `flake.lock`; Docker y CI usan su propio 3.13 según `.python-version` |
| D22 | CI en un solo workflow con `dorny/paths-filter`: el job `web` corre si cambia el frontend o la configuración de la raíz, el job `api` si cambia `services/api`. `push` solo a `main` | Un job que no aplica queda _skipped_, que cuenta como verde si después se marca como check requerido       |

## Arquitectura objetivo (AWS)

```
            ┌──────────────┐
Navegador ─▶│  CloudFront  │──▶ S3 (Astro estático)
            └──────┬───────┘
                   │ /api
                   ▼
            API Gateway ─▶ Lambda (FastAPI) ─▶ Postgres serverless (Aurora o Neon)
                                 │
                                 ├─▶ Bedrock (Claude) — ingesta de recetas
                                 └─▶ S3 (capturas subidas)
Auth: Cognito (un solo usuario: yo puedo editar; lectura pública o privada, por decidir)
Observabilidad: CloudWatch logs + alarmas. Costos: AWS Budgets con alerta.
```

Local: todo corre con Docker Compose (Postgres + API) y el dev server de Astro.

### Base de datos: Aurora Serverless v2 vs Neon (decidir antes de la Fase 4)

En el código no cambia nada: los dos son Postgres. Solo cambia `DATABASE_URL`.

|                  | Aurora Serverless v2                                                  | Neon                                                   |
| ---------------- | --------------------------------------------------------------------- | ------------------------------------------------------ |
| Proveedor        | AWS                                                                   | Neon (corre sobre AWS; elegir `us-east-1`)             |
| Costo en reposo  | Escala a cero cuando no se usa; se paga al despertar + almacenamiento | Capa gratuita                                          |
| Arranque en frío | ~10–15 s la primera petición tras estar dormida                       | También se suspende; arranque corto                    |
| Red              | Dentro de la VPC; la Lambda debe estar en la VPC                      | Por internet con TLS                                   |
| Terraform        | Provider de AWS                                                       | Provider oficial de Neon (mismo repo, multi-proveedor) |
| Credenciales     | Secrets Manager                                                       | Secrets Manager                                        |
| Lo que demuestra | Todo dentro de AWS, VPC, redes privadas                               | Infraestructura con más de un proveedor                |

Consideraciones para ambos:

- Timeout del API y del pool de conexiones más largo, para aguantar el primer arranque.
- Pool de conexiones pequeño (Lambda abre muchas conexiones en paralelo).
- Migraciones con Alembic desde CI, nunca a mano.
- Se puede empezar con Neon y migrar a Aurora después (o al revés) con `pg_dump`/`pg_restore`.
- Antes de desplegar: confirmar precios actuales y activar AWS Budgets con alerta.

## Fases

### Fase 0 — Limpieza y base ✅

- [x] Reestructurar a monorepo (`apps/web`, pnpm workspaces)
- [x] Borrar restos del starter (`Welcome.astro`, `Layout.astro`, assets sin uso)
- [x] Arreglar errores de `astro check` (`@types/node`) y `package.json` sin nombre
- [x] ESLint + Prettier, script `test`/`lint`/`check` (`lint`, `check` y `build` listos; `test` queda para la Fase 1, cuando haya tests)
- [x] Verificar que Tailwind v4 carga los tokens del tema
- [x] README real en inglés (qué es, arquitectura, cómo correrlo)
- [x] GitHub Actions: CI con install, lint, check y build
- [x] AGENTS.md apunta a este PLAN y define convenciones (Conventional Commits, ramas)
- [x] Hook de pre-commit con lefthook (Prettier + ESLint sobre archivos en staging)

### Fase 1 — Backend y modelo de datos 🚧

- [x] `services/api`: FastAPI async + SQLAlchemy 2 + Alembic, gestionado con `uv` (esqueleto con `GET /health`, migración inicial vacía, Dockerfile multi-stage)
- [x] Docker Compose con Postgres (Postgres 17 + `migrate` + API)
- [ ] Modelo: `Ingredient`, `UnitConversion`, `Recipe`, `RecipeIngredient`, `Step`, etiquetas, `role` (complete/protein/base/side/sauce), `fridge_days`, `freezer_days`
- [ ] Cálculo de nutrición por receta y por porción
- [ ] Seed con las 6 recetas del mock (ingredientes en gramos)
- [ ] Endpoints CRUD de recetas e ingredientes, OpenAPI documentado
- [ ] Tests (pytest) + CI para el API (base lista: pytest contra Postgres real y job de CI con ruff, mypy y pytest; faltan tests de modelo y endpoints)

### Fase 2 — Conectar UI y auth real ⬜

- [ ] Astro consume el API (quitar el mock)
- [ ] Auth real (Cognito o equivalente local), quitar el `?admin=true`
- [ ] Crear y editar recetas desde la UI
- [ ] Imágenes propias (no hotlinks)

### Fase 3 — Meal prep ⬜

- [ ] Bloques de cocina (ej. domingo y martes/jueves, ligados al tianguis)
- [ ] Elegir 2–3 platillos por bloque, comidas por día (sin desayuno) → porciones
- [ ] Lista de compras sumada por bloque
- [ ] Mostrar duración en refri/congelador

### Fase 4 — Despliegue ⬜

- [ ] Decidir base de datos (D13): Aurora Serverless v2 o Neon
- [ ] Terraform: S3, CloudFront, API Gateway, Lambda, base de datos, Secrets Manager, Cognito, IAM
- [ ] CD con GitHub Actions + OIDC
- [ ] Entornos (al menos `prod`), alarmas y presupuesto

### Fase 5 — Ingesta con IA ⬜

- [ ] Endpoint que recibe texto o imagen → receta estructurada (Bedrock)
- [ ] Mapeo de ingredientes al catálogo (o crear nuevos con revisión)
- [ ] Vista previa editable antes de guardar
- [ ] Subida de capturas a S3

### Después

- uBite (repo aparte) consumiendo el API
- Servidor MCP del recetario para el agente personal
