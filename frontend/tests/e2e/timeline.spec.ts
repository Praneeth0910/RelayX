import {expect,test} from "@playwright/test";
test("operator timeline follows backend progress semantics and cursor paging",async({page})=>{
 await page.goto("/conversations/demo-conversation-1042");
 await expect(page.getByRole("heading",{name:"Case timeline"})).toBeVisible();
 await expect(page.getByTestId("timeline-event")).toHaveCount(3);
 await expect(page.getByTestId("timeline-progress")).toContainText("Recovery secured");
 await expect(page.getByTestId("timeline-delivery")).toContainText("Not yet known");
 await expect(page.getByText("Delivered to chat", { exact: true })).toBeVisible();
 await expect(page.getByText(/An accepted Action is not proof of delivery or final resolution/)).toBeVisible();
 await page.getByRole("button",{name:"Load older activity"}).click();
 await expect(page.getByTestId("timeline-event")).toHaveCount(5);
 await expect(page.getByTestId("timeline-audit-note")).toContainText(
  "Audit-only entries are available only to operators with audit:read.",
 );
 await expect(page.getByTestId("timeline-audit-note")).toContainText("This local preview hides them.");
});
