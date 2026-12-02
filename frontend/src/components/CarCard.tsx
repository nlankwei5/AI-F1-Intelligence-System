import { useState } from 'react'

import { api } from '../lib/api'
import { gap, lapTime, seriesColor, title } from '../lib/format'
import type { CarState, Compound } from '../lib/types'
import { Tyre } from './Tyre'

const DRY: Compound[] = ['SOFT', 'MEDIUM', 'HARD']
const WET: Compound[] = ['INTERMEDIATE', 'WET']

export function CarCard({
  car, sessionId, teamDrivers, disabled, lap,
}: { car: CarState; sessionId: string; teamDrivers: string[]; disabled: boolean; lap: number }) {
  const [compound, setCompound] = useState<Compound>('HARD')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const color = seriesColor(teamDrivers, car.driver)

  const act = async (action: Parameters<typeof api.act>[2]) => {
    setBusy(true)
    setError(null)
    try {
      await api.act(sessionId, car.driver, action)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const wear = car.tyre_life ? Math.min(1, car.tyre_age / car.tyre_life) : 0
  const wearColor = wear > 0.9 ? 'var(--critical)' : wear > 0.7 ? 'var(--warning)' : 'var(--good)'
  const delta = car.position && car.real_position ? car.real_position - car.position : null
  const locked = disabled || busy || car.retired

  return (
    <div className="panel stack" style={{ borderTop: `3px solid ${color}`, gap: 12 }}>
      <div className="spread">
        <div>
          <div className="row" style={{ gap: 8 }}>
            <span className="dot" style={{ background: color }} />
            <h2>{car.name}</h2>
          </div>
          <div className="faint" style={{ fontSize: 12 }}>
            {car.retired
              ? 'Retired'
              : car.control === 'user'
                ? `Your strategy since lap ${car.took_control_lap}`
                : 'Mirroring the real team until you make a call'}
          </div>
        </div>
        <div style={{ textAlign: 'right' }}>
          <div className="num" style={{ fontSize: 30, fontWeight: 700, lineHeight: 1 }}>P{car.position ?? '-'}</div>
          <div className="faint num" style={{ fontSize: 12 }}>
            real P{car.real_position ?? '-'}
            {delta != null && delta !== 0 && (
              <span style={{ color: delta > 0 ? 'var(--good-text)' : '#ff8e8e', marginLeft: 4 }}>
                {delta > 0 ? `▲${delta}` : `▼${-delta}`}
              </span>
            )}
          </div>
        </div>
      </div>

      <div className="num" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 8, fontSize: 13 }}>
        <div>
          <div className="faint" style={{ fontSize: 11 }}>Ahead</div>
          {car.ahead ? `${car.ahead} ${gap(car.gap_ahead)}` : 'Leading'}
        </div>
        <div>
          <div className="faint" style={{ fontSize: 11 }}>Behind</div>
          {car.behind ? `${car.behind} ${gap(car.gap_behind)}` : '-'}
        </div>
        <div>
          <div className="faint" style={{ fontSize: 11 }}>Last lap</div>
          {lapTime(car.last_lap_time)}
        </div>
      </div>

      <div className="row" style={{ gap: 10 }}>
        <Tyre compound={car.compound} size={28} />
        <div style={{ flex: 1 }}>
          <div className="spread" style={{ fontSize: 12 }}>
            <span>{title(car.compound)} · {Math.round(car.tyre_age)} laps</span>
            <span className="faint">~{car.tyre_life ? Math.round(car.tyre_life) : '-'} lap life</span>
          </div>
          <div style={{ height: 6, background: 'var(--surface-3)', borderRadius: 3, marginTop: 4 }}>
            <div style={{ width: `${wear * 100}%`, height: '100%', background: wearColor, borderRadius: 3 }} />
          </div>
        </div>
      </div>

      <div className="row wrap" style={{ gap: 6, fontSize: 12 }}>
        <span className="faint">Stops:</span>
        {car.stops.length === 0 && <span className="faint">none yet</span>}
        {car.stops.map((s) => (
          <span key={s.lap} className="row" style={{ gap: 3 }}>
            L{s.lap} <Tyre compound={s.from} size={14} />→<Tyre compound={s.to} size={14} />
          </span>
        ))}
      </div>

      {car.pending_pit ? (
        <div className="spread" style={{ background: 'rgba(51,140,237,0.12)', padding: '8px 10px', borderRadius: 8 }}>
          <span className="row">
            Box at end of lap {car.pending_pit.lap} for <Tyre compound={car.pending_pit.compound} size={18} />
          </span>
          <button className="btn small" disabled={locked} onClick={() => act({ type: 'cancel_pit' })}>Cancel</button>
        </div>
      ) : (
        <div className="row">
          <select value={compound} onChange={(e) => setCompound(e.target.value)} disabled={locked} aria-label="Compound">
            {[...DRY, ...WET].map((c) => <option key={c} value={c}>{title(c)}</option>)}
          </select>
          <button className="btn primary" disabled={locked} onClick={() => act({ type: 'pit', compound })}>
            Box lap {lap + 1}
          </button>
        </div>
      )}

      <div className="spread">
        <span className="faint" style={{ fontSize: 12 }}>Pace</span>
        <div className="seg" role="group" aria-label="Pace mode">
          {(['save', 'normal', 'push'] as const).map((m) => (
            <button
              key={m}
              className={car.pace_mode === m ? 'on' : ''}
              disabled={locked}
              onClick={() => car.pace_mode !== m && act({ type: 'pace', mode: m })}
              title={m === 'push' ? '−0.25s/lap, tyres wear 35% faster' : m === 'save' ? '+0.35s/lap, tyres wear 35% slower' : ''}
            >
              {title(m)}
            </button>
          ))}
        </div>
      </div>
      {error && <div className="error-box">{error}</div>}
    </div>
  )
}
