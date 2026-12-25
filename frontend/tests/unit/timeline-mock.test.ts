import {describe,expect,it} from "vitest";
import {getMockCaseTimeline} from "@/lib/timeline/mock-api";
describe("operator timeline mock response",()=>{
 it("matches the backend response vocabulary and descending order",async()=>{
  const r=await getMockCaseTimeline("demo-conversation-1042",false,null,50);
  expect(r.progress_status).toBe("RECOVERY_SECURED");expect(r.progress_label).toBe("Recovery secured");
  expect(r.items.map(x=>x.source)).toEqual(["TMS","RELAYX","RELAYX","RELAYX","TMS"]);
  expect(r.items.map(x=>x.occurred_at)).toEqual([...r.items.map(x=>x.occurred_at)].sort().reverse());
  expect(r.items.some(x=>x.title==="Contacted")).toBe(true);
  expect(r.items.some(x=>x.title==="Rescued")).toBe(false);
 });
 it("omits only AUDIT rows when audit permission is absent",async()=>{
  const without=await getMockCaseTimeline("demo-conversation-1042",false,null,50);
  const withAudit=await getMockCaseTimeline("demo-conversation-1042",true,null,50);
  expect(withAudit.items).toHaveLength(without.items.length+1);
  expect(withAudit.items.filter(x=>x.source==="AUDIT")).toHaveLength(1);
  expect(withAudit.items.filter(x=>x.source!=="AUDIT")).toEqual(without.items);
 });
 it("returns Not yet known when no authoritative milestone exists",async()=>{
  const r=await getMockCaseTimeline("demo-empty",false);
  expect(r.progress_status).toBe("NOT_YET_KNOWN");expect(r.progress_label).toBe("Not yet known");
 });
 it("supports opaque cursor paging and rejects malformed cursors",async()=>{
  const first=await getMockCaseTimeline("demo-conversation-1042",false,null,2);
  expect(first.items).toHaveLength(2);expect(first.has_more).toBe(true);
  const second=await getMockCaseTimeline("demo-conversation-1042",false,first.next_cursor,2);
  expect(second.items[0].id).not.toBe(first.items[0].id);
  await expect(getMockCaseTimeline("demo-conversation-1042",false,"../",2)).rejects.toThrow();
 });
});
