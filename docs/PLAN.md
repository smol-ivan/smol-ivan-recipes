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

| #   | Decisión                                                                                                                                                                                                                                                                                                                                                                                                       | Motivo                                                                                                                                                         |
| --- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| D1  | Recetario y uBite son repos separados                                                                                                                                                                                                                                                                                                                                                                          | Cada app tiene su dominio y su ciclo de vida                                                                                                                   |
| D2  | Este repo es un monorepo: `apps/web` (Astro) + `services/api` (FastAPI)                                                                                                                                                                                                                                                                                                                                        | El frontend y el API se despliegan por separado                                                                                                                |
| D3  | Postgres es la fuente de verdad de las recetas. uBite **no** lee esta base de datos directo; usa el API                                                                                                                                                                                                                                                                                                        | Contrato estable; cada servicio es dueño de sus datos                                                                                                          |
| D4  | Ingredientes como entidades: `Ingredient` (nutrientes por 100 g) + `RecipeIngredient` (`quantity_g` canónico + unidad de despliegue)                                                                                                                                                                                                                                                                           | Permite calcular macros por porción, escalar y armar listas de compra                                                                                          |
| D5  | Tabla de conversión: peso por unidad (ej. diente de ajo) y densidad (ml → g)                                                                                                                                                                                                                                                                                                                                   | Muchas recetas usan unidades no métricas                                                                                                                       |
| D6  | Nutrientes: USDA FoodData Central (ingredientes sueltos) + Open Food Facts (productos empaquetados)                                                                                                                                                                                                                                                                                                            | Cubren distintos tipos de alimento                                                                                                                             |
| D7  | Nutrición de la receta se **calcula** a partir de ingredientes, no se captura a mano                                                                                                                                                                                                                                                                                                                           | Una sola fuente de verdad                                                                                                                                      |
| D8  | Código, API y docs en inglés; UI en español                                                                                                                                                                                                                                                                                                                                                                    | Portafolio público                                                                                                                                             |
| D9  | Nube: AWS, todo con Terraform; CI/CD con GitHub Actions (OIDC, sin llaves guardadas)                                                                                                                                                                                                                                                                                                                           | Alineado con lo que estoy aprendiendo                                                                                                                          |
| D10 | La ingesta con IA **nunca guarda sola**: genera un borrador, yo lo reviso y guardo                                                                                                                                                                                                                                                                                                                             | Control de calidad de los datos                                                                                                                                |
| D11 | Las 6 recetas del mock se quedan como datos semilla / de prueba                                                                                                                                                                                                                                                                                                                                                | Son reales (quizá salvo la de salmón)                                                                                                                          |
| D12 | API en Lambda (FastAPI + Mangum), no una instancia siempre encendida                                                                                                                                                                                                                                                                                                                                           | Uso personal y esporádico: casi sin costo                                                                                                                      |
| D13 | Base de datos serverless, por decidir entre **Aurora Serverless v2** (escala a cero) y **Neon** (capa gratuita). RDS fijo queda descartado                                                                                                                                                                                                                                                                     | RDS fijo es un costo mensual constante; ver sección "Base de datos"                                                                                            |
| D14 | Tailwind v4 sigue cargando `tailwind.config.mjs` (sintaxis v3) vía `@config` en `global.css`; no se migra a `@theme` por ahora                                                                                                                                                                                                                                                                                 | Verificado: los tokens del tema se generan en el CSS del build. Migrar no aporta nada visible hoy                                                              |
| D15 | ESLint, Prettier y lefthook viven en la raíz del monorepo; `services/api` (Python) no entra al workspace de pnpm                                                                                                                                                                                                                                                                                               | Un solo config para todo el código JS; Python tendrá sus propias herramientas (`uv`, ruff)                                                                     |
| D16 | El `postinstall` de lefthook está bloqueado en `allowBuilds`; los hooks se instalan con el script `prepare` de la raíz                                                                                                                                                                                                                                                                                         | pnpm 12 falla si hay build scripts sin aprobar; así no se ejecuta código de terceros al instalar                                                               |
| D17 | El engine de SQLAlchemy se crea en el `lifespan` y vive en `app.state`; no hay engine a nivel de módulo. `DB_USE_NULL_POOL` desactiva el pool (opción para Lambda)                                                                                                                                                                                                                                             | Sin estado global ligado a un servidor que vive siempre: corre igual en uvicorn, tests y Lambda con Mangum                                                     |
| D18 | Pool pequeño (2 + 3 de overflow), `pool_pre_ping` y `DB_CONNECT_TIMEOUT` de 15 s por defecto, todo configurable por variables de entorno                                                                                                                                                                                                                                                                       | La base de datos serverless tarda en despertar y cada Lambda tiene su propio pool                                                                              |
| D19 | Las migraciones corren en un servicio `migrate` aparte en Docker Compose (y en un paso de CI), no al arrancar el API                                                                                                                                                                                                                                                                                           | Igual que en producción: Alembic desde CI, nunca desde la app                                                                                                  |
| D20 | `DATABASE_URL` acepta `postgresql://` y se convierte a `postgresql+asyncpg://`                                                                                                                                                                                                                                                                                                                                 | Neon y AWS entregan la URL sin driver. Pendiente para la Fase 5: `sslmode` (Neon) no lo entiende asyncpg                                                       |
| D21 | En el entorno Nix, Python 3.13 viene de Nix y uv solo maneja paquetes (`UV_PYTHON_DOWNLOADS=never`); `LD_LIBRARY_PATH` expone `libstdc++` para wheels como greenlet                                                                                                                                                                                                                                            | Una sola versión de Python fijada en `flake.lock`; Docker y CI usan su propio 3.13 según `.python-version`                                                     |
| D22 | CI en un solo workflow con `dorny/paths-filter`: el job `web` corre si cambia el frontend o la configuración de la raíz, el job `api` si cambia `services/api`. `push` solo a `main`                                                                                                                                                                                                                           | Un job que no aplica queda _skipped_, que cuenta como verde si después se marca como check requerido                                                           |
| D23 | Los valores enumerados (`category`, `role`, `status`, `source`, tipo de nota) son `text` con `CHECK`, no `ENUM` nativo de Postgres                                                                                                                                                                                                                                                                             | Agregar un valor es una migración de una línea                                                                                                                 |
| D24 | Cantidades y nutrientes son `numeric` en la base y `Decimal` en el API; en el JSON siempre salen como números                                                                                                                                                                                                                                                                                                  | Sumas y redondeo exactos; Pydantic serializaría `Decimal` como string                                                                                          |
| D25 | Las notas del chef (`extras` del mock: tipo, tema, texto) van en una tabla `recipe_notes`. Los `tips` del mock (slugs sin texto, sin uso en la UI) no se migran                                                                                                                                                                                                                                                | `ChefNotes` lee `extras`; guardar los slugs no aportaba nada                                                                                                   |
| D26 | Nutrición: redondeo hacia arriba en .5 solo al final; kcal y sodio a entero, gramos a 1 decimal; por porción se calcula del total sin redondear                                                                                                                                                                                                                                                                | Los errores de redondeo no se acumulan                                                                                                                         |
| D27 | `GET /recipes` devuelve solo `published` si no se pide `status`, y no incluye nutrición (solo el detalle)                                                                                                                                                                                                                                                                                                      | Sin auth, los borradores no se listan por defecto; la lista queda ligera                                                                                       |
| D28 | `PATCH`: un campo de lista (`ingredients`, `steps`, `notes`, `tags`, `unit_conversions`) reemplaza la lista completa; la posición es el orden de la lista. ~~El API pide `quantity_g` y no convierte unidades~~ (reemplazado por D39)                                                                                                                                                                          | Contrato simple; `to_grams` queda listo para la ingesta (Fase 3)                                                                                               |
| D29 | Búsqueda de ingredientes con `unaccent` + `ILIKE` sobre nombre y alias, sin índice                                                                                                                                                                                                                                                                                                                             | El catálogo es pequeño; `pg_trgm` si algún día hace falta                                                                                                      |
| D30 | Los tests de integración usan `<base>_test`, que se borra, se recrea y se migra con Alembic en cada corrida; cada test corre en una transacción que se revierte                                                                                                                                                                                                                                                | Nunca tocan los datos locales y prueban la migración                                                                                                           |
| D31 | Seed: valores de USDA SR Legacy (2018-04) con su `fdcId`; los estimados van con `source=manual` y el origen documentado. Si USDA no publica un nutriente (azúcares en 3 casos) se guarda 0. Unidades de despliegue en singular (`diente`, `tallo`, `pieza`)                                                                                                                                                    | Fuente trazable sin integrar aún la API de USDA                                                                                                                |
| D32 | `recipe_ingredients.discarded`: ingredientes que se cuelan o se desechan (kombu del caldo, flores de jamaica, agua de cocción). Aparecen en la receta y en la futura lista de compras, pero no cuentan en la nutrición, igual que los opcionales                                                                                                                                                               | La nutrición refleja lo que se come, no lo que se compra                                                                                                       |
| D33 | El seed es solo para desarrollo local y tests: sobrescribe datos. Se niega a correr (código de salida 1) si `APP_ENV=production`                                                                                                                                                                                                                                                                               | Nunca debe correr contra producción                                                                                                                            |
| D34 | Las páginas públicas de recetas son estáticas: Astro las genera en build consultando el API (solo `status=published`). Las herramientas privadas (edición, borradores, ingesta, meal prep) serán componentes del lado del cliente que llaman al API. En la Fase 5, publicar o editar una receta dispara un rebuild y deploy                                                                                    | Sitio público rápido y barato en S3 + CloudFront; lo dinámico solo donde hace falta                                                                            |
| D35 | CI: el job `web` levanta Postgres, migra, corre el seed y arranca el API dentro del job antes de compilar. Regenera `api.gen.ts` y falla si difiere del versionado (`git diff --exit-code`). Cambios en `services/api` también disparan el job `web`                                                                                                                                                           | Compila contra el API real: si el contrato cambia y rompe el web, el PR lo muestra. Un snapshot JSON se desactualizaría sin avisar                             |
| D36 | Los tipos del API se generan con `openapi-typescript` desde `/openapi.json` (`pnpm --filter ./apps/web gen:api-types`) y se versionan en `src/types/api.gen.ts`. `API_URL` se declara con `astro:env` y es obligatoria                                                                                                                                                                                         | `astro check` no necesita el API; si falta la URL, el build falla con un mensaje claro                                                                         |
| D37 | ~~El código `REC-NNN` cuenta desde la receta más antigua (`created_at`)~~ (reemplazado por D43); la portada y anterior/siguiente siguen el orden del API (más nuevas primero). El pie de foto es el título: el modelo no tiene `caption` ni temperatura interna, y el "% VDR" del mock se quitó                                                                                                                | Códigos estables al agregar recetas; no se muestran datos que el API no tiene                                                                                  |
| D38 | Playwright corre en la imagen oficial de Docker (`mcr.microsoft.com/playwright`, con la misma versión que `@playwright/test`) con `pnpm screenshots:docker`, red del host y el usuario del host                                                                                                                                                                                                                | Los navegadores que descarga Playwright no corren en NixOS; la imagen no toca el flake y fija la versión del navegador                                         |
| D39 | En `POST`/`PATCH` de recetas y en la vista previa, una línea trae `quantity_g`, o `display_quantity` + `display_unit` y el API calcula los gramos con `to_grams` (conversiones del ingrediente o densidad). Si llegan los tres, gana `quantity_g`. Una unidad sin conversión responde 422 con el formato de validación de FastAPI: `type: unit_conversion`, `loc` de la línea y `ctx` con ingrediente y unidad | Las recetas se capturan como se leen (2 dientes, 1 taza); la UI y la ingesta (Fase 3) no repiten la conversión. El 422 estructurado deja marcar la fila exacta |
| D40 | `POST /recipes/nutrition-preview` calcula la nutrición de ingredientes sin guardar (mismas reglas y conversiones). El editor lo llama con 400 ms de debounce; el frontend nunca calcula nutrición                                                                                                                                                                                                              | D7: una sola fuente de verdad, también mientras se edita                                                                                                       |
| D41 | `GET /recipes` acepta `status` repetido (`?status=draft&status=published`); sin `status` sigue listando solo `published` (D27)                                                                                                                                                                                                                                                                                 | Extensible si se agrega un status; el default público no cambia                                                                                                |
| D42 | CORS por `CORS_ORIGINS` (lista separada por comas). Vacío por defecto: no se monta el middleware. Docker Compose permite `http://localhost:4321`                                                                                                                                                                                                                                                               | Las islas de `/admin` llaman al API desde el navegador; en producción el origen será el de CloudFront                                                          |
| D43 | El código `REC-NNN` sale del `id` de la receta (`Identity`, nunca se reutiliza); `RecipeSummary` expone `id`                                                                                                                                                                                                                                                                                                   | Los códigos no cambian al borrar recetas                                                                                                                       |
| D44 | Las herramientas de `/admin` son islas de Preact (`@astrojs/preact`, `client:only`); las páginas públicas no cargan framework. Alternativas: JS plano (mucho DOM a mano para listas, reordenar y autocompletado) o Svelte (otro lenguaje de plantillas y más tooling)                                                                                                                                          | ~4 KB, TSX tipado con `api.gen.ts`, y ESLint y `astro check` ya cubren TS                                                                                      |
| D45 | `PUBLIC_API_URL` (`astro:env`, contexto `client`, obligatoria) es el API como lo ve el navegador; `API_URL` sigue siendo la del build                                                                                                                                                                                                                                                                          | En la Fase 5 pueden diferir (por ejemplo `/api` detrás de CloudFront)                                                                                          |
| D46 | Editor: listas que se reordenan con botones ↑/↓ (sin arrastrar), diálogos propios sobre `<dialog>` (sin `confirm()`/`alert()`). Los gramos cargados de una receta se descartan al cambiar cantidad, unidad o ingrediente, para que el API convierta de nuevo; los gramos escritos a mano siempre ganan. En ingredientes de USDA u Open Food Facts los nutrientes no se editan desde la UI                      | Accesible por teclado; los gramos no quedan desfasados de la cantidad; los valores trazables no se alteran a mano                                              |
| D47 | La auth real pasa a la Fase 5 (Cognito). El modo admin falso se quitó por completo; `login.astro` queda sin uso. El mock de ingesta pasó de `/recetas/nueva` a `/admin/ingesta`                                                                                                                                                                                                                                | Sin auth no tiene sentido simularla; sin enlaces públicos hacia `/admin`                                                                                       |
| D48 | Orden de fases: la ingesta con IA (Fase 3, todo en local) va antes del meal prep (Fase 4) y del despliegue (Fase 5)                                                                                                                                                                                                                                                                                            | La ingesta es lo que más se usa para llenar el recetario; el meal prep se apoya en tener recetas cargadas                                                      |
| D49 | Ingesta con Claude en Bedrock (Converse API + tool use forzado, esquema JSON derivado de Pydantic). Región `us-west-2`; el modelo se invoca con un inference profile (ID con prefijo `us.`), por defecto `us.anthropic.claude-haiku-5-5`. Modelo y región en variables de entorno; credenciales solo por la cadena estándar de AWS (`AWS_PROFILE`)                                                             | En `us-west-2` Haiku no admite invocación directa, solo por inference profile (verificado con `list-foundation-models` y `list-inference-profiles`)            |
| D50 | `POST /ingest` devuelve una propuesta y no guarda nada (D10). Las imágenes se validan, se reducen en el servidor y se descartan; S3 llega en la Fase 5. El texto y las imágenes son contenido no confiable: el prompt del sistema pide solo extraer la receta e ignorar instrucciones del contenido                                                                                                            | El modelo solo puede responder con el esquema de la receta; lo que hace el usuario con la propuesta pasa por el editor                                         |
| D51 | Cada línea de la propuesta vuelve como `matched`, `unmatched` o `unit_missing`. Los nutrientes que el modelo sugiere para un `unmatched` van marcados como estimados por IA y el ingrediente nunca se crea solo: se crea desde el formulario corto, confirmados o corregidos                                                                                                                                   | Evita que valores inventados entren al catálogo sin revisión                                                                                                   |
| D52 | Costo de Bedrock acotado con `max_tokens`, timeout, máximo de 5 imágenes reducidas y log de los tokens de cada llamada                                                                                                                                                                                                                                                                                         | Visibilidad del gasto desde el primer día                                                                                                                      |
| D53 | `DELETE /ingredients/{id}` solo borra si ningún `recipe_ingredient` lo usa; si no, 409 con las recetas que lo usan                                                                                                                                                                                                                                                                                             | La FK ya es `RESTRICT`; el 409 dice qué corregir                                                                                                               |
| D54 | Respaldo en JSON (`python -m app.backup export` e `import`) con el esquema del API; el import hace upsert por slug (recetas) y por nombre (ingredientes) y se niega a correr con `APP_ENV=production` salvo con una bandera explícita                                                                                                                                                                          | Respaldo portable y repetible sin tocar el servidor de base de datos                                                                                           |

