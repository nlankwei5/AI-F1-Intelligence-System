import { Link } from 'react-router-dom'

import { api } from '../lib/api'
import { TRACK_ICON, TRACK_LABEL } from '../lib/format'
import type { Session, Snapshot } from '../lib/types'

const SPEEDS = [1, 5, 10, 30, 60, 120]
const STATUS_TEXT: Record<string, string> = {
  queued: 'Queued', loading: 'Loading race data…', running: 'Live', paused: 'Paused',
  awaiting_decision: 'Waiting for your call', finished: 'Finished', failed: 'Failed',
}

export function SessionHeader({ session, snapshot, connected }: { session: Session; snapshot: Snapshot | null; connected: boolean }) {
  const ctl = (action: string, extra: Record<string, unknown> = {}) => api.control(session.id, action, extra).catch(() => undefined)
  const active = !['finished', 'failed', 'queued'].includes(session.status)
  const lap = snapshot?.lap ?? session.current_step
  const total = snapshot?.total_laps ?? session.total_steps
  const w = snapshot?.weather
  return (
    <header className="panel spread wrap" style={{ borderTop: `3px solid ${session.meta.team_color ?? 'var(--accent)'}`, gap: 16 }}>
      <div className="row" style={{ gap: 16 }}>
        <Link to="/" className="faint" style={{ fontSize: 20 }} aria-label="Back to setup">‹</Link>
        <div>
          <h1>{session.meta.event_name ?? session.title}</h1>
          <div className="muted" style={{ fontSize: 13 }}>
            {session.meta.year} · {session.meta.team ?? session.config.team} pit wall
          </div>
        </div>
      </div>
      <div className="row" style={{ gap: 18 }}>
        <div className="num" style={{ fontSize: 22, fontWeight: 700 }}>
          Lap {lap}<span className="faint" style={{ fontWeight: 400 }}>/{total || '-'}</span>
        </div>
        {snapshot?.track && (
          <span className={`status-pill ${snapshot.track}`}>{TRACK_ICON[snapshot.track]} {TRACK_LABEL[snapshot.track]}</span>
        )}
        {w?.air != null && (
          <span className="muted num" style={{ fontSize: 12 }}>
            Air {w.air}° · Track {w.track}° {w.rain ? '· Rain' : ''}
          </span>
        )}
      </div>
      <div className="row" style={{ gap: 10 }}>
        <span className="row muted" style={{ fontSize: 12 }}>
          {['loading', 'queued'].includes(session.status) && <span className="spinner" />}
          {STATUS_TEXT[session.status]}
          {!connected && <span className="tag warning">reconnecting</span>}
        </span>
        {active && (
          <>
            {session.status === 'paused' ? (
              <button className="btn primary" onClick={() => ctl('resume')}>▶ Resume</button>
            ) : (
              <button className="btn" onClick={() => ctl('pause')} disabled={session.status === 'loading'}>❚❚ Pause</button>
            )}
            <select value={session.speed} onChange={(e) => ctl('speed', { speed: Number(e.target.value) })} aria-label="Replay speed">
              {SPEEDS.map((s) => <option key={s} value={s}>{s}× speed</option>)}
            </select>
            <label className="row muted" style={{ fontSize: 12, gap: 4 }}>
              <input type="checkbox" checked={session.pause_on_decision}
                onChange={(e) => ctl('pause_on_decision', { enabled: e.target.checked })} />
              Pause for calls
            </label>
          </>
        )}
      </div>
    </header>
  )
}
