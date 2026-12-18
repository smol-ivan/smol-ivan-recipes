// @ts-check
import { defineConfig, envField } from 'astro/config';
import tailwindcss from '@tailwindcss/vite';

// https://astro.build/config
export default defineConfig({
  env: {
    schema: {
      // Base URL of the recipes API. The static build fetches every published recipe from it.
      API_URL: envField.string({ context: 'server', access: 'public', url: true }),
    },
  },
  vite: {
    plugins: [tailwindcss()],
  },
});
