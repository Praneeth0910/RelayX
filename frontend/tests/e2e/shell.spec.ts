import { expect, test } from "@playwright/test";

test("operations preview clearly identifies its disconnected state", async ({ page }) => {
  await page.goto("/dashboard");
  await expect(page).toHaveTitle(/RelayX/);
  await expect(page.getByRole("heading", { name: "Operations, in context." })).toBeVisible();
  await expect(page.getByText("Preview only.", { exact: false })).toBeVisible();
  await expect(page.getByText("No customer or shipment records are loaded.")).toBeVisible();
});

test("operations navigation reaches the queue placeholder without inventing cases", async ({ page }) => {
  await page.goto("/dashboard");
  await page.getByRole("link", { name: "NDR queue" }).click();
  await expect(page).toHaveURL(/\/queue$/);
  await expect(page.getByRole("heading", { name: "The queue." })).toBeVisible();
  await expect(page.getByText("No example cases are being shown.")).toBeVisible();
});

test("customer surface makes the unconnected state explicit", async ({ page }) => {
  await page.goto("/chat");
  await expect(page.getByRole("heading", { name: "A clearer way forward." })).toBeVisible();
  await expect(page.getByText("No message has been sent and no shipment has been looked up.")).toBeVisible();
});

test("operations shell supports keyboard skip navigation without viewport overflow", async ({ page }) => {
  await page.goto("/dashboard");
  await page.keyboard.press("Tab");

  const skipLink = page.getByRole("link", { name: "Skip to main content" });
  await expect(skipLink).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#main-content")).toBeFocused();
  await expect(page.getByRole("navigation", { name: "Primary navigation" })).toBeVisible();

  const overflowsViewport = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(overflowsViewport).toBe(false);
});

test("customer shell provides keyboard skip navigation", async ({ page }) => {
  await page.goto("/chat");
  await page.keyboard.press("Tab");

  const skipLink = page.getByRole("link", { name: "Skip to main content" });
  await expect(skipLink).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#customer-main")).toBeFocused();
});

test("customer and operations navigation stay isolated without viewport overflow", async ({ page }) => {
  await page.goto("/chat");
  await expect(page.locator('a[href="/dashboard"]')).toHaveCount(0);
  await expect(page.locator('a[href="/queue"]')).toHaveCount(0);
  await expect(page.locator('a[href="/settings/brands"]')).toHaveCount(0);

  const customerOverflowsViewport = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(customerOverflowsViewport).toBe(false);

  await page.goto("/dashboard");
  await expect(page.locator('a[href="/chat"]')).toHaveCount(0);

  const operationsOverflowsViewport = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(operationsOverflowsViewport).toBe(false);
});
