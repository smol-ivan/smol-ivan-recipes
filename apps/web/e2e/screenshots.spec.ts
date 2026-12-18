import { test, type Page } from '@playwright/test';
import fs from 'fs';
import path from 'path';

// Screenshots go to screenshots/<label>/<project>/, so two runs (for example "before" and
// "after" a change) can be compared side by side. Set the label with SCREENSHOTS_LABEL.
const label = process.env.SCREENSHOTS_LABEL ?? 'latest';

const pagesToCapture = [
  { name: 'home', path: '/' },
  { name: 'login', path: '/login' },
  { name: 'admin', path: '/admin' },
  { name: 'admin-editar-nueva', path: '/admin/editar' },
  { name: 'admin-ingesta', path: '/admin/ingesta' },
];

async function capture(page: Page, projectName: string, name: string, urlPath: string) {
  const outputDir = path.join(process.cwd(), 'screenshots', label, projectName);
  fs.mkdirSync(outputDir, { recursive: true });

  await page.goto(urlPath, { waitUntil: 'networkidle' });
  // Esperar un momento breve para asegurar renderizado completo de animación/imágenes
  await page.waitForTimeout(500);

  const screenshotPath = path.join(outputDir, `${name}.png`);
  await page.screenshot({ path: screenshotPath, fullPage: true });
  console.log(`[${projectName}] Captura guardada en: ${screenshotPath}`);
}

test.describe('Capturas de pantalla del sitio', () => {
  for (const pageInfo of pagesToCapture) {
    test(`Captura de pantalla: ${pageInfo.name}`, async ({ page }, testInfo) => {
      await capture(page, testInfo.project.name, pageInfo.name, pageInfo.path);
    });
  }

  // Every recipe linked from the home page, so the list follows the data.
  test('Captura de pantalla: todas las recetas', async ({ page }, testInfo) => {
    await page.goto('/', { waitUntil: 'networkidle' });
    const hrefs = await page
      .locator('a[href^="/recetas/"]')
      .evaluateAll((links) => links.map((link) => link.getAttribute('href') ?? ''));
    const slugs = [...new Set(hrefs)]
      .map((href) => href.replace(/^\/recetas\//, '').replace(/\/$/, ''))
      .filter(Boolean);

    for (const slug of slugs) {
      await capture(page, testInfo.project.name, `receta-${slug}`, `/recetas/${slug}`);
    }
  });
});
