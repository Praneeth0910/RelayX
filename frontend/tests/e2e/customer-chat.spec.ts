import {expect,test} from "@playwright/test";

test("customer confirms a pending proposal in local preview without claiming a TMS result",async({page})=>{
 await page.goto("/chat");
 await expect(page.getByRole("heading",{name:"Let’s get your delivery back on track."})).toBeVisible();
 await expect(page.getByText(/Synthetic customer and message fixture/)).toBeVisible();
 await expect(page.getByTestId("customer-proposal-card")).toBeVisible();
 await expect(page.getByText(/Local preview only/)).toBeVisible();
 await expect(page.getByText("Sent · local preview")).toHaveCount(0);
 await page.getByRole("button",{name:"Confirm reattempt · preview"}).click();
 await expect(page.getByText(/Your confirmation was recorded in the local preview only/)).toBeVisible();
 await expect(page.getByText(/No durable Action or Outbox event was created and no TMS request was sent/)).toBeVisible();
 await expect(page.getByTestId("customer-chat-message")).toHaveCount(1);
 await expect(page.getByText("Sent · local preview")).toHaveCount(0);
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
