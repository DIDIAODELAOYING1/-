import { defineConfig } from 'vite'

export default defineConfig(({ mode }) => ({
  base: './',
  ...(mode === 'public-deploy' ? { publicDir: false } : {}),
  server: { port: 8782, strictPort: true },
  preview: { port: 8782, strictPort: true },
}))
