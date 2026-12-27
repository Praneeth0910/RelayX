import { expect, test } from "@playwright/test";

const previewRoutes = [
  { path: "/", title: /Delivery recovery workspace/, socialTitle: "Delivery recovery workspace" },
  { path: "/dashboard", title: /Operations overview · RelayX/, socialTitle: "Operations overview · RelayX" },
  { path: "/queue", title: /NDR case queue · RelayX/, socialTitle: "NDR case queue · RelayX" },
  { path: "/settings/brands", title: /Brand settings · RelayX/, socialTitle: "Brand settings · RelayX" },
  { path: "/chat", title: /Customer delivery support · RelayX/, socialTitle: "Customer delivery support · RelayX" },
  { path: "/conversations/demo-conversation-1042", title: /Conversation workspace · RelayX/, socialTitle: "Conversation workspace · RelayX" },
];

test.describe("PIXEL responsive and metadata acceptance", () => {
  test("preview routes expose specific titles and social preview artwork", async ({ page }) => {
    for (const route of previewRoutes) {
      await page.goto(route.path);
      await expect(page).toHaveTitle(route.title);
      await expect(page.locator("meta[property='og:title']")).toHaveAttribute(
        "content",
        route.socialTitle,
      );
      await expect(page.locator("meta[property='og:image']")).toHaveAttribute(
        "content",
        /opengraph-image/,
      );
      await expect(page.locator("main h1").first()).toBeVisible();
    }
  });

  test("pages do not scroll sideways at common viewport widths", async ({ page }) => {
    for (const width of [320, 390, 768]) {
      await page.setViewportSize({ width, height: 900 });
      for (const route of previewRoutes) {
        await page.goto(route.path);
        await expect(page.locator("main h1").first()).toBeVisible();
        const dimensions = await page.evaluate(() => ({
          clientWidth: document.documentElement.clientWidth,
          scrollWidth: document.documentElement.scrollWidth,
        }));
        expect(
          dimensions.scrollWidth,
          "A preview route should not overflow horizontally.",
        ).toBeLessThanOrEqual(dimensions.clientWidth);
      }
    }
  });

  test("keyboard focus remains visible and action labels stay on one line", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");
    const skipLink = page.getByRole("link", { name: "Skip to preview destinations" });
    await page.keyboard.press("Tab");
    await expect(skipLink).toBeFocused();
    const focusStyle = await skipLink.evaluate(
      (element) => getComputedStyle(element).outlineStyle,
    );
    expect(focusStyle).not.toBe("none");

    for (const selector of [".primaryAction", ".secondaryAction"]) {
      const whiteSpace = await page.locator(selector).first().evaluate(
        (element) => getComputedStyle(element).whiteSpace,
      );
      expect(whiteSpace).toBe("nowrap");
    }
  });
});