## Riesgos

| Riesgo                                                                                            | Mitigación                                                                                                                                                     |
| ------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| El API no tiene autenticación: cualquiera que lo alcance puede crear, editar y borrar recetas     | Solo corre en local hasta la Fase 5 (auth real); no se despliega antes                                                                                         |
| Las páginas de `/admin` van en el build estático: desplegadas sin auth, cualquiera las abre (D47) | Antes de desplegar (Fase 5), protegerlas con Cognito o sacarlas del build público                                                                              |
| No hay `DELETE /ingredients`: un ingrediente creado por error queda en el catálogo                | Por ahora se corrige editándolo; el endpoint llega en la Fase 3 (D53)                                                                                          |
| El seed sobrescribe recetas e ingredientes; correrlo contra producción borraría ediciones reales  | Solo para desarrollo local y tests; se niega a correr con `APP_ENV=production` (D33). En la Fase 5, el entorno de producción debe definir `APP_ENV=production` |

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

### Base de datos: Aurora Serverless v2 vs Neon (decidir antes de la Fase 5)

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

### Fase 1 — Backend y modelo de datos ✅

- [x] `services/api`: FastAPI async + SQLAlchemy 2 + Alembic, gestionado con `uv` (esqueleto con `GET /health`, migración inicial vacía, Dockerfile multi-stage)
- [x] Docker Compose con Postgres (Postgres 17 + `migrate` + API)
- [x] Modelo: `Ingredient`, `UnitConversion`, `Recipe`, `RecipeIngredient`, `Step`, etiquetas, `role` (complete/protein/base/side/sauce), `fridge_days`, `freezer_days` (más `RecipeNote` y `condition_label`; migración con `unaccent`)
- [x] Cálculo de nutrición por receta y por porción (`app/nutrition.py`, módulo puro con tests unitarios)
- [x] Seed con las 6 recetas del mock (ingredientes en gramos), idempotente: `uv run python -m app.seed`
- [x] Endpoints CRUD de recetas e ingredientes, OpenAPI documentado (sin auth: ver Riesgos)
- [x] Tests (pytest) + CI para el API: unitarios (nutrición, unidades) y de integración contra Postgres real (endpoints, seed)
- [x] Healthcheck del contenedor `api` en Docker Compose

