/** What /api/places answers: filtering it by years, grouping and naming it. */
import type { Person, Proof } from '../ancestry'
import { companions, eventName, roleName, type Attended } from '../person/known'
import { isVague, isWithin, type Bounded, type Period } from '../period'

export interface Place {
  id: string
  label: string
  /** Its names, also those of another time or language. */
  names: { name: string; language: string; date: string }[]
  /** Those of today, to find one's way. */
  region: string | null
  country: string | null
  latitude: number | null
  longitude: number | null
  /** Nobody knows exactly where it is; `wide` when it is a whole region or country. */
  approximate: boolean
  wide: boolean
}

export interface Happening extends Bounded {
  id: string
  /** The index of its place. */
  place: number
  type: string
  date: string
  description: string
  proof: Proof | 'candidat'
  /** The index of each person, and what they did there. */
  people: { person: number; role: string }[]
}

export interface Atlas {
  people: Person[]
  places: Place[]
  events: Happening[]
}

/** A place, with what is known of it in the chosen years. */
export interface Spot {
  place: Place
  /** Each once, by index. A lead brings nobody here. */
  people: Set<number>
  events: Happening[]
  /** What is only a candidate: never counted with the rest. */
  leads: Happening[]
  /** How many events a period leaves out only because nothing dates them, or not closely enough. */
  undated: number
}

const LEAD = 'candidat'

/** Every place, in the order of the tree. */
export function lookAt({ places, events }: Atlas, period: Period): Spot[] {
  const spots: Spot[] = places.map((place) => ({ place, people: new Set(), events: [], leads: [], undated: 0 }))
  for (const event of events) {
    const spot = spots[event.place]
    if (!isWithin(event, period)) {
      if (event.proof !== LEAD && isVague(event, period)) spot.undated++
    } else if (event.proof === LEAD) spot.leads.push(event)
    else {
      spot.events.push(event)
      for (const { person } of event.people) spot.people.add(person)
    }
  }
  return spots
}

export const isLocated = ({ place }: Spot) => place.latitude !== null && place.longitude !== null

/** With a period, only the places where something happened then. */
export function chosen(spots: Spot[], { since, until }: Period): Spot[] {
  const all = since === null && until === null
  return all ? spots : spots.filter((spot) => spot.events.length || spot.leads.length)
}

/** How many people there are in all, each once. */
export function countPeople(spots: Spot[]): number {
  if (spots.length === 1) return spots[0].people.size
  const all = new Set<number>()
  for (const spot of spots) for (const one of spot.people) all.add(one)
  return all.size
}

/** The first and the last year of all that has a date, null when nothing has. */
export function yearsOf(events: Bounded[]): [number, number] | null {
  let [first, last] = [Infinity, -Infinity]
  for (const { from, to } of events) {
    for (const day of [from, to]) {
      if (day === null) continue
      const year = Number(day.slice(0, 4))
      first = Math.min(first, year)
      last = Math.max(last, year)
    }
  }
  return first <= last ? [first, last] : null
}

/** "Valbrume", of "Valbrume, Haute-Vienne, Limousin, France". */
export function shortName({ label }: Pick<Place, 'label'>): string {
  return label.split(',')[0].trim() || label
}

/** What is after it: "Haute-Vienne, Limousin, France". */
export function whereabouts({ label }: Pick<Place, 'label'>): string {
  return label
    .split(',')
    .slice(1)
    .map((part) => part.trim())
    .filter(Boolean)
    .join(', ')
}

/** Where it is now, when its label says it with the names of another time. */
export function today({ label, region, country }: Place): string {
  const said = label.split(',').map((part) => part.trim())
  return country === null || said.includes(country) ? '' : [region, country].filter(Boolean).join(', ')
}

/** The closest zoom: beyond, the background has nothing more to show. */
export const CLOSEST = 12
/** In pixels: closer than that, two badges are one. */
const APART = 46

/** Where it is on the whole map at this zoom, in pixels. */
export function project(latitude: number, longitude: number, zoom: number): [number, number] {
  const size = 512 * 2 ** zoom
  // The map stops there: the poles are at an infinite distance.
  const angle = (Math.max(-85.0511, Math.min(85.0511, latitude)) * Math.PI) / 180
  return [((longitude + 180) / 360) * size, (0.5 - Math.log(Math.tan(Math.PI / 4 + angle / 2)) / (2 * Math.PI)) * size]
}

export interface Group {
  /** The place with the most people, that the others are gathered around. */
  main: Spot
  spots: Spot[]
  people: number
}

