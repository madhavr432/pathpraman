import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import path from 'node:path';
const root = fileURLToPath(new URL('.', import.meta.url));
const proxy = { '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true }, '/health': { target: 'http://127.0.0.1:8000', changeOrigin: true } };
export default defineConfig({
  plugins: [react(), tailwindcss(), {
    name: 'copy-local-assets', apply: 'build',
    closeBundle() { fs.cpSync(path.join(root,'src/assets'), path.join(root,'dist/src/assets'), {recursive:true}); }
  }],
  resolve: { alias: { '@': root } },
  server: { host: '127.0.0.1', port: 5173, proxy },
  preview: { host: '127.0.0.1', proxy }
});
