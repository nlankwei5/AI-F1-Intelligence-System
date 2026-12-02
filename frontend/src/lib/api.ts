import type {
  Action, ChatItem, Debrief, Decision, EventItem, LapRow, Race, Recommendation, Session,
  SessionListItem, Team,
} from './types'

export class ApiError extends Error {}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/v1${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
  })
  const body = res.status === 204 ? null : await res.json().catch(() => null)
  if (!res.ok) throw new ApiError(body?.detail ?? `${res.status} ${res.statusText}`)
  return body as T
}

const post = <T>(path: string, data: unknown) => request<T>(path, { method: 'POST', body: JSON.stringify(data) })

export const api = {
  seasons: () => request<number[]>('/f1/seasons/'),
  races: (year: number) => request<Race[]>(`/f1/races/?year=${year}`),
  teams: (year: number, round: number) => request<Team[]>(`/f1/teams/?year=${year}&round=${round}`),

  sessions: () => request<{ results: SessionListItem[] }>('/sessions/?domain=f1').then((r) => r.results),
  createSession: (config: { year: number; round: number; team: string }, speed: number, pauseOnDecision: boolean) =>
    post<Session>('/sessions/', { domain: 'f1', config, speed, pause_on_decision: pauseOnDecision }),
  session: (id: string) => request<Session>(`/sessions/${id}/`),
  events: (id: string) => request<EventItem[]>(`/sessions/${id}/events/`),
  recommendations: (id: string) => request<Recommendation[]>(`/sessions/${id}/recommendations/`),
  decisions: (id: string) => request<Decision[]>(`/sessions/${id}/decisions/`),
  laps: (id: string) => request<Record<string, LapRow[]>>(`/f1/sessions/${id}/laps/`),
  debrief: (id: string) => request<Debrief>(`/sessions/${id}/debrief/`),

  control: (id: string, action: string, extra: Record<string, unknown> = {}) =>
    post<{ status: string; speed: number }>(`/sessions/${id}/control/`, { action, ...extra }),
  choose: (id: string, recommendation: string, optionKey: string) =>
    post<Decision>(`/sessions/${id}/decide/`, { recommendation, option_key: optionKey }),
  act: (id: string, entity: string, action: Action) => post<Decision>(`/sessions/${id}/decide/`, { entity, action }),

  chat: (id: string) => request<ChatItem[]>(`/sessions/${id}/ask/`),
  ask: (id: string, question: string) => post<ChatItem>(`/sessions/${id}/ask/`, { question }),
}
