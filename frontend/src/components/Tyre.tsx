import { compoundColor, compoundLetter, title } from '../lib/format'
import type { Compound } from '../lib/types'

/** Compound badge: the letter carries identity; the ring colour is the F1 convention. */
export function Tyre({ compound, size = 22 }: { compound: Compound | null | undefined; size?: number }) {
  return (
    <span
      className="tyre"
      title={compound ? title(compound) : 'Unknown'}
      style={{ color: compoundColor(compound), width: size, height: size, fontSize: size * 0.45 }}
    >
      <span>{compoundLetter(compound)}</span>
    </span>
  )
}
