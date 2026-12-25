import {beforeEach,describe,expect,it} from "vitest";
import {CustomerChatMockError,getMockCustomerConversation,postMockCustomerMessage,resetCustomerChatMock} from "@/lib/customer-chat/mock-api";

describe("customer chat mock API",()=>{
  beforeEach(()=>resetCustomerChatMock());
  it("returns a scoped synthetic conversation and supported slots",async()=>{
    const result=await getMockCustomerConversation();
    expect(result.conversation.status).toBe("ACTIVE");
    expect(result.conversation.pending_prompt?.allowed_values).toEqual(["morning","afternoon","evening"]);
    expect(result.messages).toHaveLength(1);
  });
  it("returns the original acceptance on same-key same-payload replay",async()=>{
    const request={text:"I can be available in the afternoon.",client_message_id:"message-request-1"};
    const first=await postMockCustomerMessage(request);
    const replay=await postMockCustomerMessage(request);
    expect(first.message).toMatchObject({id:request.client_message_id,direction:"INBOUND",processing_state:"ACCEPTED_FOR_PROCESSING"});
    expect(replay).toEqual(first);
    expect((await getMockCustomerConversation()).messages).toHaveLength(2);
  });
  it("rejects changed-payload reuse",async()=>{
    const key="message-request-2";
    await postMockCustomerMessage({text:"First text",client_message_id:key});
    await expect(postMockCustomerMessage({text:"Different text",client_message_id:key})).rejects.toMatchObject({code:"IDEMPOTENCY_KEY_REUSED"});
  });
  it("keeps STOP permanent in the mock and suppresses later sends",async()=>{
    const accepted=await postMockCustomerMessage({text:"STOP",client_message_id:"message-stop"});
    const refreshed=await getMockCustomerConversation();
    expect(accepted.conversation.status).toBe("OPTED_OUT");
    expect(refreshed.conversation.opted_out).toBe(true);
    expect(refreshed.conversation.pending_prompt).toBeNull();
    await expect(postMockCustomerMessage({text:"Resume",client_message_id:"message-after-stop"})).rejects.toMatchObject({code:"OUTBOUND_SUPPRESSED"});
  });
  it("clears the prompt only after explicit confirmation",async()=>{
    await postMockCustomerMessage({text:"I confirm a delivery reattempt in the afternoon slot.",client_message_id:"message-confirm"});
    expect((await getMockCustomerConversation()).conversation.pending_prompt).toBeNull();
  });
  it("throws typed validation errors for empty content",async()=>{
    await expect(postMockCustomerMessage({text:" ",client_message_id:"message-empty"})).rejects.toBeInstanceOf(CustomerChatMockError);
  });
});
