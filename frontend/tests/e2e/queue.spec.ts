import { expect, test } from "@playwright/test";

test("synthetic queue filters, searches and opens a detail workspace", async ({ page }) => {
  await page.goto("/queue");
  await expect(page.getByText(/DEMO \/ SYNTHETIC DATA/)).toBeVisible();
  await expect(page.getByText("4 local examples")).toBeVisible();
  await expect(page.getByRole("link", { name: /CASE-•••-1043/ })).toBeVisible();

  await page.getByRole("combobox", { name: "Conversation status filter" }).selectOption("HUMAN_QUEUE");
  await expect(page.getByText("1 local example")).toBeVisible();
  await expect(page.getByRole("link", { name: /CASE-•••-1043/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /CASE-•••-1042/ })).toHaveCount(0);

  await page.getByRole("button", { name: "Clear filters" }).click();
  await page.getByRole("textbox", { name: "Search examples" }).fill("1044");
  await expect(page.getByText("1 local example")).toBeVisible();
  await page.getByRole("link", { name: /CASE-•••-1044/ }).click();
  await expect(page).toHaveURL(/\/conversations\/demo-conversation-1044$/);
  await expect(page.getByText(/DEMO \/ SYNTHETIC DATA/)).toBeVisible();
});

test("queue shows an accessible empty result when no fixture matches", async ({ page }) => {
  await page.goto("/queue");
  await page.getByRole("textbox", { name: "Search examples" }).fill("not-a-case");
  await expect(page.getByTestId("queue-empty")).toContainText("No example conversations match");
});
