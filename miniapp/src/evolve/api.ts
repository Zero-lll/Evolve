import { apiRequest } from '../core/request'

type Source = 'text' | 'voice' | 'voice_edited'
type Fragment = {
  attribution?: 'extra'
  resolution?: Resolution
  topic: string
  operation?: string
  kind: 'semantic' | 'episodic' | 'procedural'
  date: string
  evidence: string
  fields: Record<string, string | number | boolean | number[] | null>
  ttl_days?: number
  previous_text?: string
  valid_until: string | null
  replaces?: string
}

type Assistant = {mode:string;model?:string;output?:{answer:string;choice:string|null;intent:string;events:string[]}}
export type Resolution = {action:'append'|'correct'|'separate'|'planned';target?:string;version:string}
export type Preview = {
  conflict?:{can_plan?:boolean;version:string;rows:Array<{id:string;label:string}>}
  assistant?:Assistant
  events: Fragment[]
  questions: string[]
  proposal_id: string | null
  version?: number
  expires_at?: string
}

export type Memory = Fragment & {
  memory_id: string
  version: number
  status: 'active' | 'expired'
  source: Source | 'proposal'
  confirmed_at: string
  source_event_id: string
  replaces_id: string | null
  session_id?: string
  weight_log_id?: string
}

export type Advice = {
  assistant?:Assistant
  journal: Array<{ id: string; type: string; date: string; text: string }>
  reply: string
  evidence: Array<{ memory_id: string; text: string; date: string; topic: string }>
  history: Array<{ session_id: string; exercise_id: string; exercise: string; date: string; sets: number; reps: number }>
  action: 'suggest' | 'answer' | 'clarify' | 'safe_stop' | 'refuse'
  proposal: { id: string; version: number } | null
  reflection: { status: 'unverified'; text: string } | null
}

export type Dashboard = {
  today: string
  plan: string | null
  weekday: number
  duration_weeks: number
  days_per_week: number
  goal: string | null
  pending: string | null
  exercises: Array<{ name: string; day: number; sets: number; reps: string; rest: number }>
}

export type Discovery = {
  kind: string; version: string; choice: string; status: string; confidence: number
  movement?: string; support: string[]; against: string[]; executed: number; n: number; expires: string
}
export type Insights = {
  learning?: { enabled: boolean; items: Discovery[]; movements?: Record<string,string> }
  outcomes?: Array<{id:string;before:number;after:number;week:string}>
  start: string; through: string; weeks: number[]; average: number; sample: number; confidence: string
  completion_pct: number | null; target: number | null; suggested: number | null; training_days: number[]
  linked_days: number; fully_executed_days: number; fingerprint: string; patterns: string[]
  weight_delta: number | null
  performance: Array<{ exercise: string; samples: number; peak_kg: number; first_kg: number; latest_kg: number }>
  profile: Array<{ id: string; text: string; date: string; topic: string; source: string; version: number }>
  timeline: Array<{ id: string; text: string; date: string; kind: string }>
  decisions: { accepted: number; rejected: number; observed: number }
}

