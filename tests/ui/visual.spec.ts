import { expect, test } from "@playwright/test";
import { THEMES, settle, useTheme } from "./helpers";

// Visual comparison against approved baselines (quality/VISUAL-REGRESSION-TESTING.md). Baselines exist only for the
// pinned CI container (fonts and browser fixed); elsewhere the comparison is skipped and says so. A baseline changes
// only with an authorized requirement, reviewed before/after images and the requirement ID in the commit.
test.skip(({ browserName }) => browserName !== "chromium", "baselines are Chromium");
test.skip(!process.env.A1_VISUAL, "visual baselines run in the pinned CI container (A1_VISUAL=1)");

const PAGES = [["home", "/"], ["pricing", "/pricing/"], ["downloads", "/downloads/"], ["features", "/features/"], ["faq", "/faq/"]];
const SECTIONS = ["#use-cases", "#plan-for-me", "#friends-family", "#platforms", "#pricing", "#faq", ".site-header", ".site-footer"];

for (const theme of THEMES) {
  for (const width of [390, 768, 1440]) {
    for (const [name, route] of PAGES) {
      test(`${name} ${width} ${theme}`, async ({ page }) => {
        await useTheme(page, theme);
        await page.setViewportSize({ width, height: 900 });
        await page.goto(route);
        await page.evaluate(async () => { for (const img of Array.from(document.images)) img.loading = "eager"; });
        await settle(page);
        await expect(page).toHaveScreenshot(`${name}-${width}-${theme}.png`, { fullPage: true, timeout: 20_000 });
      });
    }
    test(`home sections ${width} ${theme}`, async ({ page }) => {
      await useTheme(page, theme);
      await page.setViewportSize({ width, height: 900 });
      await page.goto("/");
      await settle(page);
      // Clipped from a full-page capture: an element screenshot would stitch the sticky header into long sections.
      await page.evaluate(async () => { for (const img of Array.from(document.images)) img.loading = "eager"; });
      await settle(page);
      for (const sel of SECTIONS) {
        const box = (await page.locator(sel).first().boundingBox())!;
        const top = await page.evaluate(() => window.scrollY);
        await expect(page).toHaveScreenshot(`home-${sel.replace(/[#.]/g, "")}-${width}-${theme}.png`,
          { fullPage: true, timeout: 20_000, clip: { x: 0, y: box.y + top, width, height: box.height } });
      }
    });
  }
}
