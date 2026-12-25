import {describe,expect,it} from "vitest";
import {getMockCaseMilestones,getMockCaseTimeline} from "@/lib/timeline/mock-api";

describe("case timeline mock",()=>{
 it("returns source-tagged events in chronological order",async()=>{
  const r=await getMockCaseTimeline("demo-conversation-1042");
  expect(r.items.map(e=>e.source)).toEqual(["TMS","CUSTOMER_COMMUNICATION","HUMAN_INTERVENTION","ACTION","CUSTOMER_COMMUNICATION"]);
  expect(r.items.map(e=>e.occurred_at)).toEqual([...r.items.map(e=>e.occurred_at)].sort());
  expect(r.items.some(e=>e.source==="RELAYX_AUDIT")).toBe(false);
 });
 it("uses audit permission only to reveal audit rows",async()=>{
  const without=await getMockCaseTimeline("demo-conversation-1042",false);
  const withAudit=await getMockCaseTimeline("demo-conversation-1042",true);
  expect(withAudit.items).toHaveLength(without.items.length+1);
  expect(withAudit.items.filter(e=>e.source==="RELAYX_AUDIT")).toHaveLength(1);
  expect(withAudit.items.filter(e=>e.source!=="RELAYX_AUDIT")).toEqual(without.items);
 });
 it("does not infer contact, resolution or rescue from message/action creation",async()=>{
  const milestones=await getMockCaseMilestones("demo-conversation-1042");
  expect(milestones.find(m=>m.label==="Contacted")?.state).toBe("NOT_YET_KNOWN");
  expect(milestones.find(m=>m.label==="Recovery secured")?.state).toBe("CONFIRMED_IN_FIXTURE");
  expect(milestones.find(m=>m.label==="Resolved")?.state).toBe("NOT_YET_KNOWN");
  expect(milestones.find(m=>m.label==="Rescued")?.state).toBe("NOT_YET_KNOWN");
 });
 it("supports stable pagination and rejects malformed cursors",async()=>{
  const first=await getMockCaseTimeline("demo-conversation-1042",false,null,2);
  expect(first.items).toHaveLength(2);expect(first.page.has_more).toBe(true);
  const second=await getMockCaseTimeline("demo-conversation-1042",false,first.page.next_cursor,2);
  expect(second.items[0].id).not.toBe(first.items[0].id);
  await expect(getMockCaseTimeline("demo-conversation-1042",false,"../",2)).rejects.toThrow();
 });
});
