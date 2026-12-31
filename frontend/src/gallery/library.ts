/** What /api/documents and /api/document answer: naming, filtering and sorting it. */
import type { Route } from '../address'
import { fullName, type Person } from '../ancestry'
import { isVague, isWithin } from '../period'
import { eventName, say, type About, type Cut, type Titled } from '../person/known'

export type Kind = 'acte' | 'photo' | 'lieu' | 'autre'
/** A detail is cut out of a document: nobody chooses that it is one. */
export type Shown = Kind | 'detail'

interface Dated {
  date: string
  /** What the date is the one of, null when there is none. */
  dated: 'document' | 'citation' | 'event' | null
  /** The days it can fall between; null when open on that side. */
  from: string | null
  to: string | null
}

export interface Document extends Titled, Dated {
  /** Its title in the tree. */
  original: string
  kind: Shown
  people: string[]
  /** Those it is perhaps about: nothing says it yet. */
  leads: string[]
  /** Those that only another page of the same register names. */
  around: string[]
  places: string[]
}

export interface PlaceName {
  id: string
  label: string
}

export interface Library {
  /** False when the server was not told where the documents are. */
  folder: boolean
  people: Person[]
  places: PlaceName[]
  documents: Document[]
}

export interface Concerned extends Person {
  about: About[]
  lead: boolean
  /** Only by what another page of the same source says. */
  source: boolean
}

export interface Detail extends Titled, Dated {
  /** Its title in the tree. */
  original: string
  kind: Shown
  /** As the user turned it, in degrees, clockwise. */
  turn: number
  /** Those that can be shown, out of `all_pages`. 0 when it cannot be read, null when
   * the server cannot tell now. */
  pages: number | null
  all_pages: number | null
  people: Concerned[]
  places: PlaceName[]
  sources: { title: string; author: string; page: string; date: string; kept: string[] }[]
  notes: { type: string; text: string; preformatted: number; private: number }[]
}

export const KINDS: Record<Shown, string> = {
  acte: 'Actes et sources',
  photo: 'Photos',
  lieu: 'Lieux',
  autre: 'Autres',
  detail: 'Détails découpés',
}

/** One of them. */
export const KIND: Record<Kind, string> = { acte: 'Acte ou source', photo: 'Photo', lieu: 'Lieu', autre: 'Autre' }
export const sayKind = (kind: Shown) => (kind === 'detail' ? 'Détail découpé' : KIND[kind])

/** Where a detail comes from. */
export const sayCut = ({ title, page }: Cut) => `Découpé dans « ${title} »${page > 1 ? `, page ${page}` : ''}`

const OF = { document: '', citation: 'source : ', event: 'événement : ' }

/** Never the date of an event as if it were that of the document. */
export function whenOf({ date, dated }: Dated): string {
  return dated && date ? OF[dated] + date : ''
}

/** Why somebody is named beside a document: "Naissance, son couple". */
export function whyOf(about: About[]): string {
  const records = { person: '', name: 'son nom', child: 'le lien avec ses parents', family: 'son couple' }
  return about
    .map(({ what, lead }) => ({ name: say(records, what, eventName(what)), lead }))
    .filter(({ name }) => name)
    .map(({ name, lead }) => (lead ? `${name} (piste)` : name))
    .join(', ')
}

/** The title of the tree, when another one is shown in its place. */
export const originalOf = ({ title, original, by }: Pick<Document, 'title' | 'original' | 'by'>) =>
  by && original !== title ? original : ''

export type Filters = Pick<Route, 'who' | 'kind' | 'place' | 'since' | 'until'>

/** Those that pass every filter. A lead does not bring somebody a document. */
export function choose(documents: Document[], { who, kind, place, since, until }: Filters): Document[] {
  return documents.filter(
    (one) =>
      (who === null || one.people.includes(who)) &&
      (kind === null || one.kind === kind) &&
      (place === null || one.places.includes(place)) &&
      isWithin(one, { since, until }),
  )
}

