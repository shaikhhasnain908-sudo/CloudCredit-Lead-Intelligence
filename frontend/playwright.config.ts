import { defineConfig, devices } from "@playwright/test";

// Clear host HTTP proxy variables so localhost:3000 and 127.0.0.1:8000 bypass proxy checks
for (const proxyVar of [
  "HTTP_PROXY",
  "HTTPS_PROXY",
  "http_proxy",
  "https_proxy",
  "ALL_PROXY",
  "all_proxy",
]) {
  delete process.env[proxyVar];
}
process.env.NO_PROXY = "127.0.0.1,localhost";

const BASE_URL = process.env.PLAYWRIGHT_BASE_URL || "http://localhost:3000";

export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 120_000,
  expect: {
    timeout: 15_000,
    toHaveScreenshot: {
      maxDiffPixelRatio: 0.04,
      animations: "disabled",
    },
  },
  snapshotPathTemplate: "{testDir}/__screenshots__/{testFilePath}/{projectName}-{arg}{ext}",
  reporter: [
    ["list"],
    ["json", { outputFile: "test-results/device-qa-results.json" }],
    ["html", { open: "never", outputFolder: "playwright-report" }],
  ],
  use: {
    baseURL: BASE_URL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    acceptDownloads: true,
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
  },
  webServer: {
    command: "npm run start -- --port 3000",
    url: BASE_URL,
    reuseExistingServer: true,
    timeout: 120_000,
  },
  projects: [
    {
      name: "desktop-chrome-1920x1080",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1920, height: 1080 },
      },
    },
    {
      name: "windows-laptop-1366x768",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1366, height: 768 },
      },
    },
    {
      name: "desktop-firefox",
      use: {
        ...devices["Desktop Firefox"],
        viewport: { width: 1366, height: 768 },
        launchOptions: {
          firefoxUserPrefs: {
            "network.proxy.type": 0,
            "network.proxy.allow_hijacking_localhost": false,
          },
        },
      },
    },
    {
      name: "desktop-safari",
      use: {
        ...devices["Desktop Safari"],
        viewport: { width: 1440, height: 900 },
      },
    },
    {
      name: "iphone-se-320",
      use: {
        ...devices["iPhone SE"],
      },
    },
    {
      name: "iphone-se-375",
      use: {
        ...devices["iPhone SE (3rd gen)"],
      },
    },
    {
      name: "iphone-15-pro-max",
      use: {
        ...devices["iPhone 15 Pro Max"],
      },
    },
    {
      name: "pixel-7",
      use: {
        ...devices["Pixel 7"],
      },
    },
    {
      name: "samsung-galaxy-s24",
      use: {
        ...devices["Galaxy S24"],
      },
    },
    {
      name: "ipad-portrait",
      use: {
        ...devices["iPad (gen 7)"],
      },
    },
    {
      name: "ipad-landscape",
      use: {
        ...devices["iPad (gen 7) landscape"],
      },
    },
    {
      name: "ipad-pro",
      use: {
        ...devices["iPad Pro 11"],
      },
    },
    {
      name: "surface-pro",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 912, height: 1368 },
        hasTouch: true,
        isMobile: false,
      },
    },
  ],
});
