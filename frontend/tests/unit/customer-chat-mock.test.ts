import {beforeEach,describe,expect,it} from "vitest";
import {
  CustomerChatMockError,
  confirmMockCustomerProposal,
  getMockCustomerConversation,
  postMockCustomerMessage,
  resetCustomerChatMock,
} from "@/lib/customer-chat/mock-api";

describe("customer chat mock API",()=>{
 beforeEach(()=>resetCustomerChatMock());
 it("returns the synthetic scoped conversation and pending proposal expiry",async()=>{
  const r=await getMockCustomerConversation();
  expect(r.conversation.status).toBe("ACTIVE");
  expect(r.conversation.pending_prompt?.allowed_values).toEqual(["morning","afternoon","evening"]);
  expect(r.conversation.pending_proposal).toMatchObject({proposal_id:"demo-proposal-1001",status:"PENDING"});
  expect(Date.parse(r.conversation.pending_proposal?.expires_at ?? "")).toBeGreaterThan(Date.now());
  expect(r.messages).toHaveLength(1);
 });
 it("returns immutable QUEUED acceptance on same-key/same-payload replay",async()=>{
  const body={text:"I can be available in the afternoon."};const first=await postMockCustomerMessage(body,"request-1");
  expect(first.status).toBe("QUEUED");expect(await postMockCustomerMessage(body,"request-1")).toEqual(first);
  expect((await getMockCustomerConversation()).messages).toHaveLength(2);
 });
 it("rejects changed-payload reuse of a message idempotency key",async()=>{
  await postMockCustomerMessage({text:"First text"},"request-2");
  await expect(postMockCustomerMessage({text:"Different text"},"request-2")).rejects.toMatchObject({code:"IDEMPOTENCY_KEY_REUSED"});
 });
 it("records permanent STOP in the mock and suppresses future submits",async()=>{
  const r=await postMockCustomerMessage({text:"STOP"},"stop-1");const state=await getMockCustomerConversation();
  expect(state.conversation.status).toBe("OPTED_OUT");expect(state.conversation.opted_out).toBe(true);
  expect(state.conversation.pending_prompt).toBeNull();expect(state.conversation.pending_proposal).toBeNull();
  expect(r.status).toBe("QUEUED");
  await expect(postMockCustomerMessage({text:"Resume"},"after-stop")).rejects.toMatchObject({code:"OUTBOUND_SUPPRESSED"});
 });
 it("confirms an opaque proposal ID without fabricating a message or TMS result",async()=>{
  const first=await confirmMockCustomerProposal("demo-proposal-1001","proposal-key-1");
  const replay=await confirmMockCustomerProposal("demo-proposal-1001","proposal-key-1");
  const state=await getMockCustomerConversation();
  expect(first).toMatchObject({proposal_id:"demo-proposal-1001",status:"CONFIRMED",replayed:false});
  expect(replay).toMatchObject({proposal_id:"demo-proposal-1001",status:"CONFIRMED",replayed:true});
  expect(state.conversation.pending_proposal).toBeNull();
  expect(state.conversation.pending_prompt).toBeNull();
  expect(state.messages).toHaveLength(1);
 });
 it("rejects confirmation of another or an already-consumed proposal",async()=>{
  await expect(confirmMockCustomerProposal("not-the-proposal","proposal-key-2")).rejects.toMatchObject({code:"CUSTOMER_PROPOSAL_NOT_PENDING"});
  await confirmMockCustomerProposal("demo-proposal-1001","proposal-key-3");
  await expect(confirmMockCustomerProposal("demo-proposal-1001","proposal-key-4")).rejects.toMatchObject({code:"CUSTOMER_PROPOSAL_NOT_PENDING"});
 });
 it("rejects empty messages with a typed error",async()=>{
  await expect(postMockCustomerMessage({text:" "},"empty-1")).rejects.toBeInstanceOf(CustomerChatMockError);
 });
 it("matches the backend's 2,000-character request limit",async()=>{
  await expect(postMockCustomerMessage({text:"x".repeat(2000)},"limit-ok")).resolves.toMatchObject({status:"QUEUED"});
  await expect(postMockCustomerMessage({text:"x".repeat(2001)},"limit-too-long")).rejects.toMatchObject({code:"MESSAGE_TOO_LONG",status:422});
 });
});
