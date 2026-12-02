import { useParams } from 'react-router-dom'

import { DegChart, LapTimeChart, PositionChart, SpeedTrace } from '../components/Charts'
import { CarCard } from '../components/CarCard'
import { DecisionCard } from '../components/DecisionPanel'
import { Debrief } from '../components/Debrief'
import { EventFeed } from '../components/EventFeed'
import { SessionHeader } from '../components/SessionHeader'
import { Strategist } from '../components/Strategist'
import { TimingTower } from '../components/TimingTower'
import { TrackMap } from '../components/TrackMap'
import { useSession } from '../lib/useSession'

export function PitWall() {
  const { id = '' } = useParams()
  const { state } = useSession(id)
  const { session, snapshot } = state

  if (state.error && !session) return <div style={{ padding: 24 }}><div className="error-box">{state.error}</div></div>
  if (!session) return <div style={{ padding: 24 }} className="row muted"><span className="spinner" /> Loading session…</div>

  const teamDrivers = session.meta.team_drivers ?? session.entities.filter((e) => e.controlled).map((e) => e.key)
  const fieldSize = session.meta.drivers?.length ?? 20
  const pending = Object.values(state.recs)
    .filter((r) => r.status === 'pending')
    .sort((a, b) => teamDrivers.indexOf(a.entity) - teamDrivers.indexOf(b.entity))
  const finished = session.status === 'finished'
  const live = !['finished', 'failed'].includes(session.status)
  const lap = snapshot?.lap ?? session.current_step

  return (
    <div style={{ padding: 16, maxWidth: 1680, margin: '0 auto' }} className="stack">
      <SessionHeader session={session} snapshot={snapshot} connected={state.connected} />
      {session.status === 'failed' && <div className="error-box">This session stopped: {session.error}</div>}
      {session.status === 'loading' && (
        <div className="panel row muted"><span className="spinner" /> Loading timing and telemetry from FastF1. The first load of a race takes a minute; after that it is cached.</div>
      )}

      {finished && state.debrief && (
        <Debrief sessionId={id} debrief={state.debrief} teamDrivers={teamDrivers} fieldSize={fieldSize} />
      )}

      {live && pending.map((rec) => (
        <DecisionCard key={rec.id} rec={rec} sessionId={id} teamDrivers={teamDrivers} lap={lap}
          paused={session.status === 'awaiting_decision'} briefing={state.briefings[rec.id]} fieldSize={fieldSize} />
      ))}

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(360px, 380px) minmax(0, 1fr) minmax(320px, 400px)', gap: 12, alignItems: 'start' }}>
        <div className="panel">
          <h3>Timing</h3>
          <TimingTower rows={snapshot?.tower ?? []} teamDrivers={teamDrivers} />
        </div>

        <div className="stack" style={{ gap: 12 }}>
          {snapshot?.cars && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 12 }}>
              {teamDrivers.map((d) => snapshot.cars[d] && (
                <CarCard key={d} car={snapshot.cars[d]} sessionId={id} teamDrivers={teamDrivers} lap={lap} disabled={!live} />
              ))}
            </div>
          )}
          <div className="panel">
            <h3>Lap times</h3>
            <LapTimeChart laps={state.laps} teamDrivers={teamDrivers} />
          </div>
          <div className="panel">
            <h3>Position</h3>
            <PositionChart rows={state.laps} teamDrivers={teamDrivers} fieldSize={fieldSize} />
          </div>
          {snapshot?.models && (
            <div className="panel">
              <div className="spread" style={{ marginBottom: 10 }}>
                <h3>Tyre model</h3>
                <span className="muted num" style={{ fontSize: 12 }}>
                  Pit loss {snapshot.models.pit_loss.green.toFixed(1)}s green · {snapshot.models.pit_loss.under_sc.toFixed(1)}s under SC
                  ({snapshot.models.pit_loss.observed_stops} stops seen)
                </span>
              </div>
              <DegChart snapshot={snapshot} teamDrivers={teamDrivers} />
            </div>
          )}
        </div>

        <div className="stack" style={{ gap: 12 }}>
          <div className="panel">
            <h3>Track</h3>
            <TrackMap outline={session.meta.circuit_outline ?? []} telemetry={state.telemetry} teamDrivers={teamDrivers} />
            <SpeedTrace telemetry={state.telemetry} teamDrivers={teamDrivers} />
          </div>
          <div className="panel">
            <h3>Strategist</h3>
            <Strategist sessionId={id} />
          </div>
          <div className="panel">
            <h3>Race feed</h3>
            <EventFeed events={state.events} />
          </div>
        </div>
      </div>
    </div>
  )
}
