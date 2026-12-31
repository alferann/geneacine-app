/** What /api/origins answers, and how to say it: an estimate about places and cultures, never about blood. */
import { fullName, PROOFS, usualName, type Person, type Proof, type Role } from '../ancestry'
import type { Entry, Tint } from '../colours'
import { count } from '../news/words'

export interface Area {
  name: string
  country: string
  region: string | null
  /** Its place among the large areas, which gives its colour. */
  group: number
  /** Only the country is known. */
  vague: boolean
}

export interface Origins {
  /** The areas that dominate somebody, or where somebody was born. */
  areas: Area[]
  /** `area` is an index in `areas`, null when nothing is more than a half; `born` is
   * another, null when nobody knows where they were born. */
  people: { id: string; area: number | null; share: number; solid: number; unknown: number; born: number | null }[]
}

/** A line that stops. */
export interface End {
  /** Its last known ancestor, an index in `people`. */
  person: number
  share: number
  solid: number
  /** How many ways lead there, up to a million. */
  paths: number
  place: string
  date: string
  birth: Proof | null
  /** The parent of theirs that nobody knows, when it is only his or her half. */
  role: Role | null
}

export interface KnownEnd extends End {
  cultures: string[]
  sources: string[]
}

export interface UnknownEnd extends End {
  why: 'parent' | 'nothing' | 'lead' | 'place' | 'unlocated'
  /** Their death is known. */
  dead: boolean
}

export interface Share extends Area {
  share: number
  solid: number
  /** The cultures between which nothing decides. */
  possible: string[]
  ends: KnownEnd[]
}

/** Somebody on the way, with the link to their child. */
export interface Step extends Person {
  child?: number
  proof?: Proof
}

export interface PersonOrigins {
  /** False when the names of the regions are not on the server. */
  named: boolean
  /** Their own birth. */
  born: Area | null
  /** Born away from all their shares. */
  moved: boolean
  adopted: boolean
  shares: Share[]
  unknown: { share: number; ends: UnknownEnd[] }
  /** The person of the panel first. */
  people: Step[]
}

const MIXED: Tint = { token: '--origin-mixed' }
export const UNKNOWN: Tint = { token: '--origin-unknown' }

/** Regions of the same large area look alike, not the same. */
const SHADES: Omit<Tint, 'token'>[] = [
  {},
  { towards: '--lift', by: 28 },
  { towards: '--ink', by: 8 },
  { towards: '--origin-mixed', by: 55 },
  { towards: '--lift', by: 14 },
]

/** Theirs depends on their names, so that it is the same from one page to the next; two
 * that are shown together only share one when there are too many of them. */
export function tintsOf(areas: Area[]): Tint[] {
  const taken = new Set<string>()
  const tints = new Map<Area, Tint>()
  for (const area of areas.toSorted((a, b) => (a.name < b.name ? -1 : 1))) {
    const first = [...area.name].reduce((sum, letter) => (sum * 31 + letter.codePointAt(0)!) % 9973, 0)
    const shades = SHADES.map((_, i) => (first + i) % SHADES.length)
    const shade = shades.find((one) => !taken.has(`${area.group} ${one}`)) ?? shades[0]
    taken.add(`${area.group} ${shade}`)
    tints.set(area, { token: `--origin-${area.group}`, ...SHADES[shade] })
  }
  return areas.map((area) => tints.get(area)!)
}

const NUMBER = new Intl.NumberFormat('fr-FR', { style: 'percent', maximumFractionDigits: 1 })

/** Neither nothing nor everything is said of what is only close to it. */
export function percent(share: number): string {
  if (share > 0 && share < 0.0005) return `moins de ${NUMBER.format(0.001)}`
  if (share < 1 && share >= 0.9995) return `plus de ${NUMBER.format(0.999)}`
  return NUMBER.format(share)
}

/** "fragile", or nothing when each link and each birth is proved. */
export function weakness({ share, solid }: { share: number; solid: number }): string {
  if (solid >= share - 1e-9) return ''
  return solid > 1e-9 ? 'en partie fragile' : 'fragile'
}

/** The colours of the ancestors, and what they say. */
export interface Painted {
  tints: Tint[]
  /** For each person, the index of their colour, then what is said of it. */
  of: number[]
  said: string[]
  /** The areas, from the one that dominates the most ancestors. */
  legend: Entry[]
}

/** By what they inherit, or by where they were born themselves. Null when these are the
 * origins of other people. The legend is only about those drawn. */
