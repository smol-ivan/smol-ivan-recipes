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

| #   | Decisión                                                                                                                                   | Motivo                                                                                            |
| --- | ------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------- |
| D1  | Recetario y uBite son repos separados                                                                                                      | Cada app tiene su dominio y su ciclo de vida                                                      |
| D2  | Este repo es un monorepo: `apps/web` (Astro) + `services/api` (FastAPI)                                                                    | El frontend y el API se despliegan por separado                                                   |
| D3  | Postgres es la fuente de verdad de las recetas. uBite **no** lee esta base de datos directo; usa el API                                    | Contrato estable; cada servicio es dueño de sus datos                                             |
| D4  | Ingredientes como entidades: `Ingredient` (nutrientes por 100 g) + `RecipeIngredient` (`quantity_g` canónico + unidad de despliegue)       | Permite calcular macros por porción, escalar y armar listas de compra                             |
| D5  | Tabla de conversión: peso por unidad (ej. diente de ajo) y densidad (ml → g)                                                               | Muchas recetas usan unidades no métricas                                                          |
| D6  | Nutrientes: USDA FoodData Central (ingredientes sueltos) + Open Food Facts (productos empaquetados)                                        | Cubren distintos tipos de alimento                                                                |
| D7  | Nutrición de la receta se **calcula** a partir de ingredientes, no se captura a mano                                                       | Una sola fuente de verdad                                                                         |
| D8  | Código, API y docs en inglés; UI en español                                                                                                | Portafolio público                                                                                |
| D9  | Nube: AWS, todo con Terraform; CI/CD con GitHub Actions (OIDC, sin llaves guardadas)                                                       | Alineado con lo que estoy aprendiendo                                                             |
| D10 | La ingesta con IA **nunca guarda sola**: genera un borrador, yo lo reviso y guardo                                                         | Control de calidad de los datos                                                                   |
| D11 | Las 6 recetas del mock se quedan como datos semilla / de prueba                                                                            | Son reales (quizá salvo la de salmón)                                                             |
| D12 | API en Lambda (FastAPI + Mangum), no una instancia siempre encendida                                                                       | Uso personal y esporádico: casi sin costo                                                         |
| D13 | Base de datos serverless, por decidir entre **Aurora Serverless v2** (escala a cero) y **Neon** (capa gratuita). RDS fijo queda descartado | RDS fijo es un costo mensual constante; ver sección "Base de datos"                               |
| D14 | Tailwind v4 sigue cargando `tailwind.config.mjs` (sintaxis v3) vía `@config` en `global.css`; no se migra a `@theme` por ahora             | Verificado: los tokens del tema se generan en el CSS del build. Migrar no aporta nada visible hoy |
| D15 | ESLint, Prettier y lefthook viven en la raíz del monorepo; `services/api` (Python) no entra al workspace de pnpm                           | Un solo config para todo el código JS; Python tendrá sus propias herramientas (`uv`, ruff)        |
| D16 | El `postinstall` de lefthook está bloqueado en `allowBuilds`; los hooks se instalan con el script `prepare` de la raíz                     | pnpm 12 falla si hay build scripts sin aprobar; así no se ejecuta código de terceros al instalar  |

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

### Fase 1 — Backend y modelo de datos ⬜

- [ ] `services/api`: FastAPI async + SQLAlchemy 2 + Alembic, gestionado con `uv`
- [ ] Docker Compose con Postgres
- [ ] Modelo: `Ingredient`, `UnitConversion`, `Recipe`, `RecipeIngredient`, `Step`, etiquetas, `role` (complete/protein/base/side/sauce), `fridge_days`, `freezer_days`
- [ ] Cálculo de nutrición por receta y por porción
- [ ] Seed con las 6 recetas del mock (ingredientes en gramos)
- [ ] Endpoints CRUD de recetas e ingredientes, OpenAPI documentado
- [ ] Tests (pytest) + CI para el API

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
