import { expect, test } from "@playwright/test";

test("conversation detail is persistently marked as disconnected synthetic data", async ({ page }) => {
  await page.goto("/conversations/demo-conversation-1042");

  await expect(
    page.getByText("DEMO / SYNTHETIC DATA — NOT CONNECTED TO LIVE RELAYX", { exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("heading", { name: "Conversation workspace" })).toBeVisible();
  await expect(page.getByText("CASE-•••-1042")).toBeVisible();
  await expect(page.getByText("•••• ••4821", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("OPS-••07")).toBeVisible();
});

test("conversation status and action statuses are displayed separately", async ({ page }) => {
  await page.goto("/conversations/demo-conversation-1042");

  await expect(page.getByTestId("conversation-status")).toContainText("Human active");
  await expect(page.getByTestId("action-item").nth(0)).toContainText("Accepted by TMS");
  await expect(page.getByTestId("action-item").nth(1)).toContainText("Pending");
  await expect(page.getByText("Accepted requests do not mean the shipment was delivered.")).toBeVisible();
});

test("transcript pagination loads the next synthetic fixture page", async ({ page }) => {
  await page.goto("/conversations/demo-conversation-1042");

  await expect(page.getByTestId("transcript-message")).toHaveCount(3);
  await page.getByRole("button", { name: "Load more transcript messages" }).click();
  await expect(page.getByTestId("transcript-message")).toHaveCount(6);
  await expect(page.getByText("End of sample transcript")).toBeVisible();
});

test("empty and unknown fixtures have accessible empty and error states", async ({ page }) => {
  await page.goto("/conversations/demo-empty");
  await expect(page.getByRole("heading", { name: "This demo transcript is empty." })).toBeVisible();

  await page.goto("/conversations/not-a-fixture");
  await expect(page.getByText("Demo case not found", { exact: true })).toBeVisible();
});

test("conversation workspace supports keyboard pagination and responsive navigation", async ({ page }) => {
  await page.goto("/conversations/demo-conversation-1042");

  const backLink = page.getByRole("link", { name: "Back to NDR queue" });
  await backLink.focus();
  await page.keyboard.press("Tab");
  const loadMore = page.getByRole("button", { name: "Load more transcript messages" });
  await expect(loadMore).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("transcript-message")).toHaveCount(6);

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("navigation", { name: "Primary navigation" })).toBeVisible();
  await expect(page.getByRole("link", { name: "NDR queue", exact: true })).toBeVisible();

  const overflowReport = await page.evaluate(() => {
    const viewportWidth = window.innerWidth;
    const offenders = Array.from(document.body.querySelectorAll<HTMLElement>("*"))
      .map((element) => {
        const rect = element.getBoundingClientRect();
        return {
          tag: element.tagName.toLowerCase(),
          className: typeof element.className === "string" ? element.className : "",
          text: (element.innerText || "").trim().slice(0, 70),
          left: Math.round(rect.left),
          right: Math.round(rect.right),
          width: Math.round(rect.width),
          scrollWidth: element.scrollWidth,
          clientWidth: element.clientWidth,
        };
      })
      .filter((element) =>
        element.right > viewportWidth + 1 ||
        element.left < -1 ||
        element.scrollWidth > element.clientWidth + 1,
      )
      .sort((left, right) => right.right - left.right)
      .slice(0, 20);

    return {
      viewportWidth,
      documentWidth: document.documentElement.scrollWidth,
      offenders,
    };
  });

  expect(
    overflowReport.documentWidth,
    `Mobile overflow diagnostics: ${JSON.stringify(overflowReport.offenders)}`,
  ).toBeLessThanOrEqual(overflowReport.viewportWidth);
});
