import { defineConfig, devices } from "@playwright/test";

// Testler ../scripts/e2e-server.sh ile geçici veritabanlı, DEMO modunda yalıtılmış bir sunucu başlatır.
// Önce `npm run build` gerekir (sunucu frontend/dist klasörünü sunar).
const PORT = process.env.E2E_PORT ?? "8765";
export default defineConfig({
  testDir: "./tests",
  timeout: 60_000,
  retries: 0,
  workers: 1, // ayarlar testi ortak sunucu durumunu değiştirir
  use: { baseURL: process.env.KEGE_URL ?? `http://localhost:${PORT}`, trace: "off" },
  webServer: process.env.KEGE_URL ? undefined : {
    command: "bash ../scripts/e2e-server.sh",
    url: `http://localhost:${PORT}/healthz`,
    timeout: 60_000,
    reuseExistingServer: false,
    env: { E2E_PORT: PORT },
  },
  projects: [
    { name: "masaustu", use: { viewport: { width: 1440, height: 900 } } },
    { name: "ipad-yatay", use: { viewport: { width: 1194, height: 834 }, hasTouch: true, isMobile: false } },
    { name: "ipad-dikey", use: { viewport: { width: 834, height: 1194 }, hasTouch: true } },
    { name: "iphone", use: { ...devices["iPhone 13"], browserName: "chromium" } },
  ],
});
