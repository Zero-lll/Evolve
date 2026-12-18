import { apiRequest } from '../core/request'

type Source = 'text' | 'voice' | 'voice_edited'
type Fragment = {
  topic: string
  kind: 'semantic' | 'episodic' | 'procedural'
  date: string
  evidence: string
  fields: Record<string, string | number | null>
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
  confirmed_at: string
  source_event_id: string
  replaces_id: string | null
  session_id?: string
  weight_log_id?: string
}

export type Advice = {
  reply: string
  evidence: Array<{ memory_id: string; text: string; date: string; topic: string }>
  history: Array<{ session_id: string; exercise: string; date: string; sets: number; reps: number }>
  action: 'suggest' | 'answer' | 'clarify' | 'safe_stop'
  proposal: { id: string; version: number } | null
  reflection: { status: 'unverified'; text: string } | null
}

export const evolveApi = {
  transcribe: (wav: ArrayBuffer) => apiRequest<{ text: string; source: 'voice' }>(
    '/evolve/transcribe', { method: 'POST', contentType: 'audio/wav', data: wav, timeout: 30000 }
  ),
  preview: (text: string, source: Source = 'text', replaceId?: string) => apiRequest<Preview>(
    '/evolve/preview', { method: 'POST', data: { text, source, replace_id: replaceId } }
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
  coach: (question: string, propose = false) => apiRequest<Advice>(
    '/evolve/coach', { method: 'POST', data: { question, propose } }
  )
}
