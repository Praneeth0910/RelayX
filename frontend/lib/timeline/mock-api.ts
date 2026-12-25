import type {OperatorConversationTimelineResponse,OperatorTimelineEvent,OperatorTimelineProgressStatus} from "./contracts";

const FIXTURE:OperatorTimelineEvent[]=[
 {id:"demo-timeline-01",source:"TMS",event_type:"NDR_RECEIVED",title:"Activity recorded",action_id:null,occurred_at:"2026-12-24T09:08:00+05:30",observed_at:"2026-12-24T09:08:02+05:30",details:{reason_code:"CUSTOMER_UNAVAILABLE"}},
 {id:"demo-timeline-02",source:"RELAYX",event_type:"ACTION_ENQUEUED",title:"Reattempt requested",action_id:"demo-action-01",occurred_at:"2026-12-24T10:32:00+05:30",observed_at:"2026-12-24T10:32:01+05:30",details:{action_type:"REATTEMPT",action_status:"PENDING"}},
 {id:"demo-timeline-03",source:"RELAYX",event_type:"OUTBOUND_MESSAGE_DELIVERED",title:"Contacted",action_id:null,occurred_at:"2026-12-24T10:34:00+05:30",observed_at:"2026-12-24T10:34:03+05:30",details:{delivery_status:"DELIVERED"}},
 {id:"demo-timeline-04",source:"RELAYX",event_type:"HUMAN_TAKEOVER_RECORDED",title:"Activity recorded",action_id:null,occurred_at:"2026-12-24T10:44:00+05:30",observed_at:"2026-12-24T10:44:00+05:30",details:{status:"HUMAN_ACTIVE"}},
 {id:"demo-timeline-05",source:"TMS",event_type:"REATTEMPT_ACCEPTED",title:"Recovery secured",action_id:"demo-action-01",occurred_at:"2026-12-24T10:45:00+05:30",observed_at:"2026-12-24T10:45:04+05:30",details:{action_type:"REATTEMPT",action_status:"ACCEPTED"}},
 {id:"demo-timeline-06",source:"AUDIT",event_type:"CONVERSATION_TAKEOVER",title:"Operator activity",action_id:null,occurred_at:"2026-12-24T10:44:00+05:30",observed_at:"2026-12-24T10:44:00+05:30",details:{before_status:"HUMAN_QUEUE",after_status:"HUMAN_ACTIVE"}},
];
const clone=<T,>(value:T):T=>structuredClone(value);
const delay=()=>new Promise<void>(resolve=>setTimeout(resolve,60));
function progress(events:OperatorTimelineEvent[]):{status:OperatorTimelineProgressStatus;label:OperatorConversationTimelineResponse["progress_label"]}{
 if(events.some(e=>e.source==="TMS"&&["SHIPMENT_DELIVERED","DELIVERY_CONFIRMED"].includes(e.event_type)))return{status:"RESCUED",label:"Rescued"};
 if(events.some(e=>e.source==="TMS"&&e.event_type==="FINAL_OUTCOME_CONFIRMED"))return{status:"RESOLVED",label:"Resolved"};
 if(events.some(e=>e.source==="TMS"&&e.event_type==="REATTEMPT_ACCEPTED"))return{status:"RECOVERY_SECURED",label:"Recovery secured"};
 if(events.some(e=>e.source==="RELAYX"&&["CUSTOMER_MESSAGE_DELIVERED","OUTBOUND_MESSAGE_DELIVERED"].includes(e.event_type)))return{status:"CONTACTED",label:"Contacted"};
 return{status:"NOT_YET_KNOWN",label:"Not yet known"};
}
/** Mirrors the current operator timeline response model without network I/O. */
export async function getMockCaseTimeline(conversationId:string,canReadAudit=false,cursor:string|null=null,limit=50):Promise<OperatorConversationTimelineResponse>{
 await delay();
 if(!Number.isInteger(limit)||limit<1||limit>100)throw new Error("Invalid timeline page size.");
 let offset=0;
 if(cursor!==null){
  const match=/^mock-cursor:(0|[1-9][0-9]*)$/.exec(cursor);
  if(!match)throw new Error("Invalid mock timeline cursor.");
  offset=Number(match[1]);
 }
 const all=(conversationId==="demo-conversation-1042"?FIXTURE:[]).filter(e=>canReadAudit||e.source!=="AUDIT")
  .sort((a,b)=>b.occurred_at.localeCompare(a.occurred_at)||b.id.localeCompare(a.id));
 const nextItems=all.slice(offset,offset+limit);
 const nextOffset=offset+nextItems.length;
 const nextCursor=nextOffset<all.length?"mock-cursor:"+nextOffset:null;
 const current=progress(all);
 return{
  conversation_id:conversationId,
  progress_status:current.status,
  progress_label:current.label,
  items:clone(nextItems),
  limit,
  next_cursor:nextCursor,
  has_more:nextCursor!==null,
  request_id:"mock-timeline-001",
 };
}
