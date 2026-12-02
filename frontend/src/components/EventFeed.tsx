import type { EventItem } from '../lib/types'

const ICON: Record<string, string> = { critical: '■', warning: '▲', info: '●' }
const COLOR: Record<string, string> = { critical: 'var(--critical)', warning: 'var(--warning)', info: 'var(--text-tertiary)' }

export function EventFeed({ events }: { events: EventItem[] }) {
  if (!events.length) return <div className="empty">Race events will appear here.</div>
  return (
    <div className="stack" style={{ gap: 0, maxHeight: 360, overflowY: 'auto' }}>
      {events.map((e) => (
        <div key={e.id} className="row" style={{ alignItems: 'flex-start', padding: '6px 0', borderTop: '1px solid var(--border)', fontSize: 13 }}>
          <span className="num faint" style={{ width: 30, flex: 'none' }}>L{e.step}</span>
          <span style={{ color: COLOR[e.severity], fontSize: 10, marginTop: 3 }} aria-label={e.severity}>{ICON[e.severity]}</span>
          <div>
            <div style={{ fontWeight: e.kind === 'decision' ? 600 : 400 }}>{e.title}</div>
            {e.detail && <div className="faint" style={{ fontSize: 12 }}>{e.detail}</div>}
          </div>
        </div>
      ))}
    </div>
  )
}