/** How many a period leaves out only because nothing dates them, or not closely enough. */
export function countUndated(documents: Document[], filters: Filters): number {
  return choose(documents, { ...filters, since: null, until: null }).filter((one) => isVague(one, filters)).length
}

export const SORTS = { date: 'Date', titre: 'Titre', type: 'Type' }
export type Sort = keyof typeof SORTS

/** "-titre" is by title, from Z to A. Anything unknown is by date. */
export function readSort(said: string | null): { by: Sort; down: boolean } {
  const down = said?.startsWith('-') ?? false
  const name = said?.slice(down ? 1 : 0) ?? ''
  return Object.hasOwn(SORTS, name) ? { by: name as Sort, down } : { by: 'date', down: false }
}

const alphabet = new Intl.Collator('fr', { numeric: true })

/** Those that the open one is among, to go from one to the next: those of the person
 * whose panel is open, or else those of the gallery, or else all of them. */
export function aroundOf(id: string, documents: Document[], shown: Document[], person: string | null): Document[] {
  const theirs = documents.filter(
    // Their panel only has whole documents.
    (one) => person !== null && !one.cut && [one.people, one.leads, one.around].some((all) => all.includes(person)),
  )
  const all = [sortBy(theirs, null), shown]
  return all.find((some) => some.some((one) => one.id === id)) ?? sortBy(documents, null)
}

/** What has no date is last, in both directions. */
export function sortBy(documents: Document[], said: string | null): Document[] {
  const { by, down } = readSort(said)
  const day = (one: Document) => one.from ?? one.to ?? ''
  const titles = (a: Document, b: Document) => alphabet.compare(a.title, b.title)
  const days = (a: Document, b: Document) =>
    Number(!day(a)) - Number(!day(b)) || (down ? -1 : 1) * (day(a) < day(b) ? -1 : day(a) > day(b) ? 1 : 0)
  const kinds = (a: Document, b: Document) => alphabet.compare(KINDS[a.kind], KINDS[b.kind])
  const order = {
    date: days,
    titre: (a: Document, b: Document) => (down ? -1 : 1) * titles(a, b),
    type: (a: Document, b: Document) => (down ? -1 : 1) * kinds(a, b),
  }[by]
  return [...documents].sort((a, b) => order(a, b) || titles(a, b) || (a.id < b.id ? -1 : 1))
}

export interface Choice {
  id: string
  name: string
  count: number
}

/** What can be chosen in a filter, with how many documents it gives beside the other
 * filters. What is chosen is always there, even when it gives nothing. */
export function choicesOf(
  { documents, people, places }: Library,
  filters: Filters,
): { who: Choice[]; kind: Choice[]; place: Choice[] } {
  const count = (name: 'who' | 'kind' | 'place', of: (one: Document) => string[]) => {
    const chosen = filters[name]
    const found = new Map<string, number>(chosen === null ? [] : [[chosen, 0]])
    for (const one of choose(documents, { ...filters, [name]: null })) for (const key of of(one)) found.set(key, (found.get(key) ?? 0) + 1)
    return found
  }
  const who = count('who', (one) => one.people)
  const kind = count('kind', (one) => [one.kind])
  const place = count('place', (one) => one.places)
  const named = (counts: Map<string, number>, names: [string, string][]) =>
    names.flatMap(([id, name]) => (counts.has(id) ? [{ id, name, count: counts.get(id)! }] : []))
  const inOrder = (choices: Choice[]) => choices.sort((a, b) => alphabet.compare(a.name, b.name))
  return {
    who: inOrder(named(who, people.map((one) => [one.id, fullName(one) + (one.years && `, ${one.years}`)]))),
    kind: named(kind, Object.entries(KINDS)),
    place: inOrder(named(place, places.map((one) => [one.id, one.label]))),
  }
}
