import { gap, lapTime, seriesColor } from '../lib/format'
import type { TowerRow } from '../lib/types'
import { Tyre } from './Tyre'

export function TimingTower({ rows, teamDrivers }: { rows: TowerRow[]; teamDrivers: string[] }) {
  if (!rows.length) return <div className="empty">Waiting for the first lap…</div>
  return (
    <table className="num tower">
      <thead>
        <tr>
          <th>Pos</th>
          <th>Driver</th>
          <th style={{ textAlign: 'right' }}>Int</th>
          <th style={{ textAlign: 'right' }}>Leader</th>
          <th>Tyre</th>
          <th style={{ textAlign: 'right' }}>Last</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => {
          const mine = r.ghost
          return (
            <tr key={r.driver} style={mine ? { background: 'rgba(51,140,237,0.08)' } : undefined}>
              <td style={{ width: 34, fontWeight: 600 }}>{r.status === 'OUT' ? 'OUT' : r.position}</td>
              <td>
                <span className="row" style={{ gap: 6 }}>
                  <span style={{ width: 3, height: 14, background: r.color, borderRadius: 2 }} />
                  <span style={{ fontWeight: mine ? 700 : 500 }}>{r.driver}</span>
                  {mine && (
                    <span className="dot" style={{ background: seriesColor(teamDrivers, r.driver), width: 7, height: 7 }} />
                  )}
                  {r.status === 'PIT' && <span className="tag">Pit</span>}
                </span>
              </td>
              <td style={{ textAlign: 'right' }}>
                {r.status === 'LAPPED' ? '+1 lap' : r.position === 1 ? 'Leader' : gap(r.interval)}
              </td>
              <td style={{ textAlign: 'right' }} className="muted">
                {r.position === 1 || r.status !== 'RUN' && r.status !== 'PIT' ? '' : gap(r.gap_leader)}
              </td>
              <td>
                <span className="row" style={{ gap: 4 }}>
                  <Tyre compound={r.compound} size={18} />
                  <span className="muted" style={{ fontSize: 12 }}>{r.tyre_age != null ? Math.round(r.tyre_age) : ''}</span>
                </span>
              </td>
              <td style={{ textAlign: 'right' }} className="muted">{lapTime(r.last_lap)}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
