export type Compound = 'SOFT' | 'MEDIUM' | 'HARD' | 'INTERMEDIATE' | 'WET' | string

export type SessionStatus =
  | 'queued' | 'loading' | 'running' | 'paused' | 'awaiting_decision' | 'finished' | 'failed'

export interface DriverInfo {
  abbr: string
  number: string
  name: string
  team: string
  color: string
  grid: number | null
}

export interface SessionMeta {
  year?: number
  round?: number
  event_name?: string
  country?: string
  circuit?: string
  total_laps?: number
  team?: string
  team_color?: string
  team_drivers?: string[]
  drivers?: DriverInfo[]
  circuit_outline?: [number, number][]
  debrief?: Debrief
}

export interface TowerRow {
  position: number
  driver: string
  team: string
  color: string
  status: 'RUN' | 'PIT' | 'LAPPED' | 'OUT'
  gap_leader: number | null
  interval: number | null
  compound: Compound | null
  tyre_age: number | null
  stops: number | null
  ghost: boolean
  last_lap: number | null
}

export interface Stop {
  lap: number
  from: Compound
  to: Compound
  track: string
  loss?: number
}

export interface CarState {
  driver: string
  name: string
  position: number | null
  real_position: number | null
  gap_ahead: number | null
  ahead: string | null
  gap_behind: number | null
  behind: string | null
  gap_leader: number | null
  compound: Compound
  tyre_age: number
  tyre_life: number | null
  used: Compound[]
  stops: Stop[]
  pace_mode: 'push' | 'normal' | 'save'
  control: 'mirror' | 'user'
  pending_pit: { compound: Compound; lap: number } | null
  last_lap_time: number | null
  real_last_lap_time: number | null
  real_compound: Compound | null
  retired: boolean
  pace_offset: number
  took_control_lap: number | null
  held_up_laps: number
}

export interface TyreModelSummary {
  offset: number
  slope: number
  slope_sd: number
  life: number
  laps_observed: number
}

export interface Snapshot {
  lap: number
  total_laps: number
  event_name: string
  track: 'GREEN' | 'YELLOW' | 'SC' | 'VSC' | 'VSC_ENDING' | 'RED'
  weather: { air?: number; track?: number; humidity?: number; rain?: boolean; wind?: number }
  tower: TowerRow[]
  cars: Record<string, CarState>
  models: {
    tyres: Record<string, TyreModelSummary>
    pit_loss: { green: number; prior: number; observed_stops: number; under_sc: number; under_vsc: number }
    sc_per_lap: number
    field_ref: number | null
  }
}

export interface Entity {
  key: string
  label: string
  controlled: boolean
  meta: { team?: string; color?: string; number?: string; grid?: number }
}

export interface Session {
  id: string
  domain: string
  title: string
  config: { year: number; round: number; team: string }
  status: SessionStatus
  speed: number
  pause_on_decision: boolean
  current_step: number
  total_steps: number
  meta: SessionMeta
  snapshot: Snapshot | Record<string, never>
  error: string
  entities: Entity[]
  created_at: string
}

export interface SessionListItem {
  id: string
  domain: string
  title: string
  status: SessionStatus
  current_step: number
  total_steps: number
  created_at: string
}

export interface Projection {
  expected_position: number
  median_position: number
  p10: number
  p90: number
  prob_gain: number
  prob_lose: number
  distribution: Record<string, number>
  sc_probability: number
  expected_time_delta: number
  rejoin: {
    position: number
    loss: number
    behind_car?: string
    gap_to_car_ahead?: number
    ahead_of?: string
    gap_to_car_behind?: number
  } | null
}

export interface Option {
  key: string
  label: string
  action: Action
  rationale: string
  plan: { lap: number; compound: Compound }[]
  legal: boolean
  projection: Projection
}

export interface Recommendation {
  id: string
  step: number
  expires_step: number
  entity: string
  kind: string
  title: string
  summary: string
  options: Option[]
  recommended_key: string
  confidence: number
  status: 'pending' | 'decided' | 'expired' | 'superseded'
  briefing: { text: string; status: string; model: string } | null
  created_at: string
}

export interface EventItem {
  id: number
  step: number
  entity: string | null
  kind: string
  severity: 'info' | 'warning' | 'critical'
  title: string
  detail: string
}

export type Action =
  | { type: 'pit'; compound: Compound }
  | { type: 'stay_out' }
  | { type: 'cancel_pit' }
  | { type: 'pace'; mode: 'push' | 'normal' | 'save' }
  | { type: 'none' }

export interface Decision {
  id: string
  step: number
  entity: string
  recommendation: string | null
  option_key: string
  action: Action
  source: 'recommendation' | 'manual' | 'timeout'
  followed_recommendation: boolean | null
  predicted: Partial<Projection>
  applied_step: number | null
  outcome: { summary: string; within_prediction: boolean | null; actual: { final_position?: number } } | null
}

export interface LapRow {
  lap: number
  lap_time: number | null
  position: number | null
  real_position: number | null
  real_lap_time: number | null
  compound: Compound
  real_compound: Compound | null
  tyre_age: number
  pitted: boolean
  real_pitted: boolean
  pace_mode: string
  control: string
  track: string
}

export interface TelemetryPoint {
  t: number
  speed: number | null
  throttle: number | null
  brake: boolean
  gear: number | null
  rpm: number | null
  drs: boolean
  x: number | null
  y: number | null
  distance: number | null
}

export interface DebriefDriver {
  ghost_position: number | null
  real_position: number | null
  real_status: string | null
  positions_gained: number | null
  time_delta: number | null
  ghost_stops: Stop[]
  real_stops: Stop[]
  took_control_lap: number | null
  held_up_laps: number
  retired: boolean
  lap_chart: {
    lap: number
    position: number | null
    real_position: number | null
    lap_time: number | null
    real_lap_time: number | null
    compound: Compound
    real_compound: Compound | null
    track: string
  }[]
}

export interface Debrief {
  event_name: string
  team: string
  total_laps: number
  drivers: Record<string, DebriefDriver>
  decisions_made: number
  followed_recommendation: number
  calibration: { scored: number; within_range: number }
  summary: string
  decisions?: Decision[]
}

export interface Race {
  round: number
  name: string
  country: string
  location: string
  date: string
  /** timing data already downloaded: replays without an F1 TV sign-in */
  cached: boolean
}

export interface Team {
  name: string
  color: string
  drivers: { abbr: string; name: string; number: string; grid: number | null }[]
}

export interface ChatItem {
  id: number
  question: string
  response: string
  status: string
  created_at: string
}
