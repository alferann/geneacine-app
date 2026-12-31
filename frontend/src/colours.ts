/** What gives its colour to an ancestor, and the soft colours made from the tokens of app.css. */

export const COLOURINGS = {
  branch: 'Par grand-parent',
  place: 'Par lieu de naissance',
  origin: 'Par origine',
  proof: 'Par solidité',
}
export type Colouring = keyof typeof COLOURINGS

/** The name of each legend, and what is said once under it. */
export const LEGENDS: Record<Colouring, { label: string; note: string }> = {
  branch: { label: 'Couleurs des grands-parents', note: 'Chaque parent prend la moitié de son enfant.' },
  place: { label: 'Couleurs des lieux de naissance', note: 'D’après la naissance ou le baptême.' },
  origin: { label: 'Couleurs des origines', note: 'Estimation d’après les lieux, pas la génétique.' },
  proof: { label: 'Couleurs de la solidité', note: 'Trait rouge : le premier lien qui casse.' },
}

/** What a legend says of one colour. */
export interface Entry {
  name: string
  tint: Tint
}

/** The names of two tokens, and how much of the second there is, in percent. */
export interface Tint {
  token: string
  towards?: string
  by?: number
}

export function cssOf({ token, towards = '--ink', by = 0 }: Tint): string {
  return by ? `color-mix(in srgb, var(${token}), var(${towards}) ${by}%)` : `var(${token})`
}

const KEPT = 'couleurs'

/** What was chosen last in this browser. */
export function readColouring(): Colouring {
  try {
    const kept = localStorage.getItem(KEPT)
    if (kept !== null && Object.hasOwn(COLOURINGS, kept)) return kept as Colouring
  } catch {
    // A browser may refuse to keep anything.
  }
  return 'branch'
}

export function keepColouring(colouring: Colouring): void {
  try {
    localStorage.setItem(KEPT, colouring)
  } catch {
    // It holds until the page is closed.
  }
}
