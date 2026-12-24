import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// Relative paths: the page also works below a folder, as on GitHub Pages.
export default defineConfig({
  base: './',
  plugins: [react()],
  test: { include: ['tests/**/*.test.{ts,tsx}'], environment: 'jsdom', maxWorkers: 1 },
})
