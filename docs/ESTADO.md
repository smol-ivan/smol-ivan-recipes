# Estado actual del repositorio — smol-ivan-recipes

> Reporte generado el 2026-12-17 (rama `main`, commit `f75b57f`). Solo lectura: no se modificó código. Se ejecutaron `pnpm install --frozen-lockfile`, `pnpm astro check` y `pnpm build` (artefactos ignorados por git).

## 1. Resumen

Es un **prototipo de frontend estático** en Astro con datos _mock_ hardcodeados. Hoy:

- Muestra una portada con grilla de 6 recetas, filtro por categoría (en cliente), y una página de detalle por receta (ingredientes, pasos, nutrición, notas).
- Escala cantidades de ingredientes con un multiplicador de porciones (JS en cliente).
- Tiene pantallas de **login** y **"Nueva receta"** que son **maquetas sin backend**: el login no autentica y la "ingesta con IA" es un `setTimeout` de 700 ms.

No hay base de datos, API, backend, persistencia, CI/CD, Docker ni IaC. Avance: **diseño/UI ~avanzado; producto funcional ~0 %**. Solo hay 5 commits y el mensaje de uno es "i donw remember what i was doin".

## 2. Stack

| Capa           | Tecnología                                                   | Versión (`package.json` / lockfile)          |
| -------------- | ------------------------------------------------------------ | -------------------------------------------- |
| Framework      | Astro (modo `static`, sin adapter)                           | `^7.3.3`                                     |
| Estilos        | Tailwind CSS v4 vía `@tailwindcss/vite`                      | `^4.3.3`                                     |
| Lenguaje       | TypeScript (`astro/tsconfigs/strict`)                        | `^5.9.3`                                     |
| Type-check     | `@astrojs/check`                                             | `^0.9.10`                                    |
| E2E / capturas | `@playwright/test`                                           | `^1.64.0`                                    |
| Runtime        | Node                                                         | `>=22.12.0` (engines); flake usa `nodejs_24` |
| Gestor         | pnpm 12.x (`pnpm-lock.yaml`, `pnpm-workspace.yaml`)          | —                                            |
| Entorno        | Nix flake + direnv (`flake.nix`, `.envrc`)                   | nixos-unstable                               |
| Fuentes/iconos | Google Fonts (Geist, Space Mono) y Material Symbols, por CDN | —                                            |

Base de datos: **ninguna**. Dependencias de runtime: solo Astro y Tailwind.

## 3. Estructura

| Ruta                                              | Qué hace                                                                                                                                          |
| ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| `astro.config.mjs`                                | Config mínima: plugin Tailwind en Vite. Sin `output`/adapter/`site`.                                                                              |
| `tailwind.config.mjs`                             | Tema de diseño (colores tipo Material, tipografías, spacing). Con Tailwind v4 conviene verificar que se esté cargando (ver §7).                   |
| `src/types/recipe.ts`                             | Interfaces TS del modelo `Recipe` y derivados.                                                                                                    |
| `src/data/mockRecipes.ts`                         | 6 recetas hardcodeadas + `getRecipeWithMeta(slug)` (código, tiempo total, %VDR, % macros, prev/next).                                             |
| `src/pages/index.astro`                           | Portada: grilla de recetas, tabs de categoría, paginación decorativa.                                                                             |
| `src/pages/recetas/[slug].astro`                  | Detalle de receta (`getStaticPaths` desde el mock) + JS de escalado y checklist.                                                                  |
| `src/pages/recetas/nueva.astro`                   | Maqueta de ingesta "con IA" (texto/captura). No llama a ningún modelo.                                                                            |
| `src/pages/login.astro`                           | Maqueta de login.                                                                                                                                 |
| `src/pages/admin/index.astro`                     | Redirige a `/?admin=true`.                                                                                                                        |
| `src/layouts/Layout.astro`, `PublicLayout.astro`  | Layouts. `PublicLayout` además implementa el "modo admin" en cliente.                                                                             |
| `src/components/`                                 | `Navbar`, `RecipeCard`, `CategoryTabs`, `RecipeIngredients`, `RecipeSteps`, `RecipeNutrition`, `ChefNotes`. `Welcome.astro` es resto del starter. |
| `src/styles/global.css`                           | Estilos globales / reglas `.admin-only`.                                                                                                          |
| `e2e/screenshots.spec.ts`, `playwright.config.ts` | Script de capturas de pantalla (desktop y móvil) de 5 páginas. **No son tests de aserción.**                                                      |
| `flake.nix`, `flake.lock`, `.envrc`               | Entorno de desarrollo reproducible (Node 24 + pnpm).                                                                                              |
| `AGENTS.md` (`CLAUDE.md` es symlink)              | Instrucciones para el agente (dev server en background, enlaces a docs de Astro).                                                                 |
| `README.md`                                       | **Sigue siendo el del starter de Astro** (ver §6).                                                                                                |