export type ExerciseLine = { id:string; name:string; sets:number; reps:string; rest:number; weight:number|null }
type Daily = {
  date:string; theme:string; cap:number|null; minutes:number; items:ExerciseLine[]; base:ExerciseLine[]
  running:boolean; done:boolean; locked:boolean; override:string|null; why:string; estimate:number; sources:string[]
  proposal:{action:string;reason:string;items:ExerciseLine[]}
}
export type Roll = {
  base:{id:string}|null; weekday:number; active_session:string|null; paused_actions:string[]
  auto_enabled: boolean | null
  assistant?: Assistant
  rhythm_result?:string|null
  candidates:Array<{id:string;day:string;observed_dates?:string[];action_type:string;reason:string;affected_dates:string[];original_plan:Record<string,ExerciseLine[]>;proposed_plan:Record<string,ExerciseLine[]>}>
  revision:string; week:Daily[]; tomorrow:Daily; next_training:Daily|null; muted:boolean; trial:boolean
  blocked:boolean; follow:string|null; preferred:string|null; weekly:number|null
  history:Array<{id:string;automatic?:string;date:string;days:string[];at:string;reason:string;valid:boolean;executed:boolean;completion?:{status:'complete'|'partial'|'unknown';planned:number;matched:number;issues:string[]}|null;undoable:boolean;before:Record<string,ExerciseLine[]>;after:Record<string,ExerciseLine[]>}>
}
export type AiPermission = {policy:string;revision:string;available:boolean;allowed:boolean}
export const evolveApi = {
  permission:()=>apiRequest<AiPermission>('/evolve/ai-permission'),
  setPermission:(allow:boolean,s:AiPermission)=>apiRequest<AiPermission>('/evolve/ai-permission',{method:'PUT',data:{allow,policy:s.policy,revision:s.revision}}),
  captureStatus:(id:string)=>apiRequest<{status:string;version:number}>('/evolve/preview/'+encodeURIComponent(id)+'/status'),
  weeklySummary:()=>apiRequest<Assistant>('/evolve/weekly/summary',{method:'POST',timeout:75000}),
  rolling: () => apiRequest<Roll>('/evolve/rolling'),
  seen: (day:string) => apiRequest('/evolve/trial/seen',{method:'POST',query:{day}}),
  trial: () => apiRequest<Record<string,unknown>>('/evolve/trial'),
  change: (data:{day:string;action:string;candidate_id?:string;target?:string;limit?:number;revision:string;request_id:string}) =>
    apiRequest<Roll>('/evolve/rolling',{method:'POST',data}),
  learn: (action:string,kind?:string,version?:string,choice?:string) =>
    apiRequest<{ok:boolean}>('/evolve/learning',{method:'POST',data:{action,kind:kind?.startsWith('swap_')?'swap':kind,version,choice,movement:kind?.startsWith('swap_')?kind:undefined}}),
  insights: (about=false) => apiRequest<Insights>('/evolve/insights',{query:{about}}),
  weekly: (fingerprint:string,keepDays:number[],requestId:string) => apiRequest<{id:string}>('/evolve/weekly',{
    method:'POST',data:{fingerprint,keep_days:keepDays,request_id:requestId}
  }),
  dashboard: () => apiRequest<Dashboard>('/evolve/dashboard'),
  transcribe: (wav: ArrayBuffer) => apiRequest<{ text: string; source: 'voice' }>(
    '/evolve/transcribe', { method: 'POST', contentType: 'audio/wav', data: wav, timeout: 30000 }
  ),
  voiceStart: (flow: string) => apiRequest<void>('/evolve/voice-start', {method: 'POST',data: {flow}}),
  preview: (text: string, source: Source = 'text', replaceId?: string, asNote = false, flow?: string, duration?: number, resolution?:Resolution, extra=false) => apiRequest<Preview>(
    '/evolve/preview', { timeout:75000, method: 'POST', data: { text, source, ...(extra?{extra_session:true}:{}), ...(resolution ? {resolution} : {}), replace_id: replaceId, as_note: asNote, ...(flow ? {flow, duration_ms: duration} : {}) } }
  ),
  decide: (id: string, version: number, action: 'confirm' | 'reject', autoAdjust=false) =>
    apiRequest<{ status: 'applied' | 'rejected'; memory_ids?: string[]; adjustment?: {day:string;source:string}; planning_question?:string; planning_review?:{day:string;candidate_id:string}; adjustment_skipped?:string }>(
      '/evolve/preview/' + encodeURIComponent(id) + '/decision',
      { timeout:75000, method: 'POST', data: { action, expected_version: version, ...(autoAdjust?{auto_adjust:true}:{}) } }
    ),
  searchMemories: (keyword:string,offset:number,includeExpired:boolean) => apiRequest<Memory[]>(
    '/evolve/memories/search',{method:'POST',data:{keyword,offset,include_expired:includeExpired}}
  ),
  memories: (offset = 0, includeExpired = false) => apiRequest<Memory[]>(
    '/evolve/memories', { query: { offset, include_expired: includeExpired } }
  ),
  erase: (memory: Memory) => apiRequest<void>(
    '/evolve/memories/' + encodeURIComponent(memory.memory_id),
    { method: 'DELETE', query: { version: memory.version } }
  ),
  coach: (question: string, propose = false, ref?: Advice['history'][number]) => apiRequest<Advice>(
    '/evolve/coach', { timeout:75000, method: 'POST', data: {
      question, propose, reference_session_id: ref?.session_id, reference_exercise_id: ref?.exercise_id
    } }
  )
}
