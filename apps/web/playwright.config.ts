import { defineConfig, devices } from '@playwright/test';

// Where the site is served. Point it at `astro preview` (port 4321 too) to capture the build.
const baseURL = process.env.PLAYWRIGHT_BASE_URL ?? 'http://localhost:4321';

export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  workers: process.env.CI ? 1 : undefined,
  reporter: 'list',
  use: {
    baseURL,
    trace: 'on-first-retry',
  },
  projects: [
    {
      name: 'desktop',
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1440, height: 900 },
      },
    },
    {
      name: 'mobile',
      use: {
        ...devices['iPhone 13'],
      },
    },
  ],
  // Reuses a server already running on baseURL; otherwise starts the dev server. The Docker
  // image (scripts/playwright-docker.sh) has no pnpm, so call Astro's binary directly.
  webServer: {
    command: process.env.PLAYWRIGHT_DOCKER ? 'node_modules/.bin/astro dev' : 'pnpm dev',
    url: baseURL,
    reuseExistingServer: true,
    timeout: 120 * 1000,
  },
});
