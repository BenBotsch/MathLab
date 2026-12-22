// Run selection, inspector and timeline in a real browser (F-26.24); data: tests/e2e_server.py.
import { expect, test, type Locator, type Page } from "@playwright/test";

const RUNS = 8;

const runButton = (page: Page, number: number) =>
  page.getByRole("button", { name: `Browser run ${number}`, exact: true });
const timeline = (page: Page) =>
  page.getByRole("region", { name: "Timeline", exact: true });
const inspector = (page: Page) =>
  page.getByRole("region", { name: "Detail Inspector" });

async function box(locator: Locator) {
  const result = await locator.boundingBox();
  expect(result).not.toBeNull();
  return result!;
}

test.beforeEach(async ({ page }) => {
  await page.goto("/#/active-runs");
  await expect(runButton(page, 1)).toBeVisible();
});

test("lists the runs newest first and keeps the selection in the address", async ({
  page,
}) => {
  await expect(page.locator(".run-table tbody .run-select")).toHaveText(
    Array.from({ length: RUNS }, (_, i) => `Browser run ${RUNS - i}`),
  );
  await runButton(page, 3).click();
  await expect(page).toHaveURL(/run=[0-9a-f-]{36}/);
  await page.reload();
  await expect(runButton(page, 3)).toHaveAttribute("aria-pressed", "true");
  await expect(timeline(page)).toContainText("7 von 7 Ereignissen");
});

test("stays usable after more runs than the browser has connections", async ({
  page,
  request,
}, testInfo) => {
  for (let number = 1; number <= RUNS; number++) {
    await runButton(page, number).click();
    await expect(timeline(page)).toContainText("von 7 Ereignissen");
  }
  // A stream left open per run would block the requests above. The last one still delivers.
  const runId = new URL(page.url().replace("#/", "")).searchParams.get("run");
  const apiUrl = testInfo.config.metadata["apiUrl"] as string;
  const published = await request.post(`${apiUrl}/e2e/runs/${runId}/events`);
  expect(published.status()).toBe(204);
  await expect(timeline(page)).toContainText("8 von 8 Ereignissen");
  await expect(timeline(page)).toContainText("late_agent");
});

test("shows the node chosen in the proof graph in the inspector", async ({
  page,
}) => {
  await runButton(page, 2).click();
  await page.getByRole("tab", { name: "Beweisgraph" }).click();
  await expect(inspector(page)).toContainText("Kein Knoten ausgewählt.");
  await page.locator(".react-flow__node").first().click();
  await expect(inspector(page)).toContainText("goal of run 2");
  await expect(page).toHaveURL(/node=/);
  await page.getByRole("button", { name: "Auswahl aufheben" }).click();
  await expect(inspector(page)).toContainText("Kein Knoten ausgewählt.");
});

test("filters the timeline and draws its rows one below the other", async ({
  page,
}) => {
  await runButton(page, 4).click();
  const rows = timeline(page).locator(".timeline-row[data-type]");
  await expect(rows.first()).toBeVisible();
  const [first, second] = [await box(rows.nth(0)), await box(rows.nth(1))];
  expect(first.height).toBeGreaterThan(0);
  expect(second.y).toBeGreaterThanOrEqual(first.y + first.height - 1);

  await timeline(page).locator("summary").click();
  await timeline(page).getByRole("searchbox").fill("induction n");
  await expect(timeline(page)).toContainText("1 von 7 Ereignissen");
});

for (const viewport of [
  { width: 1440, height: 900 },
  { width: 1024, height: 768 },
]) {
  test(`fits the workspace into ${viewport.width}x${viewport.height}`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await runButton(page, 1).click();
    await expect(timeline(page)).toContainText("7 von 7 Ereignissen");
    // The workspace clips what is too wide instead of scrolling, so every zone is measured.
    const zones = page.locator(".run-workspace > .zone");
    // The narrow window collapses the inspector (F-15.07).
    await expect(zones).toHaveCount(viewport.width > 1200 ? 4 : 3);
    for (const zone of await zones.all()) {
      const { x, y, width, height } = await box(zone);
      expect(x + width).toBeLessThanOrEqual(viewport.width + 1);
      expect(y + height).toBeLessThanOrEqual(viewport.height + 1);
    }
    const canvas = await box(
      page.getByRole("region", { name: "Research Canvas" }),
    );
    const bottom = await box(timeline(page));
    expect(canvas.width).toBeGreaterThan(300);
    expect(canvas.y + canvas.height).toBeLessThanOrEqual(bottom.y + 1);
  });
}
