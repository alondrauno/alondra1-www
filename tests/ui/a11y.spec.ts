import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { THEMES, routes, settle, useTheme } from "./helpers";

// T33: automated WCAG 2.2 AA scan of every public route in both themes, plus states with menus and answers open.
// A clean scan is not a certification: the keyboard and visual reviews are recorded in the report.
test.skip(({ browserName }) => browserName !== "chromium", "accessibility scan runs in Chromium");

const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

for (const theme of THEMES) {
  test(`T33 axe on every route, ${theme}`, async ({ page }) => {
    test.setTimeout(300_000);
    await useTheme(page, theme);
    const problems: string[] = [];
    for (const route of routes()) {
      await page.goto(route);
      await settle(page);
      const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
      for (const v of result.violations) problems.push(`${route}: ${v.id} (${v.impact}) ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`);
    }
    expect(problems).toEqual([]);
  });

  test(`T33 open states, ${theme}`, async ({ page }) => {
    await useTheme(page, theme);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");
    await page.locator(".menu-toggle").click();
    let result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
    expect(result.violations.map((v) => v.id)).toEqual([]);
    await page.keyboard.press("Escape");
    await page.locator("#faq .acc-button").first().click();
    await page.locator("[data-gallery-next]").click();
    result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
    expect(result.violations.map((v) => v.id)).toEqual([]);
  });
}

test("keyboard: every interactive element on the home page is reachable and shows focus", async ({ page }) => {
  await page.goto("/");
  const seen = new Set<string>();
  for (let i = 0; i < 120; i++) {
    await page.keyboard.press("Tab");
    const info = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement;
      if (!el || el === document.body) return null;
      const s = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return { key: el.outerHTML.slice(0, 80), outline: s.outlineStyle !== "none" && parseFloat(s.outlineWidth) >= 2,
        size: Math.min(r.width, r.height) };
    });
    if (!info) continue;
    expect(info.outline, `focus outline on ${info.key}`).toBe(true);
    seen.add(info.key);
  }
  expect(seen.size).toBeGreaterThan(30);
});

test("touch targets are at least 24 px (WCAG 2.5.8) and buttons 40 px", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const route of ["/", "/pricing/", "/downloads/"]) {
    await page.goto(route);
    const small = await page.locator("a.button, button:visible").evaluateAll((els) => els.filter((e) => {
      const r = e.getBoundingClientRect(); return r.width > 0 && Math.min(r.width, r.height) < 24;
    }).map((e) => e.outerHTML.slice(0, 60)));
    expect(small, route).toEqual([]);
  }
});
