/** What /api/ancestry answers, and how to talk about it to the user. */

export type Role = 'father' | 'mother'
export type Proof = 'prouve' | 'connu' | 'probable' | 'recit' | 'sans_source'

export interface Link {
  /** The index of the parent in `people`. */
  person: number
  proof: Proof
  adopted?: true
}

export interface Person {
  id: string
  sex: 'F' | 'M' | 'X' | 'U'
  given?: string
  call?: string
  surname?: string
  years: string
  /** Another number each time that their portrait changes. */
  portrait?: number
  /** The document that it is cut from. */
  photo?: string
  father?: Link
  mother?: Link
  /** Which of their unknown parents have a candidate. */
  possible?: Partial<Record<Role, true>>
}

export interface Ancestry {
  /** The person at the centre of the whole tree. */
  you: string | null
  /** Those asked for: the centre first, then all of their ancestors. */
  people: Person[]
  /** Whom to put at the centre, when the tree does not say it. */
  choices: Person[]
}

export const PROOFS: Record<Proof, string> = {
  prouve: 'prouvé',
  connu: 'connu par vous',
  probable: 'probable',
  recit: 'connu par un récit',
  sans_source: 'sans source',
}

/** Whether a link is strong enough for the chain of proofs. */
export function holds(proof: Proof): boolean {
  return proof === 'prouve' || proof === 'connu' || proof === 'probable'
}

export const NAMELESS = 'Nom inconnu'
/** How many trees write a name that nobody knows. */
const UNKNOWN = '?'

/** One half may stay unknown, "? Aubin": it says that somebody looked for it. */
export function fullName(person: Pick<Person, 'given' | 'surname'>): string {
  const parts = [person.given, person.surname].filter(Boolean)
  return parts.every((part) => part === UNKNOWN) ? NAMELESS : parts.join(' ')
}

/** The given name used every day: the call name, else the first one. */
export function usualName(person: Person): string {
  const usual = person.call || person.given?.split(/\s+/)[0] || ''
  return usual === UNKNOWN ? '' : usual
}

/** The name from the longest to the shortest: "Marie Zoé Aubin", "M. Aubin". */
export function shorterNames(person: Person): string[] {
  const usual = usualName(person)
  if (!usual || !person.surname) return [fullName(person)]
  // Other spellings are often noted after it: "Aubin (ou Aubain)".
  const surname = person.surname.replace(/\s*\(.*/, '') || person.surname
  const initials = usual
    .split('-')
    .map((part) => `${[...part][0] ?? ''}.`)
    .join('-')
  return [fullName(person), `${usual} ${surname}`, `${initials} ${surname}`]
}

export function initials(person: Person): string {
  return [usualName(person), person.surname?.split(/\s+/).at(-1)]
    .map((name) => (name && name !== UNKNOWN ? [...name][0].toUpperCase() : ''))
    .join('')
}

/** "de Paul", "d’Anne". */
export function of(name: string): string {
  return /^[aeiouyhœæàâäéèêëîïôöùûü]/i.test(name) ? `d’${name}` : `de ${name}`
}

const KINSHIP = {
  F: ['mère', 'grand-mère'],
  M: ['père', 'grand-père'],
  X: ['parent', 'grand-parent'],
  U: ['parent', 'grand-parent'],
}

/** "arrière-grand-mère", for a person of this generation; the centre is the first. */
export function kinship(sex: Person['sex'], generation: number, side: Role): string {
  const [parent, grandparent] = KINSHIP[sex]
  if (generation === 2) return parent
  if (generation === 3) {
    const end = sex === 'F' ? 'le' : ''
    return `${grandparent} ${side === 'father' ? 'paternel' : 'maternel'}${end}`
  }
  const way = side === 'father' ? 'côté paternel' : 'côté maternel'
  if (generation <= 5) return `${'arrière-'.repeat(generation - 3)}${grandparent}, ${way}`
  // Nobody counts five times "arrière".
  return `ancêtre à la ${generation}e génération, ${way}`
}
