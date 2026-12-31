/** What /api/migrations answers: choosing it by years, gathering it in lines and saying it. */
import { fullName, type Person, type Proof } from '../ancestry'
import type { Tint } from '../colours'
import { isVague, isWithin, type Bounded, type Period } from '../period'
import { project, shortName, type Place } from './places'

export interface Known extends Bounded {
  id: string
  type: string
  /** The index of its place. */
  place: number
  date: string
  proof: Proof
  /** Another act, as sure, says another region. */
  contested?: true
}

/** Two places, and the days between which somebody went from one to the other. */
export interface Trip extends Bounded {
  person: number
  /** The indexes of the two events. */
  start: number
  end: number
  /** The grandparents that it comes through, 0 to 3 as in the fan. */
  branches: number[]
  /** From the birth of this parent to that of `person`; without it, inside the life of one. */
  parent?: number
  /** What the link of the two is worth. */
  proof?: Proof
  adopted?: true
}

/** Where a line stops being followed: the birth of this person cannot be put on the map. */
export interface Cut {
  person: number
  /** The last one before the hole, with a birth on the map: their child, or `before`, their parent. */
  last: number
  birth: number
  before: boolean
  why: 'nothing' | 'lead' | 'place' | 'unmapped'
  place: number | null
  generation: number
  branches: number[]
}

export interface Branch {
  at: number
  person: number
  generations: number
  /** How many generations have nobody whose birth is on the map. */
  empty: number
  people: number
  unplaced: number
  furthest: { person: number; birth: number; generation: number } | null
}

export interface Migrations {
  people: Person[]
  places: Omit<Place, 'names'>[]
  events: Known[]
  trips: Trip[]
  cuts: Cut[]
  branches: Branch[]
}

/** All the trips of one kind from one place to another: one line on the map. */
export interface Line {
  key: string
  from: Migrations['places'][number]
  to: Migrations['places'][number]
  /** Inside a life, not from one generation to the next. */
  life: boolean
  trips: Trip[]
}

const when = ({ from, to }: Bounded) => from ?? to ?? '9'

/** The lines of these years, those with the most trips first. */
export function gatherLines({ places, events, trips }: Migrations, period: Period): Line[] {
  const found = new Map<string, Line>()
  for (const trip of trips) {
    if (!isWithin(trip, period)) continue
    const [from, to] = [places[events[trip.start].place], places[events[trip.end].place]]
    const life = trip.parent === undefined
    const key = [life ? 'vie' : 'lignee', from.id, to.id].join('~')
    const line = found.get(key)
    if (line) line.trips.push(trip)
    else found.set(key, { key, from, to, life, trips: [trip] })
  }
  for (const line of found.values()) line.trips.sort((a, b) => (when(a) < when(b) ? -1 : 1))
  return [...found.values()].sort((a, b) => b.trips.length - a.trips.length || (a.key < b.key ? -1 : 1))
}

export const isOf = ({ branches }: { branches: number[] }, branch: number | null) => branch === null || branches.includes(branch)

/** Only what is of this branch. */
export function ofBranch(lines: Line[], branch: number | null): Line[] {
  if (branch === null) return lines
  return lines.flatMap((line) => {
    const trips = line.trips.filter((trip) => isOf(trip, branch))
    return trips.length ? [{ ...line, trips }] : []
  })
}

/** Beyond, nothing can be read on the map any more, and drawing them takes seconds. */
export const MOST_LINES = 1000

/** Those that the map draws: the open one, those of the branch, then those with the most trips. */
export function drawable(lines: Line[], branch: number | null, selected: string | null): Line[] {
  if (lines.length <= MOST_LINES) return lines
  const rank = ({ key, trips }: Line) => (key === selected ? 0 : trips.some((trip) => isOf(trip, branch)) ? 1 : 2)
  return [...lines].sort((a, b) => rank(a) - rank(b)).slice(0, MOST_LINES)
}

export const countTrips = (lines: Line[]) => lines.reduce((sum, { trips }) => sum + trips.length, 0)

