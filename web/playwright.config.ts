/**
 * End-to-end tests against a running Studio server (task_0002 acceptance 6–7).
 *
 * BIA_URL        Studio origin, default http://127.0.0.1:8765 (`run.bat` / `bia serve`).
 * BIA_E2E_REF    image reference to open, default idr:6001240.
 * BIA_E2E_RUN    optional run ID of that image; without it the newest successful
 *                run is shown, or the test starts a segmentation itself.
 * BIA_E2E_OUTPUT Playwright output directory, default test-results.
 * BIA_E2E_CHANNEL optional installed browser channel (`chrome`, `msedge`); without it
 *                Playwright's own Chromium build is used.
 * BIA_E2E_SHOWCASE=1 runs only with e2e/showcase.spec.ts in scope (README media, see
 *                scripts/make_showcase_media.py); every other run ignores that file.
 *
 * Install Playwright's Chromium once with `pnpm exec playwright install chromium`,
 * or set BIA_E2E_CHANNEL to run against an installed Chrome or Edge.
 */

import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  // README media (scripts/make_showcase_media.py), never part of the acceptance run.
  testIgnore: process.env.BIA_E2E_SHOWCASE === '1' ? [] : ['**/showcase.spec.ts'],
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 240_000,
  expect: { timeout: 30_000 },
  reporter: [['list']],
  outputDir: process.env.BIA_E2E_OUTPUT ?? 'test-results',
  use: {
    baseURL: process.env.BIA_URL ?? 'http://127.0.0.1:8765',
    viewport: { width: 1920, height: 1080 },
    deviceScaleFactor: 1,
    locale: 'en-US',
    timezoneId: 'UTC',
    colorScheme: 'dark',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1920, height: 1080 },
        deviceScaleFactor: 1,
        ...(process.env.BIA_E2E_CHANNEL ? { channel: process.env.BIA_E2E_CHANNEL } : {}),
      },
    },
  ],
});
