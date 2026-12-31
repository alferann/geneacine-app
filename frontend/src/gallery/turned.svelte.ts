import { keepTurn } from '../api'

/** What the server keeps since the page is open: the image has another address, or the
 * browser would show again the one it has. */
export const turned: Record<string, number> = $state({})
/** What was asked for and is not kept yet. */
const wanted: Record<string, number> = $state({})

/** How a document is shown. `known` is what the server said of it. */
export function turnOf(id: string, known = 0): number {
  return wanted[id] ?? turned[id] ?? known
}

let before: Promise<unknown> = Promise.resolve()

/** One after the other; the ones that another one already replaced are not even asked. */
export function turnTo(id: string, degrees: number): Promise<void> {
  wanted[id] = degrees
  const keeping = before.then(async () => {
    if (wanted[id] !== degrees) return
    try {
      await keepTurn(id, degrees)
      turned[id] = degrees
    } finally {
      // Refused, it is shown again as it is kept.
      if (wanted[id] === degrees) delete wanted[id]
    }
  })
  before = keeping.catch(() => {})
  return keeping
}
