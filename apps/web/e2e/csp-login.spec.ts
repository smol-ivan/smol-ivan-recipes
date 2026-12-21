import { expect, test, type Page, type Route } from '@playwright/test';
import fs from 'fs';
import path from 'path';

/*
 * The sign-in flow of the admin pages under the site's real Content-Security-Policy, the one
 * CloudFront sends (infra/csp.json). Cognito is mocked: its authorize, token, revoke and logout
 * endpoints answer from page.route, and the API under /api too. The browser still enforces the
 * CSP before any request leaves the page, so a blocked request shows up as a violation.
 *
 * It needs a build made for it, served on PLAYWRIGHT_BASE_URL (steps in the README, "Checking
 * the CSP of the sign-in"):
 *
 *   PUBLIC_API_URL=/api PUBLIC_COGNITO_DOMAIN=$E2E_COGNITO_DOMAIN \
 *   PUBLIC_COGNITO_CLIENT_ID=e2e-client PUBLIC_COGNITO_ISSUER=$E2E_ISSUER pnpm build
 *
 * Skipped unless E2E_COGNITO_DOMAIN is set.
 */

const cognitoDomain = process.env.E2E_COGNITO_DOMAIN ?? '';
const issuer =
  process.env.E2E_ISSUER ?? 'https://cognito-idp.us-west-2.amazonaws.com/us-west-2_E2eTest1';
const clientId = 'e2e-client';
const email = 'owner@example.com';

test.skip(!cognitoDomain, 'Set E2E_COGNITO_DOMAIN and serve a build made for it (see above).');

const repoDir = path.resolve(process.cwd(), '..', '..');
const directives: string[] = JSON.parse(
  fs.readFileSync(path.join(repoDir, 'infra', 'csp.json'), 'utf8'),
).directives;

function policy(domain: string): string {
  return directives.map((d) => d.replaceAll('{{COGNITO_DOMAIN}}', domain)).join('; ');
}

function base64url(value: object): string {
  return Buffer.from(JSON.stringify(value)).toString('base64url');
}

/** An unsigned JWT: the browser only decodes tokens, the API is the one that verifies them. */
function fakeJwt(claims: object): string {
  return `${base64url({ alg: 'RS256', kid: 'e2e' })}.${base64url(claims)}.c2ln`;
}

function tokens(refreshToken = 'e2e-refresh-token') {
  const now = Math.floor(Date.now() / 1000);
  const common = { sub: 'owner-sub', iss: issuer, iat: now, exp: now + 3600 };
  return {
    access_token: fakeJwt({ ...common, client_id: clientId, token_use: 'access' }),
    id_token: fakeJwt({ ...common, aud: clientId, token_use: 'id', email }),
    refresh_token: refreshToken,
    token_type: 'Bearer',
    expires_in: 3600,
  };
}

interface Flow {
  violations: string[];
  tokenGrants: string[];
  apiAuthorization: (string | undefined)[];
}

/**
 * Serve the site with `csp`, mock Cognito and the API, and record CSP violations. The first
 * `rejectFirst` API calls answer 401 (an expired token).
 */
async function prepare(page: Page, csp: string, { rejectFirst = 0 } = {}): Promise<Flow> {
  const flow: Flow = { violations: [], tokenGrants: [], apiAuthorization: [] };
  const site = new URL(test.info().project.use.baseURL ?? 'http://localhost:4321').origin;

  await page.exposeFunction('reportCspViolation', (text: string) => flow.violations.push(text));
  await page.addInitScript(() => {
    document.addEventListener('securitypolicyviolation', (event) => {
      const report = (window as unknown as { reportCspViolation: (t: string) => void })
        .reportCspViolation;
      void report(`${event.violatedDirective} blocked ${event.blockedURI}`);
    });
  });
  page.on('console', (message) => {
    if (/Content Security Policy/i.test(message.text())) flow.violations.push(message.text());
  });

  // The site, with the CloudFront header.
  await page.route(`${site}/**`, async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      headers: { ...response.headers(), 'content-security-policy': csp },
    });
  });

  // The API (same origin, /api): the admin home only lists recipes.
  let rejected = 0;
  await page.route(`${site}/api/**`, async (route) => {
    flow.apiAuthorization.push(route.request().headers()['authorization']);
    if (rejected < rejectFirst) {
      rejected += 1;
      await route.fulfill({ status: 401, json: { message: 'Unauthorized' } });
      return;
    }
    await route.fulfill({ json: [] });
  });

  // Cognito's managed login: signing in is instant, back to the callback with a code.
  await page.route(`https://${cognitoDomain}/oauth2/authorize**`, async (route) => {
    const authorize = new URL(route.request().url());
    expect(authorize.searchParams.get('code_challenge_method')).toBe('S256');
    expect(authorize.searchParams.get('client_id')).toBe(clientId);
    const back = new URL(authorize.searchParams.get('redirect_uri')!);
    back.searchParams.set('code', 'e2e-code');
    back.searchParams.set('state', authorize.searchParams.get('state')!);
    await route.fulfill(redirectPage(back.toString()));
  });
  await page.route(`https://${cognitoDomain}/oauth2/token`, async (route) => {
    const body = new URLSearchParams(route.request().postData() ?? '');
    flow.tokenGrants.push(body.get('grant_type') ?? '');
    if (body.get('grant_type') === 'authorization_code') {
      expect(body.get('code_verifier')).toBeTruthy();
    }
    // With rotation, a refresh answers a new refresh token too.
    const rotated = body.get('grant_type') === 'refresh_token' ? 'e2e-refresh-token-2' : undefined;
    await cors(route, { json: tokens(rotated) });
  });
  await page.route(`https://${cognitoDomain}/oauth2/revoke`, (route) => cors(route, { body: '' }));
  await page.route(`https://${cognitoDomain}/logout**`, async (route) => {
    const logout = new URL(route.request().url());
    await route.fulfill(redirectPage(logout.searchParams.get('logout_uri')!));
  });
  return flow;
}

