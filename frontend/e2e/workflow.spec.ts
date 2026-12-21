import { test, expect, chromium } from "@playwright/test";
test("offline studio with persisted jobs", async ({ page }) => {
  const external: string[] = [],
    errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/*", (route) => {
    if (new URL(route.request().url()).hostname !== "127.0.0.1") {
      external.push(route.request().url());
      return route.abort();
    }
    return route.continue();
  });
  const click = async (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  const nav = async (name: string) =>
    page.getByRole("link", { name, exact: true }).click();
  await page.goto("/");
  await expect(page.getByText("Station S-06", { exact: true })).toBeVisible();
  await expect(page.getByText("Worker online")).toBeVisible();
  await page.screenshot({ path: "test-results/atlas.png" });
  await click("Layers");
  await page.getByLabel("MapLibre base").check();
  await expect(page.getByText(/WebGL unavailable/)).toBeVisible();
  await click("Layers");
  await page.getByLabel("Sound class").selectOption("music");
  await page.getByLabel("Time window").selectOption("20");
  await click("Create demo");
  await expect(page.getByText(/Creating demo/)).toBeVisible();
  await expect(page.getByText(/Demo ready/)).toBeVisible();
  await expect(page.getByText("432 cells · 50 m")).toBeVisible();
  await page.locator(".viewport").focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("heading", { name: /Cell \d/ })).toBeVisible();
  await click("Station S-06");
  await click("Inspect recording");
  await expect(page.locator("canvas.spec")).toBeVisible();
  await expect(page.getByText(/Synthetic tone bands/)).toBeVisible();
  await page.screenshot({ path: "test-results/spectrum.png" });
  await nav("Reconstruction");
  await click("Reconstruct field");
  await expect(page.getByText(/Inferred · GP/)).toBeVisible();
  await page.getByLabel("Map layer").selectOption("Uncertainty");
  await expect(page.getByText("Uncertainty · score SD")).toBeVisible();
  await page.screenshot({ path: "test-results/field.png" });
  await click("Plan samples");
  await click("Rank candidates");
  await expect(page.getByText(/Ranked sites/)).toBeVisible();
  await nav("Scenarios");
  await page.getByRole("button", { name: /Set source at/ }).click();
  await click("Run scenario");
  await expect(page.getByText("-3.01 dB", { exact: true })).toBeVisible();
  await click("baseline");
  await expect(page.getByText("Level · dB(A)")).toBeVisible();
  await click("delta");
  await page.screenshot({ path: "test-results/comparison.png" });
  await nav("Acoustic World");
  await expect(page.getByLabel("Scene", { exact: true })).toHaveValue("run");
  await expect(page.getByText("3D unavailable")).toBeVisible();
  await nav("Research");
  await page.getByLabel("Independent layouts").fill("12");
  await click("Run benchmark");
  await click("Cancel job");
  await expect(page.getByText("Job cancelled")).toBeVisible();
  await page.getByLabel("Independent layouts").fill("2");
  await click("Run benchmark");
  await expect(page.getByText("Export results")).toBeVisible();
  const file = page.waitForEvent("download");
  await click("Export results");
  expect((await file).suggestedFilename()).toMatch(/benchmark-.*json/);
  await page.reload();
  await expect(page.getByText("Export results")).toBeVisible();
  await nav("Sampling");
  await expect(page.getByText(/Ranked sites/)).toBeVisible();
  await nav("Spectral Lab");
  if (process.env.SONARIS_TEST_MODEL) {
    await expect(page.getByText("YAMNet ready")).toBeVisible();
    await page.locator("input[type=file]").setInputFiles({
      name: "bad.wav",
      mimeType: "audio/wav",
      buffer: Buffer.from("bad"),
    });
    await click("Analyze upload");
    await expect(page.getByRole("status")).toContainText("INVALID_AUDIO");
    await click("Analyze fixture");
    await expect(page.getByText(/analysis complete/)).toBeVisible({
      timeout: 200000,
    });
    await expect(page.getByText(/yamnet.*ms/i)).toBeVisible();
    await page.reload();
    await expect(page.getByText(/yamnet.*ms/i)).toBeVisible();
    await nav("Reconstruction");
    await click("Reconstruct field");
    await expect(page.getByText("Inferred · GP")).toBeVisible();
  } else {
    await expect(page.getByText(/YAMNet unavailable/)).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Analyze upload" }),
    ).toBeDisabled();
  }
  await nav("Settings");
  page.once("dialog", (d) => d.dismiss());
  await click("Reset session");
  await expect(page.getByText("Local workspace")).toBeVisible();
  page.once("dialog", (d) => d.accept());
  await click("Reset session");
  await expect(page.getByText("Demo preview")).toBeVisible();
  expect(external).toEqual([]);
  expect(errors).toEqual([]);
});
test("mobile navigation and empty states", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByText("Station S-06", { exact: true })).toBeVisible();
  await page.screenshot({ path: "test-results/mobile.png", fullPage: true });
  for (const name of ["Spectral Lab", "Sampling", "Settings", "Atlas"]) {
    await page.getByRole("button", { name: "Toggle navigation" }).click();
    await page.getByRole("link", { name, exact: true }).click();
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(390);
    if (name === "Spectral Lab")
      await expect(page.getByText(/Create a demo or analyze/)).toBeVisible();
  }
});

test("local MapLibre and imported environment", async () => {
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.SONARIS_CHROME,
    args: ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
  });
  try {
    const page = await browser.newPage({
      viewport: { width: 1320, height: 840 },
    });
    await page.goto("http://127.0.0.1:5177");
    await expect(page.getByText("Station S-06", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Layers" }).click();
    await page.getByLabel("MapLibre base").check();
    await expect(page.locator(".maplibregl-canvas")).toBeVisible();
    await page.getByRole("button", { name: "Layers" }).click();
    await page.getByLabel("Map layer").selectOption("Context");
    await expect(page.locator(".vector")).toHaveAttribute("data-ready", "true");
    await page.screenshot({ path: "test-results/maplibre.png" });
    await page.getByText("Import environment").click();
    await page
      .getByLabel("SONARIS GeoJSON")
      .setInputFiles("../fixtures/neighbourhood.geojson");
    await page.getByLabel("Environment name").fill("E2E test district");
    await page.getByLabel("Attribution").fill("SONARIS fixture");
    await page.getByLabel("Grid size").fill("100");
    await page.getByRole("button", { name: "Import GeoJSON" }).click();
    await expect(page.getByText("100 cells · 100 m")).toBeVisible();
    await expect(page.getByText(/SONARIS fixture · Local SVG/)).toBeVisible();
  } finally {
    await browser.close();
  }
});
