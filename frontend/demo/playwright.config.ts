import { defineConfig } from '@playwright/test'

/**
 * Records the product demo (docs/DEMO_SCRIPT.md) as a 1440×900 video:
 *   DEMO_BASE_URL=http://localhost:8000 npm run demo:record
 * Needs a running server with the model key and the demo companies indexed. Not part of `npm run e2e`.
 */
export default defineConfig({
  testDir: '.',
  testMatch: 'record.spec.ts',
  outputDir: './output',
  timeout: 10 * 60_000,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: process.env.DEMO_BASE_URL ?? 'http://localhost:8000',
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
    colorScheme: (process.env.DEMO_THEME as 'dark' | 'light' | undefined) ?? 'dark',
    video: { mode: 'on', size: { width: 1440, height: 900 } },
    launchOptions: { slowMo: 60 },
  },
})
