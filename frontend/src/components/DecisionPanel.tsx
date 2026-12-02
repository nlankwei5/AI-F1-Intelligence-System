import { useState } from 'react'

import { api } from '../lib/api'
import { pct, seriesColor, signed } from '../lib/format'
import type { Option, Recommendation } from '../lib/types'
import { Tyre } from './Tyre'

/** Finishing-position distribution: one sequential hue; hover a bar for its probability. */
function Distribution({ option, fieldSize }: { option: Option; fieldSize: number }) {
  const dist = option.projection.distribution
  const max = Math.max(...Object.values(dist), 0.01)
  const positions = Array.from({ length: fieldSize }, (_, i) => i + 1)
  const [hover, setHover] = useState<number | null>(null)
  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'flex-end', gap: 2, height: 34 }} onMouseLeave={() => setHover(null)}>
        {positions.map((p) => {
          const v = dist[String(p)] ?? 0
          const inRange = p >= option.projection.p10 && p <= option.projection.p90
          return (
            <div
              key={p}
              onMouseEnter={() => setHover(p)}
              style={{ flex: 1, height: '100%', display: 'flex', alignItems: 'flex-end', cursor: 'default' }}
            >
              <div
                style={{
                  width: '100%',
                  height: v ? `${Math.max(6, (v / max) * 100)}%` : 2,
                  background: v ? (inRange ? 'var(--seq-2)' : 'var(--seq-1)') : 'var(--grid)',
                  borderRadius: '3px 3px 0 0',
                  outline: hover === p ? '1px solid var(--text-primary)' : undefined,
                }}
              />
            </div>
          )
        })}
      </div>
      <div className="spread faint num" style={{ fontSize: 10, marginTop: 2 }}>
        <span>P1</span>
        <span style={{ color: 'var(--text-secondary)' }}>
          {hover ? `P${hover}: ${pct(dist[String(hover)] ?? 0)}` : `likely P${option.projection.p10}–P${option.projection.p90}`}
        </span>
        <span>P{fieldSize}</span>
      </div>
    </div>
  )
}

function OptionCard({
  option, recommended, onChoose, busy, fieldSize,
}: { option: Option; recommended: boolean; onChoose: () => void; busy: boolean; fieldSize: number }) {
  const p = option.projection
  return (
    <div
      className="stack"
      style={{
        background: 'var(--surface-2)', borderRadius: 8, padding: 12, gap: 8,
        border: recommended ? '1px solid rgba(51,140,237,0.6)' : '1px solid var(--border)',
      }}
    >
      <div className="spread">
        <span className="row" style={{ fontWeight: 600 }}>
          {option.action.type === 'pit' && <Tyre compound={option.action.compound} size={18} />}
          {option.label}
        </span>
        {recommended && <span className="tag rec">Recommended</span>}
      </div>
      <div className="row num" style={{ gap: 14, alignItems: 'baseline' }}>
        <span style={{ fontSize: 24, fontWeight: 700 }}>P{p.median_position}</span>
        <span className="muted" style={{ fontSize: 12 }}>
          {pct(p.prob_gain)} gain · {pct(p.prob_lose)} lose
        </span>
        <span className="muted" style={{ fontSize: 12, marginLeft: 'auto' }}>
          {option.key === 'STAY_OUT' ? 'baseline' : `${signed(p.expected_time_delta)} race time`}
        </span>
      </div>
      <Distribution option={option} fieldSize={fieldSize} />
      <div style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>{option.rationale}</div>
      {!option.legal && <span className="tag critical">Breaks the two-compound rule</span>}
      <button className={`btn ${recommended ? 'primary' : ''}`} onClick={onChoose} disabled={busy}>
        Choose
      </button>
    </div>
  )
}

export function DecisionCard({
  rec, sessionId, teamDrivers, lap, paused, briefing, fieldSize,
}: {
  rec: Recommendation
  sessionId: string
  teamDrivers: string[]
  lap: number
  paused: boolean
  briefing?: { text: string; status: string }
  fieldSize: number
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const brief = briefing ?? rec.briefing
  const choose = async (key: string) => {
    setBusy(true)
    setError(null)
    try {
      await api.choose(sessionId, rec.id, key)
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  const lapsLeft = rec.expires_step - lap
  return (
    <div className="panel stack" style={{ borderLeft: `3px solid ${seriesColor(teamDrivers, rec.entity)}`, gap: 10, animation: 'pulse 2s infinite' }}>
      <div className="spread">
        <div>
          <div className="faint" style={{ fontSize: 12 }}>Lap {rec.step} · {rec.entity}</div>
          <h2>{rec.title}</h2>
        </div>
        <div style={{ textAlign: 'right', fontSize: 12 }}>
          <div className="tag">{Math.round(rec.confidence * 100)}% confidence</div>
          <div className="faint" style={{ marginTop: 4 }}>
            {paused ? 'Race paused for your call' : lapsLeft <= 1 ? 'Decide this lap' : `${lapsLeft} laps to decide`}
          </div>
        </div>
      </div>
      <div style={{ background: 'var(--surface-2)', borderRadius: 8, padding: '8px 10px', fontSize: 13 }}>
        <span className="tag" style={{ marginRight: 6 }}>{brief?.status === 'complete' ? 'AI strategist' : 'Strategist'}</span>
        {brief ? brief.text : <span className="faint">Briefing on its way… {rec.summary}</span>}
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: `repeat(${rec.options.length}, minmax(0, 1fr))`, gap: 8 }}>
        {rec.options.map((o) => (
          <OptionCard
            key={o.key}
            option={o}
            recommended={o.key === rec.recommended_key}
            busy={busy}
            onChoose={() => choose(o.key)}
            fieldSize={fieldSize}
          />
        ))}
      </div>
      <div className="faint" style={{ fontSize: 11 }}>
        Projections: {rec.options[0]?.projection ? 400 : 0} simulated races per option, same random draws for each, safety-car chance{' '}
        {pct(rec.options[0]?.projection.sc_probability)}. Confidence = share of simulations where the recommended
        option finishes at least as well as every alternative.
      </div>
      {error && <div className="error-box">{error}</div>}
    </div>
  )
}