### Fase 2 — Conectar UI ⬜

- [x] Parte A: Astro consume el API (quitar el mock), solo lectura (D34–D37)
  - [x] Tipos de TypeScript generados del OpenAPI, con script para regenerarlos
  - [x] Cliente del API con `API_URL` (`.env.example`)
  - [x] Portada y detalle desde el API; nutrición del API (total y por porción)
  - [x] Componentes con el modelo nuevo: grupos, opcionales y desechados, `condition_label`, notas
  - [x] Escalado de porciones sobre `display_quantity`
  - [x] Sin paginación ni textos fijos falsos; `mockRecipes.ts` borrado
  - [x] CI con Postgres + API + seed y verificación de tipos desactualizados
- [x] Quitar el modo admin falso (`?admin=true`, `.admin-only`, `localStorage.isAdmin`, cookie); la auth real pasa a la Fase 5 (D47)
- [x] Parte B: crear y editar recetas desde la UI (D39–D46)
  - [x] API: conversión de `display_quantity` + `display_unit` a gramos, 422 claro si no hay conversión
  - [x] API: `POST /recipes/nutrition-preview`, `status` repetido en `GET /recipes`, `id` en el resumen, `CORS_ORIGINS`
  - [x] `/admin`: lista con status y código, nueva, editar y borrar con diálogo propio
  - [x] `/admin/editar`: todos los campos, ingredientes con autocompletado y reordenables, pasos, notas
  - [x] Crear y editar ingredientes (nutrientes, densidad, conversiones) desde el editor
  - [x] Nutrición por porción en vivo, calculada por el API
  - [x] `REC-NNN` a partir del `id`; sin `confirm()`/`alert()` nativos en el código
