import type {CaseMilestone,CaseTimelineEvent,CaseTimelineResponse,TimelineSource} from "./contracts";

type FixtureEvent=CaseTimelineEvent&{source_entity_id:string};
const FIXTURE:FixtureEvent[]=[
 {id:"demo-timeline-01",source:"TMS",source_entity_id:"demo-ndr-01",event_type:"NDR_RECEIVED",occurred_at:"2026-12-24T09:08:00+05:30",summary:"A synthetic delivery exception was attached to this sample case.",actor:{type:"SYSTEM",ref:null},attributes:{reason_code:"CUSTOMER_UNAVAILABLE"}},
 {id:"demo-timeline-02",source:"CUSTOMER_COMMUNICATION",source_entity_id:"demo-message-02",event_type:"MESSAGE_RECORDED",occurred_at:"2026-12-24T10:34:00+05:30",summary:"An outbound support message appears in the sample transcript; no delivery receipt is represented.",actor:{type:"SYSTEM",ref:null},attributes:{channel:"WEB_CHAT",delivery_evidence:"NOT_AVAILABLE"}},
 {id:"demo-timeline-03",source:"HUMAN_INTERVENTION",source_entity_id:"demo-intervention-01",event_type:"TAKEOVER_RECORDED",occurred_at:"2026-12-24T10:44:00+05:30",summary:"A synthetic operator takeover is recorded for this case.",actor:{type:"OPERATOR",ref:"OPS-••07"},attributes:{status:"ACTIVE"}},
 {id:"demo-timeline-04",source:"ACTION",source_entity_id:"demo-action-01",event_type:"ACTION_ACCEPTED_BY_TMS",occurred_at:"2026-12-24T10:45:00+05:30",summary:"The sample reattempt Action is marked accepted by the TMS. This does not confirm delivery.",actor:{type:"SYSTEM",ref:null},attributes:{action_type:"REATTEMPT",action_status:"ACCEPTED"}},
 {id:"demo-timeline-05",source:"CUSTOMER_COMMUNICATION",source_entity_id:"demo-message-05",event_type:"CUSTOMER_REPLY_RECORDED",occurred_at:"2026-12-24T10:46:00+05:30",summary:"A synthetic customer preference appears in the transcript; no shipment change is inferred from this message.",actor:{type:"CUSTOMER",ref:null},attributes:{channel:"WEB_CHAT"}},
 {id:"demo-timeline-06",source:"RELAYX_AUDIT",source_entity_id:"demo-audit-01",event_type:"OWNERSHIP_AUDIT_RECORDED",occurred_at:"2026-12-24T10:44:00+05:30",summary:"A synthetic ownership audit event is available only to an audit-authorized operator.",actor:{type:"SYSTEM",ref:null},attributes:{event_family:"HUMAN_OWNERSHIP"}},
];
const rank:Record<TimelineSource,number>={TMS:0,CUSTOMER_COMMUNICATION:1,ACTION:2,HUMAN_INTERVENTION:3,RELAYX_AUDIT:4};
const sortEvents=(items:FixtureEvent[])=>[...items].sort((a,b)=>a.occurred_at.localeCompare(b.occurred_at)||rank[a.source]-rank[b.source]||a.source_entity_id.localeCompare(b.source_entity_id)||a.id.localeCompare(b.id));
const clone=<T,>(value:T):T=>structuredClone(value);
const delay=()=>new Promise<void>(resolve=>setTimeout(resolve,60));

/** Explicit local fixture. audit:read filters audit events only, never operational sources. */
export async function getMockCaseTimeline(
 conversationId:string,
 canReadAudit=false,
 cursor:string|null=null,
 limit=50,
):Promise<CaseTimelineResponse>{
 await delay();
 if(!Number.isInteger(limit)||limit<1||limit>100)throw new Error("Invalid timeline page size.");
 if(cursor!==null&&(!/^(0|[1-9][0-9]*)$/.test(cursor)||Number(cursor)>FIXTURE.length))throw new Error("Invalid timeline cursor.");
 const all=conversationId==="demo-conversation-1042"?sortEvents(FIXTURE.filter(e=>canReadAudit||e.source!=="RELAYX_AUDIT")):[];
 const offset=cursor===null?0:Number(cursor);
 const page=all.slice(offset,offset+limit);
 const next=offset+page.length<all.length?String(offset+page.length):null;
 return {items:clone(page.map(({source_entity_id,...event})=>event)),page:{next_cursor:next,limit,has_more:next!==null},request_id:"mock-timeline-001"};
}
export async function getMockCaseMilestones(conversationId:string):Promise<CaseMilestone[]>{
 const result=await getMockCaseTimeline(conversationId,false,null,100);
 const events=result.items;
 const contacted=events.some(e=>e.source==="CUSTOMER_COMMUNICATION"&&e.event_type==="MESSAGE_DELIVERED");
 const recovery=events.some(e=>e.source==="ACTION"&&e.event_type==="ACTION_ACCEPTED_BY_TMS");
 const resolved=events.some(e=>e.source==="TMS"&&e.event_type==="DELIVERY_RESOLVED");
 const rescued=events.some(e=>e.source==="TMS"&&e.event_type==="DELIVERY_COMPLETED");
 return [
  {label:"Contacted",state:contacted?"CONFIRMED_IN_FIXTURE":"NOT_YET_KNOWN",detail:contacted?"A web-chat delivery event exists in this fixture.":"No authoritative web-chat delivery event is present."},
  {label:"Recovery secured",state:recovery?"CONFIRMED_IN_FIXTURE":"NOT_YET_KNOWN",detail:recovery?"The fixture records a TMS-accepted recovery Action; delivery is not implied.":"No TMS-accepted recovery Action is present."},
  {label:"Resolved",state:resolved?"CONFIRMED_IN_FIXTURE":"NOT_YET_KNOWN",detail:resolved?"The fixture records an authoritative resolved outcome.":"No final TMS resolution evidence is present."},
  {label:"Rescued",state:rescued?"CONFIRMED_IN_FIXTURE":"NOT_YET_KNOWN",detail:rescued?"The fixture records confirmed delivery.":"No completed-delivery evidence is present."},
 ];
}
