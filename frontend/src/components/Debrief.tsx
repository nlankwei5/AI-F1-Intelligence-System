import { useEffect, useState } from 'react'

import { api } from '../lib/api'
import { seriesColor, signed } from '../lib/format'
import type { Debrief as DebriefT, DebriefDriver, Decision, Stop } from '../lib/types'
import { PositionChart } from './Charts'
import { Tyre } from './Tyre'
import { compoundHex, compoundLetter } from '../lib/format'

/** Stint bar: one segment per stint, letter-labelled so compound is never colour-only. */
function Stints({ stops, startCompound, total, label }: { stops: Stop[]; startCompound: string; total: number; label: string }) {
  const segs: { from: number; to: number; c: string }[] = []
  let from = 1
  let c = startCompound
  for (const s of stops) {
    segs.push({ from, to: s.lap, c })
    from = s.lap + 1
    c = s.to
  }
  segs.push({ from, to: total, c })
  return (
    <div className="row" style={{ gap: 8 }}>
      <span className="faint" style={{ width: 40, fontSize: 12 }}>{label}</span>
      <div style={{ display: 'flex', gap: 2, flex: 1, height: 18 }}>
        {segs.map((s) => (
          <div key={s.from} title={`Laps ${s.from}-${s.to}: ${s.c}`}
            style={{ flex: s.to - s.from + 1, background: compoundHex(s.c), borderRadius: 4, display: 'grid', placeItems: 'center',
              color: '#0b0b0b', fontSize: 10, fontWeight: 800 }}>
            {s.to - s.from >= 3 ? `${compoundLetter(s.c)} ${s.to - s.from + 1}` : ''}
          </div>
        ))}
      </div>
    </div>
  )
}

function DriverResult({ d, r, teamDrivers, total }: { d: string; r: DebriefDriver; teamDrivers: string[]; total: number }) {
  const gained = r.positions_gained
  const start = r.lap_chart[0]?.real_compound ?? r.lap_chart[0]?.compound ?? 'MEDIUM'
  return (
    <div className="panel stack" style={{ borderTop: `3px solid ${seriesColor(teamDrivers, d)}` }}>
      <div className="spread">
        <h2>{d}</h2>
        {gained != null && (
          <span className={`tag ${gained > 0 ? 'good' : gained < 0 ? 'critical' : ''}`}>
            {gained > 0 ? `▲ ${gained} better than real` : gained < 0 ? `▼ ${-gained} worse than real` : '= matched real'}
          </span>
        )}
      </div>
      <div className="row num" style={{ gap: 28 }}>
        <div><div className="faint" style={{ fontSize: 11 }}>You</div><div style={{ fontSize: 34, fontWeight: 700 }}>{r.retired ? 'DNF' : `P${r.ghost_position}`}</div></div>
        <div><div className="faint" style={{ fontSize: 11 }}>Real team</div><div style={{ fontSize: 34, fontWeight: 700, color: 'var(--text-secondary)' }}>P{r.real_position ?? '-'}</div></div>
        <div className="muted" style={{ fontSize: 12 }}>
          {r.time_delta != null && <div>Race time vs real: {signed(r.time_delta)}</div>}
          {r.took_control_lap ? <div>Your strategy from lap {r.took_control_lap}</div> : <div>Never took control</div>}
          {r.held_up_laps > 0 && <div>Held up in traffic {r.held_up_laps} laps</div>}
        </div>
      </div>
      <Stints stops={r.ghost_stops} startCompound={start} total={total} label="You" />
      <Stints stops={r.real_stops} startCompound={start} total={total} label="Real" />
    </div>
  )
}

export function Debrief({ sessionId, debrief, teamDrivers, fieldSize }: { sessionId: string; debrief: DebriefT; teamDrivers: string[]; fieldSize: number }) {
  const [decisions, setDecisions] = useState<Decision[]>(debrief.decisions ?? [])
  useEffect(() => {
    api.debrief(sessionId).then((d) => setDecisions(d.decisions ?? [])).catch(() => undefined)
  }, [sessionId])
  const made = decisions.filter((d) => d.source !== 'timeout')
  const rows = Object.fromEntries(Object.entries(debrief.drivers).map(([d, r]) => [d, r.lap_chart]))
  return (
    <section className="stack" style={{ gap: 12 }}>
      <div className="panel">
        <h3>Debrief</h3>
        <p style={{ margin: '4px 0 0', fontSize: 16 }}>{debrief.summary}</p>
        <p className="muted" style={{ margin: '6px 0 0', fontSize: 13 }}>
          {debrief.decisions_made} calls made, {debrief.followed_recommendation} followed the recommendation.
          {debrief.calibration.scored > 0 &&
            ` Finishing position landed inside the projected range for ${debrief.calibration.within_range} of ${debrief.calibration.scored} scored calls.`}
        </p>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: 12 }}>
        {Object.entries(debrief.drivers).map(([d, r]) => (
          <DriverResult key={d} d={d} r={r} teamDrivers={teamDrivers} total={debrief.total_laps} />
        ))}
      </div>
      <div className="panel">
        <h3>Position: your strategy vs. the real one</h3>
        <PositionChart rows={rows} teamDrivers={teamDrivers} fieldSize={fieldSize} height={260} />
      </div>
      <div className="panel">
        <h3>Your calls</h3>
        {!made.length ? <div className="empty">You let the real team's strategy run.</div> : (
          <table className="num">
            <thead><tr><th>Lap</th><th>Car</th><th>Call</th><th>Source</th><th>Predicted</th><th>Outcome</th></tr></thead>
            <tbody>
              {made.map((d) => (
                <tr key={d.id}>
                  <td>{d.step}</td>
                  <td>{d.entity}</td>
                  <td>
                    <span className="row" style={{ gap: 6 }}>
                      {d.action.type === 'pit' && <Tyre compound={d.action.compound} size={16} />}
                      {d.option_key.replace('_', ' ').toLowerCase()}
                    </span>
                  </td>
                  <td>{d.source === 'manual' ? <span className="tag">manual</span> : d.followed_recommendation ? <span className="tag rec">followed</span> : <span className="tag warning">overrode</span>}</td>
                  <td>{d.predicted?.median_position ? `P${d.predicted.median_position} (P${d.predicted.p10}–P${d.predicted.p90})` : '-'}</td>
                  <td>
                    {d.outcome ? (
                      <span>
                        {d.outcome.within_prediction === true && <span style={{ color: 'var(--good-text)' }}>✓ </span>}
                        {d.outcome.within_prediction === false && <span style={{ color: '#ff8e8e' }}>✗ </span>}
                        P{d.outcome.actual.final_position ?? '-'}
                      </span>
                    ) : '-'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  )
}