/** How many trips the years leave out only for want of a date. */
export const countVague = ({ trips }: Migrations, period: Period, branch: number | null) =>
  trips.filter((trip) => isOf(trip, branch) && isVague(trip, period)).length

/** How many lines stop at each place, in these years: by the identifier of the place. */
export function cutsAt({ places, events, cuts }: Migrations, period: Period, branch: number | null): Map<string, number> {
  const found = new Map<string, number>()
  for (const cut of cuts) {
    const birth = events[cut.birth]
    if (!isOf(cut, branch) || !isWithin(birth, period)) continue
    const { id } = places[birth.place]
    found.set(id, (found.get(id) ?? 0) + 1)
  }
  return found
}

/** The years 1701 to 1800 are the 18th. */
export const centuryOf = (year: number) => Math.max(1, Math.ceil(year / 100))
export const yearsOfCentury = (century: number): Period => ({ since: century * 100 - 99, until: century * 100 })

/** The one that is chosen, when the years are just those of a century. */
export function chosenCentury({ since, until }: Period): number | null {
  return since !== null && until === since + 99 && until % 100 === 0 ? until / 100 : null
}

/** The next one, or the one before. From all the years, the first or the last. Null when there is no more. */
export function stepCentury(period: Period, [first, last]: [number, number], by: 1 | -1): Period | null {
  const { since, until } = period
  const now = chosenCentury(period)
  const edge = by > 0 ? (until ?? since) : (since ?? until)
  const next = now !== null ? now + by : edge !== null ? centuryOf(edge) : by > 0 ? first : last
  return next < first || next > last ? null : yearsOfCentury(next)
}

const ROMAN: [number, string][] = [[10, 'X'], [9, 'IX'], [5, 'V'], [4, 'IV'], [1, 'I']]

/** "XVIIIe", "Ier". */
export function ordinal(century: number): string {
  let said = ''
  let left = century
  for (const [value, letters] of ROMAN) for (; left >= value; left -= value) said += letters
  return `${said}${century === 1 ? 'er' : 'e'}`
}

/** The colour of a branch, dark enough for a line. */
export const tintOf = (branch: number): Tint => ({ token: `--grandparent-${branch + 1}`, towards: '--ink', by: 35 })

export interface Stroke {
  key: string
  life: boolean
  points: [number, number][]
  /** Which way it goes in its middle, in degrees, clockwise from the east. */
  turn: number
  tint: Tint
  width: number
  opacity: number
}

/** How the lines are drawn, those of the other branches in grey and under. */
export function strokesOf(lines: Line[], branch: number | null, selected: string | null): Stroke[] {
  const strokes = lines.map((line) => {
    const { key, life, trips } = line
    const own = trips.filter((trip) => isOf(trip, branch))
    // One colour only when all of it is of one branch.
    const [first] = own[0]?.branches ?? []
    const shared = branch ?? (first !== undefined && own.every(({ branches }) => branches.length === 1 && branches[0] === first) ? first : null)
    const [tint, opacity]: [Tint, number] =
      key === selected ? [{ token: '--pin-active' }, 1]
      : !own.length ? [{ token: '--ink-soft' }, 0.3]
      : [shared === null ? { token: '--pin' } : tintOf(shared), 0.95]
    const width = Math.min(6, 2 + Math.log2(own.length || 1)) + (key === selected ? 2 : 0)
    return { key, life, points: bend(line), turn: turnOf(line), tint, width, opacity }
  })
  const above = ({ key, opacity }: Stroke) => (key === selected ? 2 : opacity > 0.5 ? 1 : 0)
  return strokes.sort((a, b) => above(a) - above(b))
}

const PIECES = 32