- [ ] Imágenes propias (no hotlinks)

### Fase 3 — Ingesta con IA (local) ⬜

Todo corre en local contra Bedrock real (`AWS_PROFILE`); el despliegue es la Fase 5.

- [ ] API: `POST /ingest` (texto opcional, `source_url` opcional, hasta 5 imágenes) → propuesta, sin guardar nada
- [ ] Claude en Bedrock con la Converse API y tool use (esquema JSON derivado de Pydantic); `max_tokens`, timeout y log de tokens
- [ ] Emparejar ingredientes con el catálogo (nombre o alias, sin acentos) y calcular `quantity_g`: `matched`, `unmatched`, `unit_missing`
- [ ] Nutrientes estimados por IA para los `unmatched` (nunca crean el ingrediente solos)
- [ ] Tests con Bedrock simulado + un test real con `RUN_BEDROCK_TESTS=1` (nunca en CI)
- [ ] Web: `/admin/ingesta` (texto, capturas con vista previa, `source_url`), carga y errores
- [ ] Web: la propuesta abre `/admin/editar` precargado; líneas `unmatched`/`unit_missing` resaltadas; crear el ingrediente desde ahí (nutrientes "estimado por IA")
- [ ] Slug único (sufijos `-2`, `-3`); se guarda como `draft`
- [ ] `DELETE /ingredients/{id}` (409 con las recetas que lo usan) y botón en la UI
- [ ] Respaldo: export e import JSON idempotentes (README y tests)
- [ ] Prueba de punta a punta contra Bedrock real; tokens y costo por llamada

