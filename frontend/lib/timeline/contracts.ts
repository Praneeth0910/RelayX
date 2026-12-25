export type TimelineSource="TMS"|"CUSTOMER_COMMUNICATION"|"ACTION"|"HUMAN_INTERVENTION"|"RELAYX_AUDIT";
export type TimelineActorType="SYSTEM"|"CUSTOMER"|"OPERATOR";
export interface CaseTimelineEvent{
 id:string;source:TimelineSource;event_type:string;occurred_at:string;summary:string;
 actor:{type:TimelineActorType;ref:string|null};attributes:Record<string,string|number|boolean|null>;
}
export interface CaseTimelineResponse{
 items:CaseTimelineEvent[];
 page:{next_cursor:string|null;limit:number;has_more:boolean};
 request_id:string;
}
export type CaseMilestoneState="CONFIRMED_IN_FIXTURE"|"NOT_YET_KNOWN";
export interface CaseMilestone{label:"Contacted"|"Recovery secured"|"Resolved"|"Rescued";state:CaseMilestoneState;detail:string;}