/** A curve, always on the same side of the way: there and back are two lines. */
export function bend({ from, to, life }: Pick<Line, 'from' | 'to' | 'life'>): [number, number][] {
  const [[x0, y0], [x1, y1]] = [from, to].map((one) => project(one.latitude!, one.longitude!, 0))
  const by = life ? 0.3 : 0.14
  const [cx, cy] = [(x0 + x1) / 2 + (y1 - y0) * by * 2, (y0 + y1) / 2 - (x1 - x0) * by * 2]
  return Array.from({ length: PIECES + 1 }, (_, i) => {
    const [part, rest] = [i / PIECES, 1 - i / PIECES]
    const x = rest * rest * x0 + 2 * rest * part * cx + part * part * x1
    const y = rest * rest * y0 + 2 * rest * part * cy + part * part * y1
    return [(x / 512) * 360 - 180, (Math.atan(Math.sinh(Math.PI * (1 - y / 256))) * 180) / Math.PI]
  })
}

/** In the middle of its curve, a line goes straight to its end. */
export function turnOf({ from, to }: Pick<Line, 'from' | 'to'>): number {
  const [[x0, y0], [x1, y1]] = [from, to].map((one) => project(one.latitude!, one.longitude!, 0))
  return (Math.atan2(y1 - y0, x1 - x0) * 180) / Math.PI
}

const yearOf = (day: string) => Number(day.slice(0, 4))

/** "Entre 1698 et 1732". */
export function sayInterval({ from, to }: Bounded): string {
  if (from === null) return to === null ? 'À une date inconnue' : `Au plus tard en ${yearOf(to)}`
  if (to === null) return `Pas avant ${yearOf(from)}`
  return yearOf(from) === yearOf(to) ? `En ${yearOf(from)}` : `Entre ${yearOf(from)} et ${yearOf(to)}`
}

const BIRTHS = ['Birth', 'Baptism', 'Christening']

/** What makes a trip less sure, beside its proofs. */
export function doubtsOf({ events, places }: Migrations, trip: Trip): string[] {
  const [start, end] = [events[trip.start], events[trip.end]]
  const said = []
  if (start.from && end.to && start.from > end.to) said.push('Ces deux dates se contredisent.')
  else if (!BIRTHS.includes(start.type) && !(start.to && end.from && start.to <= end.from))
    said.push('Les deux dates se chevauchent : le sens n’est pas sûr.')
  for (const event of [start, end]) {
    const name = shortName(places[event.place])
    if (event.contested) said.push(`Un autre acte, aussi sûr, dit un autre endroit que ${name}.`)
    if (places[event.place].approximate) said.push(`${name} : emplacement approximatif.`)
  }
  return [...new Set(said)]
}

/** Why a birth is not on the map, and next to whom: "lieu de naissance inconnu · 3e génération · après Zélie Vaudoré, Valbrume". */
export function sayCut({ why, place, last, birth, before, generation }: Cut, { people, places, events }: Migrations): string {
  const reason = {
    nothing: 'naissance inconnue',
    lead: 'naissance connue par une piste seulement',
    place: 'lieu de naissance inconnu',
    unmapped: place === null ? '' : `${places[place] ? shortName(places[place]) : ''}, pas sur la carte`,
  }[why]
  const next = `${before ? 'avant' : 'après'} ${fullName(people[last])}, ${shortName(places[events[birth].place])}`
  return `${reason} · ${generation}${generation === 1 ? 're' : 'e'} génération · ${next}`
}

const plural = (count: number) => (count > 1 ? 's' : '')

/** "14 générations connues, dont 3 sans aucun lieu de naissance utilisable." */
export function sayBranch({ generations, empty }: Branch): string {
  const known = `${generations} génération${plural(generations)} connue${plural(generations)}`
  return `${known}, ${empty ? `dont ${empty} sans aucun` : 'toutes avec un'} lieu de naissance utilisable.`
}

/** "Au plus loin : Zélie Vaudoré, Valbrume, après 1588 (14e génération)." */
export function sayFurthest({ furthest }: Branch, { people, places, events }: Migrations): string {
  if (!furthest) return 'Aucune naissance n’y est sur la carte.'
  const { place, date } = events[furthest.birth]
  const said = [fullName(people[furthest.person]), shortName(places[place]), date].filter(Boolean).join(', ')
  return `Au plus loin : ${said} (${furthest.generation}${furthest.generation === 1 ? 're' : 'e'} génération).`
}