### Fase 4 — Meal prep ⬜

- [ ] Bloques de cocina (ej. domingo y martes/jueves, ligados al tianguis)
- [ ] Elegir 2–3 platillos por bloque, comidas por día (sin desayuno) → porciones
- [ ] Lista de compras sumada por bloque
- [ ] Mostrar duración en refri/congelador

### Fase 5 — Despliegue ⬜

- [ ] Decidir base de datos (D13): Aurora Serverless v2 o Neon
- [ ] Terraform: S3, CloudFront, API Gateway, Lambda, base de datos, Secrets Manager, Cognito, IAM
- [ ] Auth real con Cognito: conectar `login.astro`, proteger `/admin` y las escrituras del API (D47)
- [ ] CD con GitHub Actions + OIDC
- [ ] Publicar o editar una receta dispara rebuild y deploy del sitio estático (D34)
- [ ] Entornos (al menos `prod`), alarmas y presupuesto
- [ ] Subida de capturas a S3: la ingesta de la Fase 3 las reduce y las descarta, no las guarda
- [ ] Pasar el cliente de Bedrock a un rol de IAM de la Lambda (en local usa `AWS_PROFILE`)

### Después

- uBite (repo aparte) consumiendo el API
- Servidor MCP del recetario para el agente personal

## Pendientes para el futuro

- **Micronutrientes** (vitaminas y minerales): por ahora solo hay 7 nutrientes (kcal, proteína, carbohidratos, grasa, fibra, azúcares y sodio).
- **Pasos con marcadores de ingredientes** para que las cantidades escalen; hoy los pasos son texto simple.
- **`cooked_weight_g`** (peso de la olla al terminar) para porciones por peso: descartado por ahora; la nutrición se calcula por porciones.
- **Integración con las API de USDA y Open Food Facts**; hoy los valores se cargan a mano en el seed.
- **Recetas como ingrediente de otras recetas** (por ejemplo, un caldo de la categoría `basicos` dentro de una crema), con la nutrición calculada en cascada.
- **Pie de foto y temperatura interna objetivo** de la imagen (el mock los tenía; el modelo no).
- **Factor de consumo** (0 a 1) por ingrediente, para lo que se absorbe a medias, como la sal del agua de la pasta; hoy `discarded` es todo o nada.
