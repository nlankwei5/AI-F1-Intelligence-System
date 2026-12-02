import { useCallback, useEffect, useReducer, useRef } from 'react'

import { api } from './api'
import type {
  Debrief, EventItem, LapRow, Recommendation, Session, SessionStatus, Snapshot, TelemetryPoint,
} from './types'

export interface LiveState {
  session: Session | null
  snapshot: Snapshot | null
  recs: Record<string, Recommendation>
  events: EventItem[]
  laps: Record<string, LapRow[]>
  telemetry: Record<string, { lap: number; points: TelemetryPoint[] }>
  briefings: Record<string, { text: string; status: string }>
  debrief: Debrief | null
  connected: boolean
  error: string | null
}

type Msg =
  | { kind: 'init'; session: Session; recs: Recommendation[]; events: EventItem[]; laps: Record<string, LapRow[]> }
  | { kind: 'error'; error: string }
  | { kind: 'connected'; value: boolean }
  | { kind: 'status'; data: { status: SessionStatus; current_step: number; total_steps?: number; speed?: number; pause_on_decision?: boolean; error?: string } }
  | { kind: 'snapshot'; data: Snapshot }
  | { kind: 'event'; data: EventItem }
  | { kind: 'recommendation'; data: Recommendation }
  | { kind: 'lap'; data: { lap: number; cars: Record<string, LapRow & { time: number }> } }
  | { kind: 'telemetry'; data: { driver: string; lap: number; points: TelemetryPoint[] } }
  | { kind: 'briefing'; data: { recommendation: string; text: string; status: string } }
  | { kind: 'debrief'; data: Debrief }
  | { kind: 'decision'; data: unknown }

const initial: LiveState = {
  session: null, snapshot: null, recs: {}, events: [], laps: {}, telemetry: {}, briefings: {},
  debrief: null, connected: false, error: null,
}

function reducer(state: LiveState, msg: Msg): LiveState {
  switch (msg.kind) {
    case 'init': {
      const snap = msg.session.snapshot && 'lap' in msg.session.snapshot ? (msg.session.snapshot as Snapshot) : null
      return {
        ...state,
        session: msg.session,
        snapshot: snap,
        recs: Object.fromEntries(msg.recs.map((r) => [r.id, r])),
        events: msg.events,
        laps: msg.laps,
        debrief: msg.session.meta.debrief ?? null,
        error: null,
      }
    }
    case 'error':
      return { ...state, error: msg.error }
    case 'connected':
      return { ...state, connected: msg.value }
    case 'status':
      return state.session ? { ...state, session: { ...state.session, ...msg.data, error: msg.data.error ?? state.session.error } } : state
    case 'snapshot':
      return { ...state, snapshot: msg.data }
    case 'event':
      if (state.events.some((e) => e.id === msg.data.id)) return state
      return { ...state, events: [msg.data, ...state.events].slice(0, 300) }
    case 'recommendation':
      return { ...state, recs: { ...state.recs, [msg.data.id]: { ...state.recs[msg.data.id], ...msg.data } } }
    case 'lap': {
      const laps = { ...state.laps }
      for (const [driver, row] of Object.entries(msg.data.cars)) {
        const list = (laps[driver] ?? []).filter((r) => r.lap !== row.lap)
        laps[driver] = [...list, { ...row, tyre_age: row.tyre_age ?? (row as unknown as { age: number }).age }]
      }
      return { ...state, laps }
    }
    case 'telemetry': {
      const prev = state.telemetry[msg.data.driver]
      const points = prev && prev.lap === msg.data.lap ? [...prev.points, ...msg.data.points] : msg.data.points
      return { ...state, telemetry: { ...state.telemetry, [msg.data.driver]: { lap: msg.data.lap, points } } }
    }
    case 'briefing':
      return { ...state, briefings: { ...state.briefings, [msg.data.recommendation]: msg.data } }
    case 'debrief':
      return { ...state, debrief: msg.data }
    default:
      return state
  }
}

/** Loads a session over REST, then keeps it live over the WebSocket feed. */
export function useSession(id: string) {
  const [state, dispatch] = useReducer(reducer, initial)
  const wsRef = useRef<WebSocket | null>(null)

  const load = useCallback(async () => {
    try {
      const [session, recs, events, laps] = await Promise.all([
        api.session(id), api.recommendations(id), api.events(id), api.laps(id),
      ])
      dispatch({ kind: 'init', session, recs, events, laps })
    } catch (e) {
      dispatch({ kind: 'error', error: (e as Error).message })
    }
  }, [id])

  useEffect(() => {
    let closed = false
    let retry = 0
    let timer: ReturnType<typeof setTimeout> | undefined

    const connect = () => {
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
      const ws = new WebSocket(`${proto}://${window.location.host}/ws/sessions/${id}/`)
      wsRef.current = ws
      ws.onopen = () => {
        retry = 0
        dispatch({ kind: 'connected', value: true })
        void load() // resync anything missed while disconnected
      }
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data) as { kind: Msg['kind']; data: unknown }
        dispatch({ kind: msg.kind, data: msg.data } as Msg)
      }
      ws.onclose = () => {
        dispatch({ kind: 'connected', value: false })
        if (!closed) timer = setTimeout(connect, Math.min(1000 * 2 ** retry++, 10000))
      }
    }
    connect()
    return () => {
      closed = true
      clearTimeout(timer)
      wsRef.current?.close()
    }
  }, [id, load])

  // The page may load before the race data does (status 'loading'); once the session starts
  // streaming, its metadata (team, drivers, circuit) exists server-side, so resync once.
  const metaMissing = !!state.session && !state.session.meta?.team_drivers &&
    !['queued', 'loading', 'failed'].includes(state.session.status)
  useEffect(() => {
    if (metaMissing) void load()
  }, [metaMissing, load])

  return { state, reload: load }
}
