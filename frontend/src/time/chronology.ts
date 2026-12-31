/** What /api/chronology answers: whom to follow in it, and its stories among its facts. */
import type { Person, Proof } from '../ancestry'
import { centuryOf } from '../map/migrations'
import { isVague, isWithin, type Bounded, type Period } from '../period'
import { roleName, type Titled } from '../person/known'

/** A quotation mark, or what has a space before it in French, never goes alone to another line. */
export const glue = (text: string): string => text.replaceAll('« ', '«\u00a0').replace(/ (?=[»:;?!])/g, '\u00a0')

/** A text is a sentence of ours; an object comes from the tree and is shown as it is. */
export type Piece =
  | string
  | { person: number; text: string }
  | { place: number; text: string }
  | { said: string }
  | { type: string }

export interface Member extends Person {
  /** The grandparents that they are tied through, 0 to 3 as in the fan. */
  branches: number[]
  parents: number[]
  /** The index of the link that makes their place in the family uncertain. */
  doubt: number | null
}

export interface Event extends Bounded {
  id: string
  type: string
  date: string
  /** Where it goes in time. */
  day: string | null
  place: number | null
  description: string
  proof: Proof
  people: { person: number; role: string }[]
  citations: number[]
  documents: number[]
  /** Does not agree with another version of the fact. */
  other?: true
}

export interface Story {
  /** One, or two for a couple. */
  people: number[]
  day: string
  doubt: number | null
  sentences: { event: number; pieces: Piece[] }[]
}

export interface Citation {
  source: number
  page: string
  doubtful: boolean
  documents: number[]
}

/** Elsewhere in it, a number is a place in one of these lists. */
export interface Chronology {
  centre: number | null
  /** How many people of the tree nothing ties to the family. */
  apart: number
  /** How many stories are too long to be there: their facts are. */
  untold: number
  people: Member[]
  doubts: { proof: Proof; pieces: Piece[] }[]
  branches: { at: number; person: number }[]
  places: { id: string; label: string }[]
  events: Event[]
  /** Each is its versions, the best one first. */
  facts: number[][]
  undated: number[][]
  stories: Story[]
  citations: Citation[]
  sources: { id: string; title: string; documents: number[] }[]
  documents: Titled[]
}

/** Who is followed: a branch, or somebody with their ancestors and their descendants.
 * Null for everybody; nobody when they are not of the family. */
export function follow({ people, branches }: Chronology, id: string | null): Set<number> | null {
  if (id === null) return null
  const start = people.findIndex((one) => one.id === id)
  if (start < 0) return new Set()
  // Cousins who married can have the same grandparent on two sides.
  const sides = branches.filter(({ person }) => person === start)
  if (sides.length) return new Set(people.flatMap((one, i) => (sides.some(({ at }) => one.branches.includes(at)) ? [i] : [])))
  const children: number[][] = people.map(() => [])
  people.forEach(({ parents }, i) => parents.forEach((parent) => children[parent].push(i)))
  const found = new Set([start])
  for (const next of [(i: number) => people[i].parents, (i: number) => children[i]]) {
    const way = new Set([start])
    // It grows meanwhile.
    for (const one of way) for (const other of next(one)) way.add(other)
    for (const one of way) found.add(one)
  }
  return found
}

export type Item = { key: string } & ({ versions: Event[] } | { story: Story })

/** The century of what has no date. */
export const UNDATED = 0

export interface Section {
  century: number
  facts: number
  items: Item[]
}

/** Down the time: each fact once, and each story after the first of its facts that is there. */
export function descend(found: Chronology, followed: Set<number> | null, period: Period): Section[] {
  const { events } = found
  const sections: Section[] = []
  /** Where each event is told: the order of its fact. */
  const told = new Map<number, number>()
  const shown = [...found.facts, ...found.undated].filter((fact) =>
    fact.some((at) => isOf(events[at], followed) && isWithin(events[at], period)),
  )
  shown.forEach((fact, order) => fact.forEach((at) => told.set(at, order)))

  const after = new Map<number, Story[]>()
  for (const story of found.stories) {
    if (followed && !story.people.some((one) => followed.has(one))) continue
    const first = story.sentences.reduce((least, { event }) => Math.min(least, told.get(event) ?? Infinity), Infinity)
    if (first === Infinity) continue
    const those = after.get(first)
    if (those) those.push(story)
    else after.set(first, [story])
  }

  shown.forEach((fact, order) => {
    const versions = fact.map((at) => events[at])
    const { day, id } = versions[0]
    const century = day === null ? UNDATED : centuryOf(Number(day.slice(0, 4)))
    if (sections.at(-1)?.century !== century) sections.push({ century, facts: 0, items: [] })
    const section = sections.at(-1)!
    section.facts++
    section.items.push({ key: id, versions })
    for (const story of after.get(order) ?? [])
      section.items.push({ key: ['recit', ...story.people.map((one) => found.people[one].id)].join('~'), story })
  })
  return sections
}

const isOf = ({ people }: Event, followed: Set<number> | null) =>
  followed === null || people.some(({ person, role }) => followed.has(person) && roleName(role) === null)

/** How many facts the years leave out only for want of a date. */
export const countVague = ({ events, facts, undated }: Chronology, followed: Set<number> | null, period: Period) =>
  [...facts, ...undated].filter(([first]) => isOf(events[first], followed) && isVague(events[first], period)).length

/** The day of an item, to find one's way back to the same year. */
export const dayOf = (item: Item) => ('story' in item ? item.story.day : item.versions[0].day)

/** The pictures of the very record of an event, then those of the event itself, each once. */
export function picturesOf({ citations, documents }: Chronology, event: Event): Titled[] {
  const all = [...event.citations.flatMap((at) => citations[at].documents), ...event.documents]
  return [...new Set(all)].map((at) => documents[at])
}

/** A thumbnail cannot tell the reader about a missing record or an unreliable source. */
export function needsDetails(found: Chronology, event: Event): boolean {
  return event.citations.some((at) => {
    const { doubtful, documents } = found.citations[at]
    return doubtful || !documents.some((id) => !found.documents[id].missing)
  })
}

/** The picture that says all there is about an event. Null when there is more to say, or no picture. */
export function onlyPicture(found: Chronology, event: Event): Titled | null {
  const [first, ...others] = picturesOf(found, event)
  return first && !others.length && !needsDetails(found, event) ? first : null
}
