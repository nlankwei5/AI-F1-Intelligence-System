import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { api } from '../lib/api'
import type { Race, SessionListItem, Team } from '../lib/types'

export function Setup() {
  const nav = useNavigate()
  const [seasons, setSeasons] = useState<number[]>([])
  const [year, setYear] = useState(2024)
  const [races, setRaces] = useState<Race[] | null>(null)
  const [round, setRound] = useState<number | null>(null)
  const [teams, setTeams] = useState<Team[] | null>(null)
  const [team, setTeam] = useState<string | null>(null)
  const [speed, setSpeed] = useState(30)
  const [pause, setPause] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)
  const [recent, setRecent] = useState<SessionListItem[]>([])

  useEffect(() => {
    api.seasons().then(setSeasons).catch((e) => setError(e.message))
    api.sessions().then(setRecent).catch(() => undefined)
  }, [])
  useEffect(() => {
    api.races(year).then(setRaces).catch((e) => setError(e.message))
  }, [year])
  useEffect(() => {
    if (round != null) api.teams(year, round).then(setTeams).catch((e) => setError(e.message))
  }, [year, round])

  const pickYear = (y: number) => {
    setRaces(null); setRound(null); setTeams(null); setTeam(null); setError(null); setYear(y)
  }
  const pickRound = (r: number) => {
    if (r === round) return
    setTeams(null); setTeam(null); setError(null); setRound(r)
  }

  const start = async () => {
    if (round == null || !team) return
    setStarting(true)
    try {
      const s = await api.createSession({ year, round, team }, speed, pause)
      nav(`/sessions/${s.id}`)
    } catch (e) {
      setError((e as Error).message)
      setStarting(false)
    }
  }

  const race = races?.find((r) => r.round === round)
  return (
    <div style={{ maxWidth: 1100, margin: '0 auto', padding: '32px 20px' }} className="stack">
      <div>
        <h1 style={{ fontSize: 28 }}>Pit Wall</h1>
        <p className="muted" style={{ margin: '6px 0 0', maxWidth: 680 }}>
          Pick a team and a real race. The race replays as it happened; your two cars follow your calls.
          The models project every option. You make the decision.
        </p>
      </div>

      {error && <div className="error-box">{error}</div>}

      <section className="panel stack">
        <div className="spread">
          <h3>1 · Race</h3>
          <select value={year} onChange={(e) => pickYear(Number(e.target.value))} aria-label="Season">
            {seasons.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
        {!races ? (
          <div className="row muted"><span className="spinner" /> Loading the {year} calendar…</div>
        ) : !races.length ? (
          <div className="empty">No completed races yet in {year}.</div>
        ) : (
          <>
          <div className="faint" style={{ fontSize: 12 }}>
            Races without ✓ download on first use. Formula 1's timing archive now needs an F1 TV account for that
            (F1_USERNAME / F1_PASSWORD, see the README).
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(190px, 1fr))', gap: 8 }}>
            {races.map((r) => (
              <button key={r.round} className="btn" onClick={() => pickRound(r.round)}
                style={{ textAlign: 'left', padding: '8px 10px', borderColor: r.round === round ? 'var(--accent)' : undefined,
                  background: r.round === round ? 'rgba(51,140,237,0.14)' : undefined }}>
                <div className="spread" style={{ gap: 6 }}>
                  <span style={{ fontWeight: 600 }}>{r.name.replace(' Grand Prix', ' GP')}</span>
                  {r.cached && <span className="faint" style={{ fontSize: 11 }} title="Race data already downloaded">✓ downloaded</span>}
                </div>
                <div className="faint" style={{ fontSize: 12 }}>R{r.round} · {r.location} · {r.date}</div>
              </button>
            ))}
          </div>
          </>
        )}
      </section>

      {round != null && (
        <section className="panel stack">
          <h3>2 · Team {race ? `· ${race.name}` : ''}</h3>
          {!teams ? (
            <div className="row muted"><span className="spinner" /> Loading the grid (the first load of a race can take a minute)…</div>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 8 }}>
              {teams.map((t) => (
                <button key={t.name} className="btn" onClick={() => setTeam(t.name)}
                  style={{ textAlign: 'left', padding: '10px 12px', borderLeft: `4px solid ${t.color}`,
                    borderColor: t.name === team ? 'var(--accent)' : undefined, background: t.name === team ? 'rgba(51,140,237,0.14)' : undefined }}>
                  <div style={{ fontWeight: 600 }}>{t.name}</div>
                  <div className="faint" style={{ fontSize: 12 }}>
                    {t.drivers.map((d) => `${d.abbr} (P${d.grid ?? '-'})`).join(' · ')}
                  </div>
                </button>
              ))}
            </div>
          )}
        </section>
      )}

      {team && (
        <section className="panel spread wrap">
          <div className="row" style={{ gap: 18 }}>
            <h3>3 · Run</h3>
            <label className="row">
              Speed
              <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
                {[1, 5, 10, 30, 60, 120].map((s) => <option key={s} value={s}>{s}×</option>)}
              </select>
            </label>
            <label className="row">
              <input type="checkbox" checked={pause} onChange={(e) => setPause(e.target.checked)} />
              Pause the race when a call is needed
            </label>
          </div>
          <button className="btn primary" onClick={start} disabled={starting}>
            {starting ? 'Starting…' : `Take the ${team} pit wall →`}
          </button>
        </section>
      )}

      {!!recent.length && (
        <section className="panel">
          <h3>Recent sessions</h3>
          <table>
            <tbody>
              {recent.slice(0, 8).map((s) => (
                <tr key={s.id}>
                  <td><Link to={`/sessions/${s.id}`}>{s.title}</Link></td>
                  <td className="muted num">lap {s.current_step}/{s.total_steps || '-'}</td>
                  <td><span className="tag">{s.status.replace('_', ' ')}</span></td>
                  <td className="faint num" style={{ textAlign: 'right' }}>{new Date(s.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  )
}
