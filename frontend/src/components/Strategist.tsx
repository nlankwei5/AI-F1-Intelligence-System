import { useEffect, useRef, useState } from 'react'

import { api } from '../lib/api'
import type { ChatItem } from '../lib/types'

const SUGGESTIONS = ['Should we pit this lap?', 'Who is the biggest threat behind us?', 'How are the tyres holding up?']

export function Strategist({ sessionId }: { sessionId: string }) {
  const [items, setItems] = useState<ChatItem[]>([])
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => {
    api.chat(sessionId).then(setItems).catch(() => undefined)
  }, [sessionId])
  useEffect(() => {
    end.current?.scrollIntoView({ block: 'nearest' })
  }, [items])

  const ask = async (question: string) => {
    if (!question.trim()) return
    setBusy(true)
    setQ('')
    try {
      const item = await api.ask(sessionId, question)
      setItems((prev) => [...prev, item])
    } catch (e) {
      setItems((prev) => [...prev, { id: Date.now(), question, response: (e as Error).message, status: 'error', created_at: '' }])
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="stack">
      <div className="stack" style={{ maxHeight: 260, overflowY: 'auto', gap: 10 }}>
        {!items.length && <div className="faint" style={{ fontSize: 13 }}>Ask about the race. Answers use only the live numbers.</div>}
        {items.map((i) => (
          <div key={i.id} className="stack" style={{ gap: 4, fontSize: 13 }}>
            <div style={{ alignSelf: 'flex-end', background: 'var(--surface-3)', padding: '6px 10px', borderRadius: 8 }}>{i.question}</div>
            <div style={{ color: 'var(--text-secondary)' }}>
              {i.status !== 'complete' && <span className="tag" style={{ marginRight: 6 }}>no AI</span>}
              {i.response}
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>
      <div className="row wrap">
        {SUGGESTIONS.map((s) => (
          <button key={s} className="btn small" disabled={busy} onClick={() => ask(s)}>{s}</button>
        ))}
      </div>
      <form className="row" onSubmit={(e) => { e.preventDefault(); void ask(q) }}>
        <input type="text" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask the strategist…" style={{ flex: 1 }} disabled={busy} />
        <button className="btn" disabled={busy || !q.trim()}>{busy ? <span className="spinner" /> : 'Ask'}</button>
      </form>
    </div>
  )
}