const alphabet = new Intl.Collator('fr')

/** The places that have coordinates, those too close to each other together. */
export function gather(spots: Spot[], zoom: number): Group[] {
  const order = spots
    .filter(isLocated)
    .sort((a, b) => b.people.size - a.people.size || alphabet.compare(a.place.label, b.place.label))
  const groups: { x: number; y: number; spots: Spot[] }[] = []
  // Those of each square of the map: thousands of places stay fast.
  const stride = 2 ** 25
  const squares = new Map<number, typeof groups>()
  const limit = APART * APART
  for (const spot of order) {
    const [px, py] = project(spot.place.latitude!, spot.place.longitude!, zoom)
    const column = Math.floor(px / APART)
    const row = Math.floor(py / APART)
    let closest: (typeof groups)[number] | undefined
    let best = limit
    for (let dy = -1; dy <= 1; dy++) {
      const base = (row + dy + 1) * stride + column + 1
      for (let dx = -1; dx <= 1; dx++) {
        const cell = squares.get(base + dx)
        if (!cell) continue
        for (const group of cell) {
          const far = (group.x - px) ** 2 + (group.y - py) ** 2
          if (far < best) {
            best = far
            closest = group
          }
        }
      }
    }
    if (closest) closest.spots.push(spot)
    else {
      const group = { x: px, y: py, spots: [spot] }
      groups.push(group)
      const key = (row + 1) * stride + column + 1
      const cell = squares.get(key)
      if (cell) cell.push(group)
      else squares.set(key, [group])
    }
  }
  return groups.map(({ spots }) => ({ main: spots[0], spots, people: countPeople(spots) }))
}

/** The other places that no zoom takes apart from this one. */
export function neighbours(spots: Spot[], id: string): Spot[] {
  const group = gather(spots, CLOSEST).find((one) => one.spots.some(({ place }) => place.id === id))
  return group?.spots.filter(({ place }) => place.id !== id) ?? []
}

/** What is written under each badge: from afar, the country or the region of its places. */
export function nameGroups(groups: Group[], zoom: number): string[] {
  const used = new Set<string>()
  return groups.map(({ main, spots }) => {
    const own = shortName(main.place)
    if (spots.length === 1) return main.place.approximate ? `≈ ${own}` : own
    const wide = zoom < 5 ? main.place.country : zoom < 8 ? main.place.region : null
    const shared = wide !== null && spots.every(({ place }) => place.country === main.place.country)
    if (shared && !used.has(wide) && (zoom < 5 || spots.every(({ place }) => place.region === wide))) {
      used.add(wide)
      return wide
    }
    return `${own} + ${spots.length - 1}`
  })
}

/** A longer name is cut under its badge, in pixels. */
export const LONGEST_NAME = 170

/** How wide a badge is, in pixels: the more people, the larger. */
export function sizeOf({ people }: Group): number {
  return people === 0 ? 14 : people < 10 ? 28 : people < 100 ? 32 : people < 1000 ? 38 : 46
}

export interface Box {
  x: number
  y: number
  width: number
  height: number
}

/** Which names have room under their badge. The first ones are served first. */
export function namesWithRoom(badges: { x: number; y: number; size: number; name: string }[]): boolean[] {
  const CELL = 200
  const grid = new Map<number, Map<number, (Box & { owner: number })[]>>()
  const put = (box: Box & { owner: number }) => {
    const [x0, x1] = [Math.floor(box.x / CELL), Math.floor((box.x + box.width) / CELL)]
    const [y0, y1] = [Math.floor(box.y / CELL), Math.floor((box.y + box.height) / CELL)]
    for (let cy = y0; cy <= y1; cy++) {
      let row = grid.get(cy)
      if (!row) grid.set(cy, (row = new Map()))
      for (let cx = x0; cx <= x1; cx++) {
        const cell = row.get(cx)
        if (cell) cell.push(box)
        else row.set(cx, [box])
      }
    }
  }
  for (let i = 0; i < badges.length; i++) {
    const { x, y, size } = badges[i]
    put({ x: x - size / 2, y: y - size / 2, width: size, height: size, owner: i })
  }
  return badges.map(({ x, y, size, name }, i) => {
    // Six and a half pixels a letter, on average.
    const width = Math.min(name.length * 6.5, LONGEST_NAME) + 8
    const box = { x: x - width / 2, y: y + size / 2 + 2, width, height: 16, owner: -1 }
    const [x0, x1] = [Math.floor(box.x / CELL), Math.floor((box.x + box.width) / CELL)]
    const [y0, y1] = [Math.floor(box.y / CELL), Math.floor((box.y + box.height) / CELL)]
    for (let cy = y0; cy <= y1; cy++) {
      const row = grid.get(cy)
      if (!row) continue
      for (let cx = x0; cx <= x1; cx++) {
        const cell = row.get(cx)
        if (!cell) continue
        for (const other of cell) {
          if (
            other.owner !== i &&
            box.x < other.x + other.width &&
            other.x < box.x + box.width &&
            box.y < other.y + other.height &&
            other.y < box.y + box.height
          ) {
            return false
          }
        }
      }
    }
    put(box)
    return true
  })
}