/**
 * A Cognito page that sends the browser on to `url`. Not a 302: Playwright does not route the
 * request that follows a fulfilled redirect, so the next page would miss the CSP header.
 */
function redirectPage(url: string) {
  const target = url.replaceAll('&', '&amp;').replaceAll('"', '&quot;');
  return {
    contentType: 'text/html',
    body: `<!doctype html><meta http-equiv="refresh" content="0;url=${target}">`,
  };
}

/** Cognito's token and revoke endpoints allow cross-origin calls from the browser. */
async function cors(route: Route, answer: { json?: object; body?: string }) {
  const headers = {
    'access-control-allow-origin': '*',
    'access-control-allow-headers': '*',
    'access-control-allow-methods': 'POST, OPTIONS',
  };
  if (route.request().method() === 'OPTIONS') {
    await route.fulfill({ status: 204, headers });
  } else {
    await route.fulfill({ status: 200, headers, ...answer });
  }
}

test('signing in, using the admin and signing out break no CSP rule', async ({ page }) => {
  const flow = await prepare(page, policy(cognitoDomain));

  // No session: off to Cognito and back to the page where it started.
  await page.goto('/admin/ingesta');
  await expect(page).toHaveURL(/\/admin\/ingesta$/);
  await expect(page.getByText(email)).toBeVisible();
  expect(flow.tokenGrants).toEqual(['authorization_code']);

  // The admin client sends the access token.
  await page.goto('/admin');
  await expect(page.locator('main')).toBeVisible();
  await expect.poll(() => flow.apiAuthorization.length).toBeGreaterThan(0);
  expect(flow.apiAuthorization.every((value) => value?.startsWith('Bearer '))).toBe(true);

  await page.getByRole('button', { name: 'Cerrar sesión' }).click();
  await expect(page).toHaveURL(/\/$/);
  expect(await page.evaluate(() => sessionStorage.length)).toBe(0);

  expect(flow.violations).toEqual([]);
});

test('a 401 from the API refreshes the token once and retries', async ({ page }) => {
  const flow = await prepare(page, policy(cognitoDomain), { rejectFirst: 1 });

  await page.goto('/admin');
  await expect(page.getByText(email)).toBeVisible();
  await expect.poll(() => flow.tokenGrants).toEqual(['authorization_code', 'refresh_token']);
  await expect.poll(() => flow.apiAuthorization.length).toBeGreaterThanOrEqual(2);
  // The rotated refresh token replaces the old one in sessionStorage.
  const stored = await page.evaluate(() => Object.values(sessionStorage).join('\n'));
  expect(stored).toContain('e2e-refresh-token-2');
  expect(stored).not.toContain('"e2e-refresh-token"');
  expect(flow.violations).toEqual([]);
});

test('the check works: without Cognito in connect-src the token request is blocked', async ({
  page,
}) => {
  const flow = await prepare(page, policy('not-cognito.example.com'));

  await page.goto('/admin');
  await expect(page.getByText('No se pudo completar el inicio de sesión')).toBeVisible();
  expect(flow.violations.join('\n')).toContain(cognitoDomain);
});
