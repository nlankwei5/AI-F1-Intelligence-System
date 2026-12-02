import { useMemo } from 'react'

import { seriesColor } from '../lib/format'
import type { TelemetryPoint } from '../lib/types'

/** Circuit outline with your cars at their latest telemetry position. */
export function TrackMap({
  outline, telemetry, teamDrivers,
}: {
  outline: [number, number][]
  telemetry: Record<string, { lap: number; points: TelemetryPoint[] }>
  teamDrivers: string[]
}) {
  const view = useMemo(() => {
    if (!outline.length) return null
    const xs = outline.map((p) => p[0])
    const ys = outline.map((p) => p[1])
    const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys)
    const pad = Math.max(maxX - minX, maxY - minY) * 0.06
    return { minX: minX - pad, minY: minY - pad, w: maxX - minX + 2 * pad, h: maxY - minY + 2 * pad, maxY: maxY + pad }
  }, [outline])
  if (!view) return <div className="empty">No circuit map for this race.</div>
  // SVG y grows downwards; flip so the map matches the broadcast orientation.
  const fy = (y: number) => view.maxY - y
  const path = outline.map((p, i) => `${i ? 'L' : 'M'}${p[0] - view.minX},${fy(p[1])}`).join(' ') + ' Z'
  const stroke = view.w / 90
  return (
    <>
    <svg viewBox={`0 0 ${view.w} ${view.h}`} style={{ width: '100%', height: 220 }} role="img" aria-label="Circuit map">
      <path d={path} fill="none" stroke="#303030" strokeWidth={stroke * 2.2} strokeLinejoin="round" />
      <path d={path} fill="none" stroke="#5a606a" strokeWidth={stroke * 0.6} strokeLinejoin="round" />
      {teamDrivers.map((d) => {
        const pts = telemetry[d]?.points
        const last = pts?.[pts.length - 1]
        if (!last || last.x == null || last.y == null) return null
        const x = last.x - view.minX
        const y = fy(last.y)
        return (
          <g key={d}>
            <circle cx={x} cy={y} r={stroke * 2.4} fill={seriesColor(teamDrivers, d)} stroke="#14171c" strokeWidth={stroke * 0.8} />
            <text x={x + stroke * 3.2} y={y + stroke * 1.4} fill="#efefef" fontSize={stroke * 4.2} fontWeight={600}>{d}</text>
          </g>
        )
      })}
    </svg>
    <div className="faint" style={{ fontSize: 11 }}>Car positions come from the real cars' telemetry; your strategy changes their timing, not their line.</div>
    </>
  )
}
