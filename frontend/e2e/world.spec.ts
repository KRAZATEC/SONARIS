import { chromium, expect, test } from "@playwright/test";

test("visual fallback without audio or WebGL", async ({ page }) => {
  await page.addInitScript(() =>
    Object.defineProperty(window, "AudioContext", { value: undefined }),
  );
  await page.goto("/#/acoustic-world");
  await expect(page.getByText("3D unavailable")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Play", exact: true }),
  ).toBeDisabled();
  await page.getByText("Open 2D Atlas").click();
  await expect(page.getByText("Station S-06", { exact: true })).toBeVisible();
});

declare global {
  interface Window {
    probes: {
      context: AudioContext;
      meter: AnalyserNode;
      panners: PannerNode[];
    }[];
  }
}
test("local GLB, signal, listener and teardown", async () => {
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.SONARIS_CHROME,
    args: ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
  });
  try {
    const page = await browser.newPage({
      viewport: { width: 1440, height: 920 },
    });
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => {
      if (m.text().includes("Shader Error")) errors.push(m.text());
    });
    await page.addInitScript(() => {
      window.probes = [];
      window.AudioContext = class extends AudioContext {
        constructor() {
          super();
          const meter = this.createAnalyser(),
            panners: PannerNode[] = [];
          window.probes.push({ context: this, meter, panners });
          const create = this.createGain.bind(this);
          this.createGain = () => {
            const g = create();
            if (!panners.length) g.connect(meter);
            return g;
          };
          const pan = this.createPanner.bind(this);
          this.createPanner = () => {
            const p = pan();
            panners.push(p);
            return p;
          };
        }
      };
    });
    await page.goto("http://127.0.0.1:5177/#/acoustic-world");
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();
    const canvas = page.locator(".city canvas");
    await expect(canvas).toBeVisible();
    await page.screenshot({ path: "test-results/world.png" });
    const active = () =>
      page.evaluate(
        () => window.probes.filter((p) => p.context.state !== "closed").length,
      );
    expect(await page.evaluate(() => window.probes.length)).toBe(0);
    const level = async () =>
      parseFloat(await page.getByTestId("level").innerText());
    const before = await level();
    await click("Play");
    await expect
      .poll(() =>
        page.evaluate(() => {
          const p = window.probes[0],
            data = new Float32Array(2048);
          p.meter.getFloatTimeDomainData(data);
          return Math.max(...data);
        }),
      )
      .toBeGreaterThan(0.0001);
    expect(
      await page.evaluate(() =>
        window.probes[0].panners.map((p) => [
          p.rolloffFactor,
          Math.round(p.positionX.value),
          Math.round(p.positionZ.value),
        ]),
      ),
    ).toEqual([[0, -150, 49]]);
    await click("scenario");
    expect(before - (await level())).toBeCloseTo(6.02, 1);
    await page.getByLabel(/Master/).fill("35");
    await page.getByLabel(/Listener heading/).fill("90");
    await click("Move east");
    await expect(page.getByTestId("listener")).toContainText("-120.1");
    await expect
      .poll(() =>
        page.evaluate(() => window.probes[0].context.listener.forwardX.value),
      )
      .toBeCloseTo(1);
    for (let i = 0; i < 4; i++) await click("Move north");
    await expect(
      page.getByText("900 Hz low-pass", { exact: true }),
    ).toBeVisible();
    await canvas.click({ position: { x: 150, y: 240 } });
    await expect(page.getByTestId("listener")).not.toContainText("-120.1");
    await click("Mute");
    await expect.poll(active).toBe(0);
    await click("Play");
    await click("Reset");
    await expect.poll(active).toBe(0);
    await click("View district");
    await page.screenshot({ path: "test-results/district.png" });
    const event = page.waitForEvent("download");
    await click("Export scene");
    const file = await (await event).path();
    await page.getByLabel("Import scene").setInputFiles({
      name: "exchange.json",
      mimeType: "application/json",
      buffer: await (await import("node:fs/promises")).readFile(file),
    });
    await expect(page.getByLabel("Scene", { exact: true })).toHaveValue(
      "import",
    );
    await expect(canvas).toBeVisible();
    expect(await level()).toBe(before);
    await click("Play");
    await expect.poll(active).toBe(1);
    await page.setViewportSize({ width: 390, height: 844 });
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
      .toBeLessThanOrEqual(390);
    await page.screenshot({
      path: "test-results/world-mobile.png",
      fullPage: true,
    });
    await page.getByRole("button", { name: "Toggle navigation" }).click();
    await page.getByRole("link", { name: "Atlas", exact: true }).click();
    await expect.poll(active).toBe(0);
    expect(errors).toEqual([]);
  } finally {
    await browser.close();
  }
});
