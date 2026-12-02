import { useMemo, useState } from 'react'
import {
  CartesianGrid, Line, LineChart, ReferenceArea, ReferenceDot, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'

import { compoundHex, lapTime, seriesColor, title } from '../lib/format'
import type { CarState, LapRow, Snapshot, TelemetryPoint } from '../lib/types'

const AXIS = { stroke: '#474747', tick: { fill: '#9c9c9c', fontSize: 11 }, tickLine: false }
const GRID = { stroke: '#303030', strokeDasharray: '0', vertical: false }

type Row = Record<string, number | string | null>

/** Neutralised laps (SC/VSC/red), shaded recessively behind lap-indexed charts. */
function neutralSpans(rows: LapRow[]) {
  const spans: { from: number; to: number; label: string }[] = []
  for (const r of rows) {
    const neutral = ['SC', 'VSC', 'VSC_ENDING', 'RED'].includes(r.track)
    const last = spans[spans.length - 1]
    if (!neutral) continue
    const label = r.track.startsWith('VSC') ? 'VSC' : r.track
    if (last && last.to === r.lap - 1 && last.label === label) last.to = r.lap
    else spans.push({ from: r.lap, to: r.lap, label })
  }
  return spans
}

function Legend({ items }: { items: { label: string; color: string; dashed?: boolean }[] }) {
  return (
    <div className="legend">
      {items.map((i) => (
        <span key={i.label}>
          <span className={`swatch-line ${i.dashed ? 'dashed' : ''}`} style={{ borderColor: i.color }} />
          {i.label}
        </span>
      ))}
    </div>
  )
}

function Tip({ active, payload, label, fmt, prefix = 'Lap' }: {
  active?: boolean
  payload?: { name: string; value: number | null; color: string; dataKey: string }[]
  label?: number
  fmt: (v: number) => string
  prefix?: string
}) {
  if (!active || !payload?.length) return null
  return (
    <div className="chart-tip num">
      <div className="tip-title">{prefix} {label}</div>
      {payload.filter((p) => p.value != null).map((p) => (
        <div key={p.dataKey} className="row" style={{ gap: 6 }}>
          <span className="dot" style={{ background: p.color, width: 8, height: 8 }} />
          <span style={{ minWidth: 90 }}>{p.name}</span>
          <span>{fmt(p.value as number)}</span>
        </div>
      ))}
    </div>
  )
}

/** Small text label at the last point of a series (direct labelling, ≤ 4 series). */
function endLabel(text: string, color: string, lastIndex: number) {
  return (props: { x?: number | string; y?: number | string; index?: number }) =>
    props.index === lastIndex && props.x != null && props.y != null ? (
      <text x={Number(props.x) + 6} y={Number(props.y)} dy={4} fill="#efefef" fontSize={11}>
        <tspan fill={color}>●</tspan> {text}
      </text>
    ) : <g />
}

export function LapTimeChart({ laps, teamDrivers }: { laps: Record<string, LapRow[]>; teamDrivers: string[] }) {
  const { data, domain, spans } = useMemo(() => {
    const byLap = new Map<number, Row>()
    const clean: number[] = []
    for (const d of teamDrivers) {
      for (const r of laps[d] ?? []) {
        const row = byLap.get(r.lap) ?? { lap: r.lap }
        row[d] = r.lap_time
        row[`${d}_real`] = r.real_lap_time
        byLap.set(r.lap, row)
        if (r.track === 'GREEN' && !r.pitted && r.lap > 1 && r.lap_time) clean.push(r.lap_time)
      }
    }
    clean.sort((a, b) => a - b)
    const lo = clean.length ? clean[0] - 0.4 : 'auto'
    const hi = clean.length ? clean[Math.floor(clean.length * 0.95)] + 1.0 : 'auto'
    const first = teamDrivers.map((d) => laps[d] ?? []).find((l) => l.length) ?? []
    return { data: [...byLap.values()].sort((a, b) => (a.lap as number) - (b.lap as number)), domain: [lo, hi], spans: neutralSpans(first) }
  }, [laps, teamDrivers])

  if (!data.length) return <div className="empty">Lap times appear after lap 1.</div>
  const last = data.length - 1
  return (
    <div>
      <Legend
        items={teamDrivers.flatMap((d) => [
          { label: `${d} (you)`, color: seriesColor(teamDrivers, d) },
          { label: `${d} (real)`, color: seriesColor(teamDrivers, d), dashed: true },
        ])}
      />
      <ResponsiveContainer width="100%" height={220}>
        <LineChart data={data} margin={{ top: 8, right: 64, bottom: 0, left: 0 }}>
          <CartesianGrid {...GRID} />
          {spans.map((s) => (
            <ReferenceArea key={s.from} x1={s.from} x2={s.to} fill="#fbb315" fillOpacity={0.07} ifOverflow="hidden"
              label={{ value: s.label, fill: '#9c9c9c', fontSize: 10, position: 'insideTop' }} />
          ))}
          <XAxis dataKey="lap" type="number" domain={['dataMin', 'dataMax']} {...AXIS} />
          <YAxis domain={domain as [number, number]} allowDataOverflow tickFormatter={(v: number) => v.toFixed(1)} width={44} {...AXIS} />
          <Tooltip content={<Tip fmt={lapTime} />} cursor={{ stroke: '#9c9c9c', strokeWidth: 1 }} />
          {teamDrivers.flatMap((d) => [
            <Line key={`${d}_real`} dataKey={`${d}_real`} name={`${d} real`} stroke={seriesColor(teamDrivers, d)}
              strokeWidth={1.5} strokeDasharray="4 3" dot={false} isAnimationActive={false} connectNulls strokeOpacity={0.7} />,
            <Line key={d} dataKey={d} name={`${d} you`} stroke={seriesColor(teamDrivers, d)} strokeWidth={2}
              dot={false} activeDot={{ r: 4, stroke: '#14171c', strokeWidth: 2 }} isAnimationActive={false} connectNulls
              label={endLabel(d, seriesColor(teamDrivers, d), last)} />,
          ])}
        </LineChart>
      </ResponsiveContainer>
      <div className="faint" style={{ fontSize: 11 }}>Pit and safety-car laps run off the top of the scale. Shaded: SC/VSC.</div>
    </div>
  )
}

export function PositionChart({
  rows, teamDrivers, fieldSize, height = 220,
}: { rows: Record<string, { lap: number; position: number | null; real_position: number | null; track?: string }[]>; teamDrivers: string[]; fieldSize: number; height?: number }) {
  const data = useMemo(() => {
    const byLap = new Map<number, Row>()
    for (const d of teamDrivers) {
      for (const r of rows[d] ?? []) {
        const row = byLap.get(r.lap) ?? { lap: r.lap }
        row[d] = r.position
        row[`${d}_real`] = r.real_position
        byLap.set(r.lap, row)
      }
    }
    return [...byLap.values()].sort((a, b) => (a.lap as number) - (b.lap as number))
  }, [rows, teamDrivers])
  if (!data.length) return <div className="empty">Positions appear after lap 1.</div>
  const last = data.length - 1
  return (
    <div>
      <Legend
        items={teamDrivers.flatMap((d) => [
          { label: `${d} (you)`, color: seriesColor(teamDrivers, d) },
          { label: `${d} (real)`, color: seriesColor(teamDrivers, d), dashed: true },
        ])}
      />
      <ResponsiveContainer width="100%" height={height}>
        <LineChart data={data} margin={{ top: 8, right: 64, bottom: 0, left: 0 }}>
          <CartesianGrid {...GRID} />
          <XAxis dataKey="lap" type="number" domain={['dataMin', 'dataMax']} {...AXIS} />
          <YAxis reversed domain={[1, fieldSize]} allowDecimals={false} ticks={[1, 5, 10, 15, 20].filter((t) => t <= fieldSize)}
            tickFormatter={(v: number) => `P${v}`} width={36} {...AXIS} />
          <Tooltip content={<Tip fmt={(v) => `P${v}`} />} cursor={{ stroke: '#9c9c9c', strokeWidth: 1 }} />
          {teamDrivers.flatMap((d) => [
            <Line key={`${d}_real`} type="stepAfter" dataKey={`${d}_real`} name={`${d} real`} stroke={seriesColor(teamDrivers, d)}
              strokeWidth={1.5} strokeDasharray="4 3" dot={false} isAnimationActive={false} connectNulls strokeOpacity={0.7} />,
            <Line key={d} type="stepAfter" dataKey={d} name={`${d} you`} stroke={seriesColor(teamDrivers, d)} strokeWidth={2}
              dot={false} activeDot={{ r: 4, stroke: '#14171c', strokeWidth: 2 }} isAnimationActive={false} connectNulls
              label={endLabel(d, seriesColor(teamDrivers, d), last)} />,
          ])}
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

const CLIFF_K = 0.02

/** Modelled time cost of each compound by tyre age, with your cars placed on their curves. */
export function DegChart({ snapshot, teamDrivers }: { snapshot: Snapshot; teamDrivers: string[] }) {
  const tyres = snapshot.models?.tyres
  const cars = Object.values(snapshot.cars ?? {}) as CarState[]
  const compounds = ['SOFT', 'MEDIUM', 'HARD'].concat(cars.some((c) => c.compound === 'INTERMEDIATE') ? ['INTERMEDIATE'] : [])
  const maxAge = 45
  const effect = (c: string, age: number) => {
    const m = tyres?.[c]
    if (!m) return null
    const cliff = Math.max(0, age - m.life)
    return m.offset + m.slope * age + CLIFF_K * cliff * cliff
  }
  const data = Array.from({ length: maxAge + 1 }, (_, age) => {
    const row: Row = { age }
    for (const c of compounds) row[c] = effect(c, age)
    return row
  })
  if (!tyres) return null
  return (
    <div>
      <Legend items={compounds.map((c) => ({ label: `${title(c)} (${tyres[c].laps_observed} laps seen)`, color: compoundHex(c) }))} />
      <ResponsiveContainer width="100%" height={200}>
        <LineChart data={data} margin={{ top: 8, right: 70, bottom: 0, left: 0 }}>
          <CartesianGrid {...GRID} />
          <XAxis dataKey="age" type="number" domain={[0, maxAge]} {...AXIS} />
          <YAxis domain={[-1, 3]} allowDataOverflow tickFormatter={(v: number) => `${v > 0 ? '+' : ''}${v.toFixed(1)}s`} width={44} {...AXIS} />
          <Tooltip content={<Tip fmt={(v) => `${v >= 0 ? '+' : ''}${v.toFixed(2)}s`} prefix="Tyre age" />} cursor={{ stroke: '#9c9c9c' }} />
          {compounds.map((c) => (
            <Line key={c} dataKey={c} name={title(c)} stroke={compoundHex(c)} strokeWidth={2} dot={false} isAnimationActive={false}
              label={endLabel(title(c), compoundHex(c), maxAge)} />
          ))}
          {cars.filter((c) => c.compound && effect(c.compound, c.tyre_age) != null).map((c, i, all) => {
            // cars on the same tyre at the same age share one point: label it once
            const twin = all.findIndex((o) => o.compound === c.compound && Math.round(o.tyre_age) === Math.round(c.tyre_age))
            const names = all.filter((o) => o.compound === c.compound && Math.round(o.tyre_age) === Math.round(c.tyre_age)).map((o) => o.driver)
            return (
              <ReferenceDot key={c.driver} x={Math.min(c.tyre_age, maxAge)} y={effect(c.compound, c.tyre_age) as number} r={5}
                fill={seriesColor(teamDrivers, c.driver)} stroke="#14171c" strokeWidth={2}
                label={twin === i ? { value: names.join(' · '), position: 'top', fill: '#efefef', fontSize: 11 } : undefined}
                ifOverflow="extendDomain" />
            )
          })}
        </LineChart>
      </ResponsiveContainer>
      <div className="faint" style={{ fontSize: 11 }}>
        Lap time cost vs. a fresh medium, learned live from this race (shrunk towards priors until enough laps are seen).
        Tyre age on the x-axis, in laps.
      </div>
    </div>
  )
}

export function SpeedTrace({
  telemetry, teamDrivers,
}: { telemetry: Record<string, { lap: number; points: TelemetryPoint[] }>; teamDrivers: string[] }) {
  const [picked, setPicked] = useState<string | null>(null)
  const driver = picked && teamDrivers.includes(picked) ? picked : teamDrivers[0]
  const trace = telemetry[driver]
  const color = seriesColor(teamDrivers, driver)
  return (
    <div>
      <div className="spread" style={{ marginBottom: 6 }}>
        <span className="muted" style={{ fontSize: 12 }}>
          {trace ? `${driver} speed, lap ${trace.lap} (live)` : 'Waiting for telemetry…'}
        </span>
        <div className="seg">
          {teamDrivers.map((d) => (
            <button key={d} className={d === driver ? 'on' : ''} onClick={() => setPicked(d)}>{d}</button>
          ))}
        </div>
      </div>
      <ResponsiveContainer width="100%" height={140}>
        <LineChart data={trace?.points ?? []} margin={{ top: 4, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid {...GRID} />
          <XAxis dataKey="distance" type="number" domain={[0, 'dataMax']} tickFormatter={(v: number) => `${(v / 1000).toFixed(1)}km`} {...AXIS} />
          <YAxis domain={[0, 360]} ticks={[0, 100, 200, 300]} width={36} {...AXIS} />
          <Tooltip content={<Tip fmt={(v) => `${Math.round(v)} km/h`} prefix="Distance (m)" />} cursor={{ stroke: '#9c9c9c' }} />
          <Line dataKey="speed" name="Speed" stroke={color} strokeWidth={2} dot={false} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