export function paintOrigins(
  { areas, people: found }: Origins,
  people: Person[],
  drawn: number[],
  by: 'origin' | 'place' = 'origin',
): Painted | null {
  const origins = new Map(found.map((one) => [one.id, one]))
  if (!people.every((one) => origins.has(one.id))) return null
  const all = people.map((one) => origins.get(one.id)!)
  const tints = [MIXED, UNKNOWN, ...tintsOf(areas)]
  const of = all.map(({ area, unknown, born }) => {
    if (by === 'place') return born !== null ? born + 2 : 1
    return area !== null ? area + 2 : unknown > 0.5 ? 1 : 0
  })
  const said = all.map(({ area, share, unknown, born }) => {
    if (by === 'place') {
      if (born === null) return 'Lieu de naissance inconnu'
      return `Naissance : ${areas[born].name}${areas[born].vague ? ', région inconnue' : ''}`
    }
    if (area !== null) return `Origine estimée : ${areas[area].name}, ${percent(share)}`
    if (unknown > 0.5) return `Origine inconnue à ${percent(unknown)}`
    return `Origines mêlées${unknown ? `, inconnues à ${percent(unknown)}` : ''}`
  })
  const names = ['origines mêlées', by === 'place' ? 'lieu inconnu' : 'origine inconnue', ...areas.map((one) => one.name)]
  const times = tints.map(() => 0)
  for (const one of drawn) times[of[one]]++
  const legend = tints
    .map((tint, i) => ({ name: names[i], tint, i }))
    .filter(({ i }) => times[i])
    // The two that are not areas at the end.
    .sort((a, b) => Number(b.i > 1) - Number(a.i > 1) || times[b.i] - times[a.i])
    .map(({ name, tint }) => ({ name, tint }))
  return { tints, of, said, legend }
}

/** From the end of a line down to the person of the panel, by the closest way. */
export function wayOf(people: Step[], end: number): Step[] {
  const way = [people[end]]
  for (let one = people[end]; one.child !== undefined; way.push(one)) one = people[one.child]
  return way
}

/** "Hortense › Paul › Camille, et 1 autre chemin"; nothing for themselves or a parent. */
export function sayWay(people: Step[], { person, paths }: End): string {
  const way = wayOf(people, person)
  const others = paths >= 1e6 ? 'plus d’un million de chemins' : count(paths - 1, 'autre chemin', 'autres chemins')
  if (way.length < 3 && paths < 2) return ''
  return way.map((one) => usualName(one) || fullName(one)).join(' › ') + (paths > 1 ? `, et ${others}` : '')
}

const BIRTHS: Partial<Record<Proof, string>> = {
  probable: 'naissance probable',
  recit: 'naissance connue par un récit',
  sans_source: 'naissance sans source',
}

/** What it rests on, for an end that has an area. */
export function sayGround(people: Step[], end: KnownEnd): string {
  if (!weakness(end)) return 'Solide : la naissance et chaque lien sont prouvés.'
  const links = wayOf(people, end.person).slice(0, -1)
  const weak = links.filter(({ proof }) => proof !== 'prouve' && proof !== 'connu')
  const said = []
  if (end.role) {
    const [unknown, other] = end.role === 'father' ? ['père inconnu', 'sa mère'] : ['mère inconnue', 'son père']
    said.push(`${unknown}, estimation d’après la région où l’enfant et ${other} sont nés`)
  } else if (end.birth && BIRTHS[end.birth]) said.push(BIRTHS[end.birth])
  if (weak.length === 1) said.push(`lien ${PROOFS[weak[0].proof!]} entre ${pair(people, weak[0])}`)
  else if (weak.length) said.push(`${weak.length} liens sur ${links.length} à prouver`)
  // The acts agree on the links, and not on the place.
  if (!said.length) said.push(end.solid ? 'un autre chemin est à prouver' : 'un autre acte dit une autre région')
  return `${end.solid ? 'En partie fragile' : 'Fragile'} : ${said.join(', ')}.`
}

function pair(people: Step[], one: Step): string {
  return [one, people[one.child!]].map((person) => usualName(person) || fullName(person)).join(' et ')
}

/** Why a line leads nowhere, and what is missing. */
export function sayMissing({ why, role, dead, place }: UnknownEnd): string {
  if (why === 'parent') return role === 'father' ? 'Son père est inconnu.' : 'Sa mère est inconnue.'
  if (why === 'lead') return 'Sa naissance n’est encore qu’une piste.'
  if (why === 'place') return 'Le lieu de sa naissance manque.'
  if (why === 'unlocated') return `Le pays de sa naissance n’est pas reconnu : « ${place} ».`
  return dead ? 'Son décès est connu, mais sa naissance manque.' : 'Sa naissance manque.'
}

/** "Culture tyrolienne ou italienne : le lieu et la date ne tranchent pas." */
export function sayCultures({ possible, ends }: Share): string[] {
  const sure = new Set(ends.flatMap(({ cultures }) => (cultures.length === 1 ? cultures : [])))
  return [
    ...(possible.length ? [`Culture ${either(possible)} : le lieu et la date ne tranchent pas.`] : []),
    ...(sure.size ? [`À cette époque : culture ${[...sure].join(', ')}.`] : []),
  ]
}

/** "tyrolienne, italienne ou ladine". */
export function either(names: string[]): string {
  return names.length > 1 ? `${names.slice(0, -1).join(', ')} ou ${names.at(-1)}` : names.join()
}
