import { defineConfig } from 'vite';

// Demo / development server for the viewer. Assets come from dist/site (run `npm run build` first), so the
// pages load them from /anatomy/ like a website would. demo/check.html is the bare engine used by
// scripts/browser_check.mjs.
export default defineConfig({
  root: 'demo',
  publicDir: '../dist/site',
  server: { port: 5183, strictPort: true, fs: { allow: ['..'] } },
  build: { outDir: '../build/demo', emptyOutDir: true, rollupOptions: { input: { index: 'demo/index.html', embed: 'demo/embed.html', check: 'demo/check.html' } } },
});