export const many = (count: number, one: string, several = `${one}s`) => `${count} ${count > 1 ? several : one}`

/** "12 personnes", or why there is nobody. */
export function peopleName(people: number, leads: number): string {
  return people ? many(people, 'personne') : leads ? 'seulement des pistes' : 'personne'
}

/** What a badge says to those who do not see the map. */
export function sayGroup({ main, spots, people }: Group, name: string): string {
  const leads = spots.reduce((sum, one) => sum + one.leads.length, 0)
  const said = [spots.length > 1 ? name.replace(/ \+ (\d+)$/, (_, more) => ` et ${many(Number(more), 'autre')}`) : shortName(main.place), peopleName(people, leads)]
  if (spots.length > 1) said.push(many(spots.length, 'lieu', 'lieux'))
  else if (main.place.approximate) said.push('emplacement approximatif')
  return said.join(', ')
}

export interface Section {
  name: string
  spots: Spot[]
}

/** The list: first those that the map cannot show, then the others by country. */
export function byCountry(spots: Spot[]): Section[] {
  const sorted = [...spots].sort((a, b) => alphabet.compare(a.place.label, b.place.label))
  const countries = new Map<string, Spot[]>()
  for (const spot of sorted.filter(isLocated)) {
    const country = spot.place.country ?? ''
    countries.set(country, [...(countries.get(country) ?? []), spot])
  }
  const named = [...countries]
    .sort(([a], [b]) => Number(!a) - Number(!b) || alphabet.compare(a, b))
    .map(([country, spots]) => ({ name: country || 'Pays inconnu', spots }))
  const lost = sorted.filter((spot) => !isLocated(spot))
  return lost.length ? [{ name: 'Pas sur la carte', spots: lost }, ...named] : named
}

/** Its names of another time or language; the one that is shown is already said. */
export function otherNames(place: Place): string[] {
  const languages = new Intl.DisplayNames('fr', { type: 'language', fallback: 'none' })
  const languageName = (code: string) => {
    try {
      return languages.of(code) ?? ''
    } catch {
      return '' // not a code of a language
    }
  }
  return place.names
    .filter(({ name, date }) => name && (date || ![shortName(place), place.label].includes(name)))
    .map(({ name, language, date }) => {
      const said = [language && languageName(language), date].filter(Boolean).join(', ')
      return said ? `${name} (${said})` : name
    })
}

export interface Presence {
  person: Person
  events: { type: string; date: string; role: string }[]
}

/** The people of these events, each once with what they did, in the order they came. */
export function whoWasThere({ people }: Atlas, events: Happening[]): Presence[] {
  const found = new Map<number, Presence['events']>()
  for (const { type, date, people } of events)
    for (const { person, role } of people) found.set(person, [...(found.get(person) ?? []), { type, date, role }])
  return [...found].map(([person, events]) => ({ person: people[person], events }))
}

/** "Naissance 1850, Mariage 1872, comme témoin": what somebody did there. */
export function whatTheyDid({ events }: Presence): string {
  const SHOWN = 4
  const said = events.slice(0, SHOWN).map(({ type, date, role }) => {
    const as = roleName(role)
    return [eventName(type), date && ` ${date}`, as && ` (${as.toLowerCase()})`].filter(Boolean).join('')
  })
  const more = events.length - SHOWN
  return said.join(', ') + (more > 0 ? ` et ${many(more, 'autre')}` : '')
}

/** The people of an event: those it is about under no name, then "Témoins : ". */
export function groupsOf({ people }: Atlas, event: Happening): [string, Attended[]][] {
  const attended = event.people.map(({ person, role }) => ({ ...people[person], role }))
  const life = { ...event, place: '', role: 'Primary', people: attended, documents: [] }
  return companions(life).map(([label, some]) => [roleName(some[0].role) ? label : '', some])
}
