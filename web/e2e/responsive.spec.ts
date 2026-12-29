// The shell at the widths of F-15.17; jsdom computes no layout.
import { expect, test, type Page } from "@playwright/test";

const runButton = (page: Page) =>
  page.getByRole("button", { name: "Browser run 2", exact: true });
const nav = (page: Page) =>
  page.getByRole("navigation", { name: "Hauptnavigation" });
const zone = (page: Page, name: string) =>
  page.getByRole("region", { name, exact: true });
const toggle = (page: Page, name: string) =>
  page.getByRole("toolbar", { name: "Panels" }).getByRole("button", { name });

/** Elements that are wider than the window or scroll sideways in the shell. */
async function expectNoSidewaysScrolling(page: Page) {
  const overflow = await page.evaluate(() =>
    [
      document.documentElement,
      ...document.querySelectorAll(
        ".shell-header, .global-nav, .workspace, .zone",
      ),
    ]
      .filter((e) => e.scrollWidth > e.clientWidth + 1)
      .map((e) => `${e.className || e.tagName} ${e.scrollWidth}`),
  );
  expect(overflow).toEqual([]);
}

async function openRun(page: Page, width: number) {
  await page.setViewportSize({ width, height: 800 });
  await page.goto("/#/active-runs");
  await runButton(page).click();
  await expect(zone(page, "Research Canvas")).toBeVisible();
}

for (const { width, navPx } of [
  { width: 1280, navPx: 224 },
  { width: 1024, navPx: 56 },
  { width: 768, navPx: 56 },
  { width: 375, navPx: 0 },
]) {
  test(`is usable without sideways scrolling at ${width} px`, async ({
    page,
  }) => {
    await openRun(page, width);
    if (navPx === 0) await expect(nav(page)).toHaveCount(0);
    else expect((await nav(page).boundingBox())!.width).toBeCloseTo(navPx, 0);
    await expectNoSidewaysScrolling(page);

    const overlay = width < 1024;
    const agents = zone(page, "Agent Explorer");
    const inspector = zone(page, "Detail Inspector");
    await expect(agents).toHaveCount(overlay ? 0 : 1);
    await expect(zone(page, "Timeline & Console")).toHaveCount(
      width < 768 ? 0 : 1,
    );
    if (!overlay) return;

    const canvas = (await zone(page, "Research Canvas").boundingBox())!;
    for (const [name, panel] of [
      ["Agent Explorer", agents],
      ["Detail Inspector", inspector],
    ] as const) {
      await toggle(page, name).click();
      const box = (await panel.boundingBox())!;
      // Over the canvas, which keeps its width.
      expect(box.x).toBeGreaterThanOrEqual(canvas.x - 1);
      expect(box.x + box.width).toBeLessThanOrEqual(width + 1);
      expect((await zone(page, "Research Canvas").boundingBox())!.width).toBe(
        canvas.width,
      );
      await expectNoSidewaysScrolling(page);
      await page.keyboard.press("Escape");
      await expect(panel).toHaveCount(0);
      await expect(toggle(page, name)).toBeFocused();
    }
    await toggle(page, "Timeline & Console").click();
    if (width < 768)
      await expect(zone(page, "Timeline & Console")).toBeVisible();
    await expectNoSidewaysScrolling(page);
  });
}

for (const width of [1024, 768, 375]) {
  test(`fits every page into ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 500 });
    for (const id of [
      "overview",
      "active-runs",
      "problems",
      "proof-explorer",
      "theorems",
      "knowledge-graph",
      "methods",
      "experiments",
      "simulation",
      "benchmarks",
      "agents",
      "workflows",
      "settings",
    ]) {
      await page.goto(`/#/${id}`);
      await page.waitForLoadState("load");
      await expect(page.locator(".workspace")).toBeVisible();
      // The page is measured, not the notice that its code is loading (F-26.23).
      await expect(page.getByText("Lade Ansicht …")).toHaveCount(0);
      await page.waitForTimeout(300);
      await expectNoSidewaysScrolling(page);
    }
    // A short window scrolls the rail, not the page.
    expect(
      await page.evaluate(
        () =>
          document.documentElement.scrollHeight -
          document.documentElement.clientHeight,
      ),
    ).toBeLessThanOrEqual(0);
  });
}

test("names a rail entry that has the keyboard focus", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 800 });
  await page.goto("/#/overview");
  await nav(page).getByRole("button", { name: "Overview" }).focus();
  await page.keyboard.press("Tab");
  const label = nav(page).getByText("Active Runs", { exact: true });
  expect((await label.boundingBox())!.x).toBeGreaterThanOrEqual(56);
  expect((await label.boundingBox())!.width).toBeGreaterThan(30);
});

test("opens and closes the navigation drawer with the keyboard", async ({
  page,
}) => {
  await openRun(page, 375);
  const button = page.getByRole("button", { name: "Navigation" });
  await button.focus();
  await page.keyboard.press("Enter");
  await expect(
    nav(page).getByRole("button", { name: "Active Runs" }),
  ).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(nav(page)).toHaveCount(0);
  await expect(button).toBeFocused();
});

/** Whether a point `offset` px beside the middle of each handle still hits the handle. */
async function hitsBesideHandles(page: Page, offset: number) {
  const handles = page.getByRole("separator");
  await expect(handles).toHaveCount(3);
  const hits: boolean[] = [];
  for (const handle of await handles.all()) {
    const box = (await handle.boundingBox())!;
    const vertical =
      (await handle.getAttribute("aria-orientation")) === "vertical";
    const x = box.x + box.width / 2;
    const y = box.y + box.height / 2;
    for (const by of [-offset, offset])
      hits.push(
        await handle.evaluate(
          (element, point) =>
            document.elementFromPoint(point.x, point.y) === element,
          vertical ? { x: x + by, y } : { x, y: y + by },
        ),
      );
  }
  return hits;
}

test.describe("with a touch screen", () => {
  test.use({ hasTouch: true });

  test("gives the resize handles a hit area of 44 px", async ({ page }) => {
    await openRun(page, 1280);
    expect(await hitsBesideHandles(page, 21.5)).toEqual(Array(6).fill(true));
  });
});

test("leaves the panels beside a handle to the mouse", async ({ page }) => {
  await openRun(page, 1280);
  // Where the scrollbar of the neighbouring panel is.
  expect(await hitsBesideHandles(page, 8)).toEqual(Array(6).fill(false));
});
