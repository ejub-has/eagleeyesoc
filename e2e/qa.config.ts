import { defineConfig, devices } from '@playwright/test'

// Specs the eagle-eye-qa agent writes for one run (e2e/qa/, not committed; CI does not run them).
// QA_WORKERS comes from `bash qa/resources.sh tier` (PW_WORKERS): 1 on a 2-core/8 GB codespace.
export default defineConfig({
  testDir: './qa',
  workers: Number(process.env.QA_WORKERS ?? 1),
  retries: 0,
  outputDir: 'test-results/qa',
  reporter: [['list'], ['json', { outputFile: 'test-results/qa-results.json' }]],
  use: {
    baseURL: process.env.BASE_URL ?? 'http://localhost:8080',
    ignoreHTTPSErrors: true,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'off',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
