/** Finding somebody, a place or a document in what /api/search answers. */
import { fullName, type Person } from '../ancestry'

export interface Thing {
  id: string
  label: string
  others: string[]
  /** Those it is about. */
  people: string[]
  /** A document whose file is not where the tree says. */
  missing?: boolean
}

export interface Index {
  people: (Person & { others: string[] })[]
  places: Thing[]
  documents: Thing[]
}

export interface Entry {
  kind: 'person' | 'place' | 'document'
  id: string
  label: string
  detail: string
  /** Their other names, as they are written. */
  others: string[]
  people: string[]
  missing?: boolean
  /** Whose face it shows. */
  person?: Person
  words: string[]
}

// Letters that Unicode does not take apart into a plain one and its accent.
const LETTERS: Record<string, string> = { ø: 'o', œ: 'oe', æ: 'ae', ß: 'ss', đ: 'd', ð: 'd', ł: 'l', þ: 'th', ı: 'i' }

/** The words of a text, without accents nor capitals. */
export function wordsOf(text: string): string[] {
  const plain = text
    .toLowerCase()
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .replace(/[øœæßđðłþı]/g, (letter) => LETTERS[letter])
  return plain.split(/[^\p{L}\p{N}]+/u).filter(Boolean)
}

export function readIndex(index: Index): Entry[] {
  const thing = (kind: Entry['kind']) => (one: Thing) => ({
    ...one,
    kind,
    detail: one.people.length ? `${one.people.length} personne${one.people.length > 1 ? 's' : ''}` : '',
    words: wordsOf([one.label, ...one.others].join(' ')),
  })
  return [
    ...index.people.map((one) => ({
      kind: 'person' as const,
      id: one.id,
      label: fullName(one),
      detail: one.years,
      others: one.others,
      people: [one.id],
      person: one,
      words: wordsOf([...one.others, one.years].join(' ')),
    })),
    ...index.places.map(thing('place')),
    ...index.documents.map(thing('document')),
  ]
}

/** Whether a letter wrong, missing, added or swapped with the next makes the same word. */
function near(one: string, other: string): boolean {
  let i = 0
  while (i < one.length && one[i] === other[i]) i++
  const [a, b] = [one.slice(i), other.slice(i)]
  return (
    a.slice(1) === b.slice(1) ||
    a === b.slice(1) ||
    a.slice(1) === b ||
    (a[0] === b[1] && a[1] === b[0] && a.slice(2) === b.slice(2))
  )
}

/** Shorter words have too many neighbours. */
const LONG_ENOUGH = 4
/** Only the beginning of a word, and with a fault: most of them are another word. */
const GUESS = 100

/** How far a word is from what is being typed, null when it is another word. */
function distance(typed: string, word: string): number | null {
  if (word.startsWith(typed)) return word === typed ? 0 : 1
  if (typed.length < LONG_ENOUGH || /\d/.test(typed)) return null
  if (near(typed, word)) return 3
  // One fault in the beginning of a word that is not finished.
  const cuts = [-1, 0, 1].map((more) => word.slice(0, typed.length + more))
  return cuts.some((start) => near(typed, start)) ? GUESS : null
}

function score(typed: string[], words: string[]): number | null {
  let total = 0
  for (const one of typed) {
    const found = words.map((word) => distance(one, word)).filter((far) => far !== null)
    if (!found.length) return null
    total += Math.min(...found)
  }
  return total
}

const alphabet = new Intl.Collator('fr')

/** The closest first; each word typed must be somewhere. Guesses for want of better. */
export function search(entries: Entry[], query: string): Entry[] {
  const typed = wordsOf(query)
  const found = entries
    .map((entry) => ({ entry, far: score(typed, entry.words) }))
    .filter((one): one is { entry: Entry; far: number } => one.far !== null)
  const sure = found.filter((one) => one.far < GUESS)
  return (sure.length ? sure : found)
    .sort((a, b) => a.far - b.far || alphabet.compare(a.entry.label, b.entry.label))
    .map((one) => one.entry)
}

/** The other name by which somebody was found, when the one shown does not say it. */
export function foundAs({ label, detail, others }: Entry, query: string): string | null {
  const typed = wordsOf(query)
  if (score(typed, wordsOf(`${label} ${detail}`)) !== null) return null
  return others.find((name) => score(typed, wordsOf(`${name} ${detail}`)) !== null) ?? null
}
