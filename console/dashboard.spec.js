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
    "aria-pressed",
    "true",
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
  await expect(
    page.getByRole("heading", { name: "Imported reports" }),
  ).toBeVisible();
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

import { readFileSync } from "node:fs";
test("benchmark comparisons, mobile layout and raw exports", async ({
  page,
}) => {
  const raw = JSON.parse(readFileSync("../benchmarks/results.json", "utf8"));
  await page.goto(artifact);
  await page.getByRole("button", { name: "Benchmarks" }).click();
  await expect(page.locator(".plot button")).toHaveCount(raw.rounds);
  await expect(page.locator(".stats")).toContainText("3,309.75 ms");
  await page.getByRole("button", { name: /^Round 10,/ }).click();
  await expect(page.locator(".pair")).toContainText("2,934.72 ms");
  await page.getByLabel("Chart metric").selectOption("detection_ms");
  await expect(page.locator(".pair .chosen")).toContainText("Detection");
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByLabel("Chart metric").selectOption("p95_ms");
  await expect(page.locator(".pair .chosen")).toContainText("P95 latency");
  await expect(page.locator(".pair")).toContainText("Request 87");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375);
  await page.getByLabel("Diagnosis worker").selectOption("worker3");
  const outage = page.locator("details").filter({ hasText: "start:worker3" });
  await outage.locator("summary").click();
  await expect(outage.locator("p").first()).toContainText("worker3 is exited");
  for (const name of ["Trials CSV", "Full JSON"]) {
    const pending = page.waitForEvent("download");
    await page.getByRole("button", { name }).click();
    const text = readFileSync(await (await pending).path(), "utf8");
    if (name === "Full JSON") expect(JSON.parse(text)).toEqual(raw);
    else {
      const [header, ...rows] = text.split(/\r?\n/);
      expect(rows).toEqual(
        raw.trials.map((t) =>
          header
            .split(",")
            .map((k) => t[k])
            .join(","),
        ),
      );
    }
  }
  await page.getByRole("button", { name: "Overview" }).click();
  await expect(page.getByText("Service topology")).toBeVisible();
});

test("public site runs without a backend and supports share links", async ({
  page,
}) => {
  const site = "https://reallysanidhya.github.io/InferGuard/";
  const other = [];
  await page.route("**/*", async (route) => {
    const url = route.request().url().split("#")[0];
    if (url === site)
      return route.fulfill({
        path: "../InferGuard.html",
        contentType: "text/html",
      });
    other.push(url);
    await route.abort();
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(site + "#benchmarks");
  await expect(
    page.getByRole("heading", { name: "Restart benchmarks" }),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: "GitHub" })).toHaveAttribute(
    "href",
    "https://github.com/ReallySanidhya/InferGuard",
  );
  await page.getByRole("button", { name: "Overview" }).click();
  await expect(page).toHaveURL(site);
  await expect(page.getByText("Ready for a drill")).toBeVisible();
  await expect(page.getByRole("button", { name: "Live" })).toHaveCount(0);
  await page.goto(site + "#drill");
  await page.getByRole("button", { name: /Worker outage/ }).click();
  await expect(page).toHaveURL(site);
  await expect(
    page.getByText("Recovery verified", { exact: true }),
  ).toBeVisible({ timeout: 20000 });
  await page.getByRole("button", { name: /Incidents/ }).click();
  await expect(page).toHaveURL(site + "#incidents");
  await expect(page.locator(".row")).toHaveCount(1);
  expect(other).toEqual([]);
});