## 4. Modelo de datos

Definido solo como tipos TypeScript en `src/types/recipe.ts`; los datos viven en un arreglo en memoria (`src/data/mockRecipes.ts`). No hay tablas, migraciones ni validación en runtime (ni Zod ni content collections: `src/content/` no existe).

```ts
Recipe {
  title, slug, category, role?: 'complete'|'protein'|'base'|'side'|'sauce',
  description, tags: string[], servings: number,
  time: { prep_min, cook_min },
  nutrition: { kcal, protein_g, carbs_g, fat_g },   // POR RECETA, un solo bloque
  image: { src, caption?, target_internal_temp_c? },
  ingredient_groups: { group: string, items: IngredientItem[] }[],
  steps: { order, stage_label?, condition_label?, instruction }[],
  tips?: string[],
  extras?: { type, related_to, content, added_at }[]
}
IngredientItem { name: string; amount: number; unit: string; note?: string }
```

### ¿Ingredientes: texto libre o entidades?

**Semi-estructurados, pero NO son entidades.** Cada ingrediente es un objeto embebido con `name` (texto libre), `amount` numérico y `unit` como string libre. Problemas concretos frente a tu objetivo (tracker de calorías + API + MCP):

- **No hay entidad `Ingredient`** (sin `id`, sin catálogo reutilizable): el mismo ingrediente se repite como texto en cada receta, con nombres descriptivos largos (p. ej. `'Salsa de soya oscura fermentada (Shoyu)'`).
- **Unidades no normalizadas.** En el mock, 37 ítems: 14 `g`, 11 `ml`, y el resto `unidades`, `tallos`, `diente`, `rodajas`, `piezas`, `cubos`, `cabeza`. Hay incluso un `'unidades (400g)'` donde el gramaje va embebido en el texto de la unidad (`src/data/mockRecipes.ts`, salmón). No existe un campo de gramos canónico por ítem.
- **Sin nutrientes por 100 g.** La nutrición es un único bloque por receta (`kcal`, 3 macros), escrito a mano; no se deriva de los ingredientes.
- `ml` no se puede convertir a g sin densidad; `diente`/`tallos` tampoco sin peso por unidad.
- Los ingredientes de un grupo se duplican como texto dentro de los pasos (p. ej. "los 45 ml de salsa de soya"), así que cambiar cantidades no actualiza las instrucciones.

## 5. Funcionalidades

**Funciona (verificado por build y lectura de código):**

- `pnpm build` genera 10 páginas estáticas sin errores (≈0.5 s).
- Listado, detalle por slug, navegación prev/next, cálculo de %VDR (sobre 2000 kcal fijas) y % de macros.
- Escalado de cantidades y checklist de ingredientes (JS en cliente, `[slug].astro`).
- Filtro por categoría en cliente (`CategoryTabs.astro`).

**A medias / maqueta:**

- **Login** (`login.astro`): cualquier texto no vacío "autentica"; solo escribe `localStorage.isAdmin` y la cookie `admin=true`.
- **Modo admin** (`PublicLayout.astro`): se activa con `?admin=true` en la URL, sin ninguna comprobación. Solo muestra/oculta elementos con CSS (`.admin-only`). **No es seguridad.**
- **Nueva receta** (`nueva.astro`): el botón "Procesar con IA" es un `setTimeout`; la vista previa siempre muestra `mockRecipes[0]`; "Guardar" hace `alert()` y redirige, sin guardar nada. La pestaña "Subir captura" no hace nada con archivos.
- **Paginación** de la portada es decorativa ("Página 01 de 04 — Mostrando 6 de 24 recetas" está hardcodeado). Etiquetas como "Invierno 2025", "Vol. 04" y "Parser V2.4 · NLP culinario" también son texto fijo.
- Botón de editar en `RecipeCard` (admin) sin destino real.
- Escalado: `calculated.toFixed(1)` aplica a cualquier unidad (p. ej. "0.5 diente"); no ajusta los pasos ni la nutrición.

