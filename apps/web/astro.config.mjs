// @ts-check
import { defineConfig, envField } from 'astro/config';
import preact from '@astrojs/preact';
import tailwindcss from '@tailwindcss/vite';

// https://astro.build/config
export default defineConfig({
  // Preact runs the client-side islands of the admin pages (/admin); public pages ship no
  // framework code.
  integrations: [preact()],
  env: {
    schema: {
      // Base URL of the recipes API. The static build fetches every published recipe from it.
      API_URL: envField.string({ context: 'server', access: 'public', url: true }),
      // Base URL of the API as the browser reaches it, for the admin pages: an absolute URL
      // (locally, the same as API_URL) or a path on the site's own origin (`/api` behind
      // CloudFront in production). Not `url: true`, which would reject a path.
      PUBLIC_API_URL: envField.string({ context: 'client', access: 'public' }),
      // Cognito sign-in of the admin pages (Terraform outputs; not secrets: the web client is
      // public). Leave the three out to work without sign-in against an API with
      // AUTH_ENABLED=false (local development). CI requires them for the production build.
      // Managed login domain, without https:// (<prefix>.auth.<region>.amazoncognito.com).
      PUBLIC_COGNITO_DOMAIN: envField.string({
        context: 'client',
        access: 'public',
        optional: true,
      }),
      PUBLIC_COGNITO_CLIENT_ID: envField.string({
        context: 'client',
        access: 'public',
        optional: true,
      }),
      // https://cognito-idp.<region>.amazonaws.com/<user pool id>
      PUBLIC_COGNITO_ISSUER: envField.string({
        context: 'client',
        access: 'public',
        optional: true,
        url: true,
      }),
    },
  },
  vite: {
    plugins: [tailwindcss()],
  },
});
