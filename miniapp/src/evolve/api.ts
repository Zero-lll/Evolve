import { apiRequest } from '../core/request'

type Source = 'text' | 'voice' | 'voice_edited'
type Fragment = {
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

export type Preview = {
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
  journal: Array<{ id: string; type: string; date: string; text: string }>
  reply: string
  evidence: Array<{ memory_id: string; text: string; date: string; topic: string }>
  history: Array<{ session_id: string; exercise_id: string; exercise: string; date: string; sets: number; reps: number }>
  action: 'suggest' | 'answer' | 'clarify' | 'safe_stop'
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

export const evolveApi = {
  dashboard: () => apiRequest<Dashboard>('/evolve/dashboard'),
  transcribe: (wav: ArrayBuffer) => apiRequest<{ text: string; source: 'voice' }>(
    '/evolve/transcribe', { method: 'POST', contentType: 'audio/wav', data: wav, timeout: 30000 }
  ),
  preview: (text: string, source: Source = 'text', replaceId?: string, asNote = false) => apiRequest<Preview>(
    '/evolve/preview', { method: 'POST', data: { text, source, replace_id: replaceId, as_note: asNote } }
  ),
  decide: (id: string, version: number, action: 'confirm' | 'reject') =>
    apiRequest<{ status: 'applied' | 'rejected'; memory_ids?: string[] }>(
      '/evolve/preview/' + encodeURIComponent(id) + '/decision',
      { method: 'POST', data: { action, expected_version: version } }
    ),
  memories: (offset = 0, includeExpired = false) => apiRequest<Memory[]>(
    '/evolve/memories', { query: { offset, include_expired: includeExpired } }
  ),
  erase: (memory: Memory) => apiRequest<void>(
    '/evolve/memories/' + encodeURIComponent(memory.memory_id),
    { method: 'DELETE', query: { version: memory.version } }
  ),
  coach: (question: string, propose = false, ref?: Advice['history'][number]) => apiRequest<Advice>(
    '/evolve/coach', { method: 'POST', data: {
      question, propose, reference_session_id: ref?.session_id, reference_exercise_id: ref?.exercise_id
    } }
  )
}
