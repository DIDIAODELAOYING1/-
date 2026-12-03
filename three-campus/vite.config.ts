import { defineConfig } from 'vite'

export default defineConfig({
  base: './',
  server: { port: 8782, strictPort: true },
  preview: { port: 8782, strictPort: true },
})
