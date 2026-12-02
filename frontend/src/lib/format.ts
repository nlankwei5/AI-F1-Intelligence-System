import type { Compound } from './types'

export function lapTime(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return '-'
  const m = Math.floor(seconds / 60)
  const s = seconds - m * 60
  return m ? `${m}:${s.toFixed(3).padStart(6, '0')}` : s.toFixed(3)
}

export function gap(seconds: number | null | undefined, plus = true): string {
  if (seconds == null || !Number.isFinite(seconds)) return '-'
  return `${plus && seconds >= 0 ? '+' : ''}${seconds.toFixed(1)}s`
}

export function pct(x: number | null | undefined): string {
  return x == null ? '-' : `${Math.round(x * 100)}%`
}

export function signed(x: number | null | undefined, unit = 's', digits = 1): string {
  if (x == null || !Number.isFinite(x)) return '-'
  if (Math.abs(x) < 10 ** -digits / 2) return `±0${unit}`
  return `${x > 0 ? '+' : '−'}${Math.abs(x).toFixed(digits)}${unit}`
}

const COMPOUND_VAR: Record<string, string> = {
  SOFT: 'var(--soft)', MEDIUM: 'var(--medium)', HARD: 'var(--hard)', INTERMEDIATE: 'var(--inter)', WET: 'var(--wet)',
}
const COMPOUND_HEX: Record<string, string> = {
  SOFT: '#e8002d', MEDIUM: '#ffd12e', HARD: '#f0f0ec', INTERMEDIATE: '#43b02a', WET: '#0067ad',
}

export const compoundColor = (c: Compound | null | undefined) => COMPOUND_VAR[c ?? ''] ?? 'var(--text-tertiary)'
export const compoundHex = (c: Compound | null | undefined) => COMPOUND_HEX[c ?? ''] ?? '#6e737b'
export const compoundLetter = (c: Compound | null | undefined) =>
  ({ SOFT: 'S', MEDIUM: 'M', HARD: 'H', INTERMEDIATE: 'I', WET: 'W' } as Record<string, string>)[c ?? ''] ?? '?'
export const title = (s: string) => s.charAt(0) + s.slice(1).toLowerCase()

export const SERIES = ['#338ced', '#e76624']
export const seriesColor = (teamDrivers: string[] | undefined, driver: string) =>
  SERIES[Math.max(0, (teamDrivers ?? []).indexOf(driver))] ?? SERIES[0]

export const TRACK_LABEL: Record<string, string> = {
  GREEN: 'Green flag', YELLOW: 'Yellow flag', SC: 'Safety car', VSC: 'Virtual SC', VSC_ENDING: 'VSC ending', RED: 'Red flag',
}
export const TRACK_ICON: Record<string, string> = { GREEN: '●', YELLOW: '▲', SC: '■', VSC: '◆', VSC_ENDING: '◇', RED: '✖' }