**Roto / sin probar:**

- Los tests de Playwright **no se ejecutaron** (requieren navegadores instalados y levantar el dev server; no se hizo para no ensuciar el entorno). No hay constancia de que hayan corrido en CI.
- `/admin` es una redirección con `meta refresh` de 2 s en el build estático (`dist/admin/index.html`), no un 302 real.
- Las imágenes de receta (6) apuntan a URLs `lh3.googleusercontent.com/aida-public/...` externas, tomadas de un prototipo generado; pueden caducar o romperse.
- `pnpm astro check`: **6 errores de tipos** (ver §7).

## 6. Infraestructura y DevOps

| Elemento                              | Estado                                                                                                                                                                                         |
| ------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Entorno de dev reproducible           | ✅ `flake.nix` + `.envrc` (Node 24, pnpm).                                                                                                                                                     |
| Dockerfile / compose                  | ❌ No existe.                                                                                                                                                                                  |
| CI/CD (`.github/workflows`)           | ❌ No existe.                                                                                                                                                                                  |
| IaC (Terraform, etc.)                 | ❌ No existe.                                                                                                                                                                                  |
| Despliegue                            | ❌ Ninguno definido. `astro.config.mjs` no tiene `site` ni adapter; hoy solo produce `dist/` estático. Un backend/API (necesario para tracker y MCP) requeriría salir de lo estático.          |
| Variables de entorno                  | Ninguna usada en el código. `.gitignore` ya excluye `.env`/`.env.production`; no hay `.env.example`.                                                                                           |
| README                                | ❌ Es el del starter de Astro sin modificar; no describe el proyecto.                                                                                                                          |
| Docs / ADRs / roadmap                 | ❌ No hay (este es el primer archivo en `docs/`).                                                                                                                                              |
| Lockfile / supply chain               | ✅ `pnpm-lock.yaml`; ⚠️ `pnpm-workspace.yaml` permite scripts de build de `esbuild` y `sharp` (el `package.json` solo declara `esbuild` en `allowScripts`; `sharp` no es dependencia directa). |
| Observabilidad, healthchecks, backups | ❌ N/A por ahora.                                                                                                                                                                              |

## 7. Calidad

- **Tests:** no hay unitarios ni de integración. `e2e/screenshots.spec.ts` solo captura imágenes (5 páginas × desktop/móvil) y no tiene aserciones. Cobertura efectiva: **~0 %**. No hay script `test` en `package.json`.
- **Type-check:** `pnpm astro check` → 6 errores, todos en `playwright.config.ts` y `e2e/screenshots.spec.ts`: faltan `@types/node` (`process`, `fs`, `path`). El código de `src/` pasa sin errores ni warnings.
- **Linters/formatters:** ninguno (sin ESLint, Prettier ni hooks de pre-commit).
- **Deuda técnica / código muerto:**
  - `src/components/Welcome.astro` (210 líneas), `src/assets/astro.svg`, `src/assets/background.svg`: restos del starter, sin uso aparente en `src/pages`.
  - `src/layouts/Layout.astro` (starter) convive con `PublicLayout.astro`; `login.astro` repite `<head>` completo en vez de usar un layout.
  - `package.json` con `"name": ""`.
  - 3 `TODO` que apuntan a migrar a Content Collections (`index.astro`, `[slug].astro`, `mockRecipes.ts`); la colección no existe.
  - Cabeceras de "marca" duplicadas y textos hardcodeados (año, volumen, conteo 24).
  - `tailwind.config.mjs` (113 líneas) es sintaxis de Tailwind v3; Tailwind v4 solo lo carga si se declara con `@config` en el CSS. **No lo verifiqué**: conviene confirmar que los tokens (`bg-primary`, `text-headline-xl`, etc.) vengan de `global.css` o de este archivo.
  - Textos con `alert()`/`confirm()` nativos.
  - Mensaje de commit poco informativo (`1cc73f4`); no hay convención de commits consistente.
  - Accesibilidad: login con `select-none` en todo el body; no se auditó el resto.

