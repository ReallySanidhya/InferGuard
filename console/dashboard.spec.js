import { test, expect } from "@playwright/test";
import { pathToFileURL } from "node:url";
const artifact = pathToFileURL("../InferGuard.html").href;

for (const [name, outcome] of [
  ["Configuration drift", "Recovery verified"],
  ["Traffic burst", "Demand subsided"],
  ["Worker outage", "Recovery verified"],
]) {
  test(name, async ({ page }) => {
    await page.goto(artifact);
    await page.getByRole("button", { name: "Inject fault" }).click();
    await page.getByRole("button", { name: new RegExp(name) }).click();
    await expect(page.getByText("Detect anomaly")).toBeVisible();
    await page.getByRole("button", { name: "Pause" }).click();
    await page.getByRole("button", { name: "Resume" }).click();
    await expect(page.getByText(outcome, { exact: true })).toBeVisible({
      timeout: 20000,
    });
    await page.getByText("View report").click();
    await expect(page.getByText("Before", { exact: true })).toBeVisible();
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: /Incidents/ }).click();
    await page.getByRole("searchbox").fill("unmatched");
    await expect(page.getByText("No matches")).toBeVisible();
    await page.getByRole("searchbox").fill(name);
    await expect(
      page.getByRole("button", { name: new RegExp(name) }),
    ).toBeVisible();
  });
}
test("mobile report import", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(artifact);
  await expect(page.getByText("Service topology")).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.getByRole("button", { name: /Worker 02/ }).click();
  const worker = page.getByRole("combobox", { name: "Inspect worker" });
  await expect(worker).toHaveValue("1");
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(page.locator(".machine")).toHaveCount(5);
  await expect(worker).toHaveValue("1");
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("button", { name: /Worker 02/ })).toHaveAttribute(
    "aria-pressed", "true",
  );
  await page.getByRole("button", { name: "Incidents" }).click();
  await page.locator("input[type=file]").setInputFiles({
    name: "report.json",
    mimeType: "application/json",
    buffer: Buffer.from(
      JSON.stringify({
        utc: "2026-12-27T12:00:00Z",
        status: "drift",
        reason: "Local report",
        trace: [],
        outcome: "No change",
        plan: null,
      }),
    ),
  });
  await expect(page.getByRole("heading", { name: "Imported reports" })).toBeVisible();
  await page.getByRole("button", { name: /Configuration drift/ }).click();
  await expect(page.getByText("Local report")).toBeVisible();
});
test("Compose telemetry and investigator history", async ({ page }) => {
  test.skip(!process.env.IG_LIVE);
  await page.goto("http://127.0.0.1:8765");
  await expect(page.getByText("Service topology")).toBeVisible({
    timeout: 15000,
  });
  await expect(page.locator(".stat strong").first()).toHaveText("3");
  await expect(page.getByText("Inject fault")).toHaveCount(0);
  await page.getByRole("button", { name: /Incidents/ }).click();
  await expect(page.locator(".row")).toHaveCount(5);
  await page.getByRole("searchbox").fill("reset-delay");
  await page.locator(".row").click();
  await expect(page.getByRole("dialog")).toContainText("Recovery verified");
  await expect(page.getByRole("dialog")).toContainText("worker2");
});
