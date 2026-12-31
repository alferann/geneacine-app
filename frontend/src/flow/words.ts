/** What the flow says: a floor, a ribbon, and how sure it is. */
import { PROOFS, usualName, type Person, type Proof } from '../ancestry'
import type { Entry, Tint } from '../colours'
import { byAdoption, relationOf } from '../fan/words'
import type { Fan, Place } from '../fan/layout'
import { count } from '../news/words'
import { percent } from '../origins/origins'

const FLOORS = ['', '', 'Parents', 'Grands-parents', 'Arrière-grands-parents']

export function floorName(generation: number, centre: string): string {
  return generation === 1 ? centre : (FLOORS[generation] ?? `${generation}e génération`)
}

/** The first and the last year where they can be born. "av. 1800" says nothing of when. */
function birthOf(years: string): { first: number; last: number; about: boolean } | null {
  const [birth, death] = years.split(' – ')
  if (death === undefined && !/^(né|baptisé)/.test(birth)) return null
  if (/av\.|apr\./.test(birth)) return null
  const found = birth.match(/\d+/g)?.map(Number)
  return found ? { first: Math.min(...found), last: Math.max(...found), about: birth.includes('v.') } : null
}

/** "de 1820 à 1851", from the births of these people whose year is known. */
export function yearsOf(people: Person[]): string {
  const births = people.flatMap(({ years }) => birthOf(years) ?? [])
  if (!births.length) return ''
  const first = Math.min(...births.map((birth) => birth.first))
  const last = Math.max(...births.map((birth) => birth.last))
  // An exact year on one branch cannot make a neighbour's estimate exact.
  const early = births.some((birth) => birth.first === first && birth.about)
  const late = births.some((birth) => birth.last === last && birth.about)
  // On a phone, it is cut between the two years and nowhere else.
  const say = (year: number, about: boolean) => `${about ? 'v.\u00a0' : ''}${year}`
  const from = say(first, early)
  if (first === last) return early ? from : `en\u00a0${from}`
  return `de\u00a0${from} à\u00a0${say(last, late)}`
}

const WORST = Object.keys(PROOFS) as Proof[]

/** The weakest link between this place and the centre, which has none. */
export function weakest(place: Place): Proof | null {
  let found = -1
  for (let one: Place | null = place; one; one = one.child) if (one.proof) found = Math.max(found, WORST.indexOf(one.proof))
  return WORST[found] ?? null
}

/** What holds in green, what does not in red: darker or paler, none is only a hue. */
export const SOLIDITY: Record<Proof, Tint> = {
  prouve: { token: '--proved' },
  connu: { token: '--known' },
  probable: { token: '--probable' },
  recit: { token: '--told' },
  sans_source: { token: '--unsourced' },
}

export function solidityLegend(drawn: Place[]): Entry[] {
  const there = new Set(drawn.map(weakest))
  return WORST.filter((proof) => there.has(proof)).map((proof) => ({ name: PROOFS[proof], tint: SOLIDITY[proof] }))
}

export const branchTint = (branch: number): Tint => ({ token: `--grandparent-${branch + 1}` })

/** The four grandparents; a parent when theirs are not known. */
export function branchLegend(people: Person[], fan: Fan): Entry[] {
  const known = [...(fan.rings[2] ?? []), ...(fan.rings[1] ?? [])]
  return [0, 1, 2, 3].flatMap((branch) => {
    const first = known.find((place) => place.branch === branch)
    if (!first) return []
    const name = usualName(people[first.person!])
    return [{ name: `${relationOf(people, first)}${name && `, ${name}`}`, tint: branchTint(branch) }]
  })
}

/** "1/8 de l’ascendance (12,5 %)". */
export function shareName({ generation }: Place): string {
  if (generation === 1) return 'toute l’ascendance'
  return `1/${2 ** (generation - 1)} de l’ascendance (${percent(0.5 ** (generation - 1))})`
}

/** Its share, and that the same ancestor is reached in other ways. */
export function sayShare(fan: Fan, place: Place): string {
  const others = (place.person !== null && fan.places.get(place.person)?.length) || 1
  const also = others > 1 ? `, et ${count(others - 1, 'autre chemin', 'autres chemins')}` : ''
  return `${shareName(place)} par ce chemin${also}`
}

/** The panel's kinship may describe another, shorter path to this person. */
export function panelShare(people: Person[], fan: Fan, place: Place): string {
  const share = sayShare(fan, place)
  return byAdoption(people, place) ? `${share}. Ce chemin passe par une adoption.` : share
}