## 8. Partes con IA

**No hay ninguna integración real.** Solo hay _texto de interfaz_ que promete IA: "Ingesta y normalización automatizada de recetas culinarias con IA" (`nueva.astro`, meta description), "PARSER V2.4 · NLP CULINARIO" y el botón "PROCESAR CON IA", que ejecuta un `setTimeout` de 700 ms. No hay SDK, claves, endpoints, prompts ni dependencias de modelos. Tampoco hay servidor donde alojar esa llamada (el sitio es estático).

## 9. Riesgos y decisiones a revisar antes de seguir

1. **Modelo de ingredientes (el mayor).** Pasar a entidades: `Ingredient` (id, nombre, nutrientes por 100 g) + `RecipeIngredient` (ingredient_id, `quantity_g`, unidad original opcional, nota, grupo). Hoy el tipo actual no sirve para el tracker ni para el MCP (§4). Afecta tipos, mock, componentes y escalado.
2. **Nutrición derivada vs. escrita a mano.** Con ingredientes estructurados, la nutrición debería calcularse; el bloque `nutrition` actual quedaría como valor derivado o de validación.
3. **Static vs. servidor.** API para el tracker y MCP implican backend/DB y un modo de salida distinto (SSR con adapter o un servicio aparte). Decide si el API vive dentro de Astro o es un servicio separado; condiciona despliegue e IaC.
4. **Fuente de verdad:** Content Collections (archivos Markdown/JSON en git) vs. base de datos. Los TODOs asumen colecciones; con API y edición desde la UI, eso se complica (¿commits automáticos?).
5. **Autenticación falsa.** El "modo admin" es client-side y trivialmente falsificable (`?admin=true`). Si se despliega público tal cual, cualquiera ve los controles de admin; cuando exista un backend, esto debe ser auth real del lado servidor.
6. **Portafolio público:** README de plantilla, sin docs ni CI, y 6 imágenes hotlinked de un origen externo; da mala primera impresión y puede romperse.
7. **Idioma:** UI en español, nombres de campos en inglés (`prep_min`, `ingredient_groups`). Decide la convención del API antes de congelar el esquema.
8. **Derechos de imagen/fuentes** externas (Google Fonts y Material Symbols por CDN, imágenes `aida-public`) y privacidad si se quieren auto-hospedar.
9. **Sin tests** antes de refactorizar el modelo: no hay red de seguridad.

## 10. Preguntas abiertas

1. ¿El recetario será público, privado o ambos? ¿Cuántos usuarios (solo tú)? Define el alcance de auth.
2. ¿Dónde piensas desplegar (VPS, Kubernetes, nube concreta: AWS/GCP/Azure/Hetzner)? ¿Qué quieres demostrar en IaC (Terraform, Nix, Ansible…)?
3. ¿Mantendrás Astro para el frontend y pondrás el API en otro servicio/lenguaje, o prefieres todo en Astro (SSR)?
4. ¿Qué base de datos prefieres (SQLite, Postgres…)? ¿Y de dónde saldrán los nutrientes por 100 g (USDA/FoodData Central, tablas mexicanas, etiquetas)?
5. ¿Las recetas actuales son reales o solo datos de demostración para el diseño? ¿De dónde vienen las imágenes (prototipo generado por herramienta de diseño)?
6. ¿Qué hacer con ingredientes sin peso directo (`diente`, `tallos`, `rodajas`)? ¿Se mantiene una tabla de peso por unidad?
7. ¿La ingesta con IA debe aceptar texto e imagen? ¿Qué modelo/proveedor, y con revisión humana antes de guardar?
8. ¿Qué convención de idioma quieres para esquema/API/docs (español, inglés o bilingüe)? ¿Los docs del portafolio deben ser en inglés?
9. ¿Está bien limpiar los restos del starter (`Welcome.astro`, `Layout.astro`, assets) cuando toque?
10. ¿Los tests de Playwright de capturas se mantienen como herramienta de documentación (capturas para el README) o se convertirán en tests reales?
11. ¿Cuál es la historia del commit `1cc73f4` ("i donw remember what i was doin")? Concentra casi todo el código; ¿hay trabajo previo en otra rama/repositorio (`origin/main` se fusionó en `f75b57f`)?
