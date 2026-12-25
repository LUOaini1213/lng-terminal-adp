import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'e2e',
  workers: 1,
  timeout: 60_000,
  reporter: 'line',
  use: { baseURL: 'http://localhost:4318/', viewport: { width: 1280, height: 860 }, channel: process.env.CI ? undefined : 'chrome' },
  webServer: { command: 'npx vite preview --port 4318 --strictPort', url: 'http://localhost:4318/', timeout: 60_000 },
})
