import { expect, test } from "@playwright/test";

test("ownership actions are preview-only and require explicit confirmation", async ({ page }) => {
  await page.goto("/conversations/demo-conversation-1043");
  await expect(page.getByTestId("ownership-preview-controls")).toContainText("Local preview controls only");
  await page.getByRole("button", { name: "Take over in preview" }).click();
  await expect(page.getByRole("group", { name: "Confirm preview ownership action" })).toBeVisible();
  await page.getByRole("button", { name: "Confirm preview" }).click();
  await expect(page.getByTestId("ownership-preview-controls")).toContainText("No server ownership change occurred");
  await expect(page.getByText("OPS-••99")).toBeVisible();

  await page.getByRole("button", { name: "Release in preview" }).click();
  await page.getByRole("button", { name: "Confirm preview" }).click();
  await expect(page.getByText("Released", { exact: true })).toBeVisible();
});
