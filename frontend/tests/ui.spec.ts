import { expect, test, type Page } from "@playwright/test";

const USER = process.env.KEGE_USER ?? "admin";
const PASS = process.env.KEGE_PASS ?? "E2eTestParola2026";

async function login(page: Page) {
  await page.goto("/");
  await page.getByLabel("Kullanıcı adı").fill(USER);
  await page.getByLabel("Parola").fill(PASS);
  await page.getByRole("button", { name: "Giriş yap" }).click();
  await expect(page.getByRole("heading", { name: "Genel Bakış" })).toBeVisible();
}

function trackErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  return errors;
}

test("yanlış parola reddedilir", async ({ page }, info) => {
  test.skip(info.project.name !== "masaustu", "hız sınırını tüketmemek için tek projede");
  await page.goto("/");
  await page.getByLabel("Kullanıcı adı").fill(USER);
  await page.getByLabel("Parola").fill("yanlis-parola");
  await page.getByRole("button", { name: "Giriş yap" }).click();
  await expect(page.getByRole("alert")).toContainText(/hatalı|Çok fazla/);
});

test("tüm sayfalar hatasız açılır ve yatay taşma yok", async ({ page }) => {
  const errors = trackErrors(page);
  await login(page);
  const pages: [string, RegExp][] = [
    ["/", /Genel Bakış/], ["/piyasa", /Canlı Piyasa/], ["/sinyaller", /Sinyal Merkezi/], ["/portfoy", /Sanal Portföy/],
    ["/backtest", /Backtest/], ["/ayarlar", /Ayarlar/], ["/sistem", /Sistem Durumu/],
  ];
  for (const [path, title] of pages) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `${path} yatay taşma`).toBeLessThanOrEqual(1);
  }
  await page.goto("/grafik/BTCUSDT");
  await expect(page.locator("canvas").first()).toBeVisible();
  expect(errors).toEqual([]);
});

test("canlı veri WebSocket ile güncellenir", async ({ page }) => {
  await login(page);
  await page.goto("/piyasa");
  const row = page.locator("tbody tr").first();
  await expect(row).toBeVisible({ timeout: 15_000 });
  await expect(page.locator("tbody tr")).not.toHaveCount(0);
  // Fiyat hücresi WebSocket akışıyla değişmeli (DEMO modunda sentetik)
  const before = await page.locator("tbody").innerText();
  await expect.poll(async () => page.locator("tbody").innerText(), { timeout: 20_000 }).not.toBe(before);
  await expect(page.locator("header")).toContainText(/Canlı|Kısmi|Başlatılıyor|DEMO/);
});

test("sinyal sekmeleri ve ret gerekçeleri", async ({ page }) => {
  await login(page);
  await page.goto("/sinyaller");
  for (const tab of ["Gelişen", "Teyitli", "Geçersiz", "Süresi dolan", "Tamamlanan", "Reddedilen adaylar"]) {
    await page.getByRole("tab", { name: new RegExp(tab) }).click();
    await expect(page.getByRole("tab", { name: new RegExp(tab) })).toHaveAttribute("aria-selected", "true");
  }
});

test("ayarlar kaydedilir ve geri yüklenir", async ({ page }) => {
  await login(page);
  await page.goto("/ayarlar");
  const field = page.getByLabel("Asgari net R/G");
  await field.fill("1.3");
  await page.getByRole("button", { name: "Kaydet" }).click();
  await expect(page.getByRole("status").filter({ hasText: "kaydedildi" })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Asgari net R/G")).toHaveValue("1.3");
  await page.getByLabel("Asgari net R/G").fill("1.2");
  await page.getByRole("button", { name: "Kaydet" }).click();
});

test("mobil menü çalışır", async ({ page, isMobile }) => {
  test.skip(!isMobile, "yalnızca telefon");
  await login(page);
  await page.getByRole("button", { name: "Diğer" }).click();
  await page.getByRole("link", { name: "Sistem Durumu" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Sistem Durumu");
});

test("PWA manifest ve service worker", async ({ page, request }) => {
  const m = await request.get("/manifest.webmanifest");
  expect(m.ok()).toBeTruthy();
  const j = await m.json();
  expect(j.display).toBe("standalone");
  expect((await request.get("/sw.js")).ok()).toBeTruthy();
  await login(page);
  const hasSW = await page.evaluate(async () => !!(await navigator.serviceWorker.getRegistration()));
  expect(hasSW).toBeTruthy();
});
