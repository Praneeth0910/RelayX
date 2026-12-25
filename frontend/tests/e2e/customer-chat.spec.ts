import {expect,test} from "@playwright/test";

test("customer may explicitly confirm a reattempt request without a TMS success claim",async({page})=>{
 await page.goto("/chat");
 await expect(page.getByRole("heading",{name:"Let’s get your delivery back on track."})).toBeVisible();
 await expect(page.getByText(/Synthetic customer and message fixture/)).toBeVisible();
 await expect(page.getByText("Sent · local preview")).toHaveCount(0);
 await page.getByRole("button",{name:"Confirm reattempt · afternoon"}).click();
 await expect(page.getByText(/accepted by the local mock only/i)).toBeVisible();
 await expect(page.getByText(/No TMS action was created, attempted or confirmed/)).toBeVisible();
 await expect(page.getByText("Sent · local preview")).toBeVisible();
});
test("STOP disables the composer without an acknowledgement, queued-success notice or re-opt-in path",async({page})=>{
 await page.goto("/chat");
 await page.getByRole("textbox",{name:"Write a message"}).fill("STOP");
 await page.getByRole("button",{name:"Send message"}).click();
 await expect(page.getByText("Messaging is switched off")).toHaveCount(1);
 await expect(page.getByText("Messaging is switched off")).toBeVisible();
 await expect(page.getByRole("textbox",{name:"Write a message"})).toHaveCount(0);
 await expect(page.getByTestId("customer-chat-notice")).toHaveCount(0);
 await expect(page.getByText("Sent · local preview")).toHaveCount(0);
 await expect(page.getByText(/no re-opt-in/i)).toBeVisible();
 await expect(page.getByText("Read", { exact: true })).toHaveCount(0);
 await expect(page.getByText(/whatsapp|sms|carrier/i)).toHaveCount(0);
});
