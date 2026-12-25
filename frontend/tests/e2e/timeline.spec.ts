import {expect,test} from "@playwright/test";
test("case timeline separates event sources and marks unproven outcomes not yet known",async({page})=>{
 await page.goto("/conversations/demo-conversation-1042");
 await expect(page.getByRole("heading",{name:"Case timeline"})).toBeVisible();
 await expect(page.getByTestId("timeline-event")).toHaveCount(5);
 await expect(page.getByTestId("milestone-contacted")).toContainText("Not yet known");
 await expect(page.getByTestId("milestone-recovery-secured")).toContainText("Accepted · demo fixture");
 await expect(page.getByTestId("milestone-resolved")).toContainText("Not yet known");
 await expect(page.getByTestId("milestone-rescued")).toContainText("Not yet known");
 await expect(page.getByText("An accepted Action is not proof of delivery or final resolution.")).toBeVisible();
 await expect(page.getByText(/audit-only events are omitted by this preview/i)).toBeVisible();
});
