/** What the fan says about a place, in the tooltip, the card and to a screen reader. */
import { fullName, holds, kinship, of, PROOFS, type Person } from '../ancestry'
import { parentOf } from './doubts'
import { firstBreak, type Place } from './layout'

export function nameOf(people: Person[], place: Place): string {
  if (place.person !== null) return fullName(people[place.person])
  const child = fullName(people[place.child!.person!])
  if (place.lead) return `Une piste existe pour ${place.role === 'father' ? 'le père' : 'la mère'} ${of(child)}`
  return `${place.role === 'father' ? 'Père' : 'Mère'} ${of(child)} : ${place.role === 'father' ? 'inconnu' : 'inconnue'}`
}

/** The same person can be reached with and without an adoption. */
export function byAdoption(people: Person[], place: Place): boolean {
  for (; place.child; place = place.child) {
    if (people[place.child.person!][place.role!]?.adopted) return true
  }
  return false
}

/** "arrière-grand-mère, côté paternel", from the centre. */
export function relationOf(people: Person[], place: Place): string {
  const { sex } = people[place.person!]
  let side = place
  while (side.generation > 2) side = side.child!
  return kinship(sex, place.generation, side.role!) + (byAdoption(people, place) ? ' (par adoption)' : '')
}

/** Why a place is not linked to the centre, null when it is. */
export function breakOf(people: Person[], place: Place): string | null {
  const broken = firstBreak(place)
  if (!broken?.child || place.person === null) return null
  const role = broken.role!
  const adopted = people[broken.child.person!][role]?.adopted
  const parent = `${role === 'father' ? 'son' : 'sa'} ${parentOf({ role, adopted })} ${nameOf(people, broken)}`
  const child = nameOf(people, broken.child)
  return `Le lien entre ${child} et ${parent} est ${PROOFS[broken.proof!]}.`
}

/** All that the eye sees around a place, for those who do not. `origins` is said of each person. */
export function describe(people: Person[], place: Place, proofs: boolean, origins?: string[]): string {
  if (place.person === null) return `${nameOf(people, place)}.`
  const person = people[place.person]
  const said = [fullName(person)]
  if (place.child) said.push(relationOf(people, place))
  if (person.years) said.push(person.years)
  const parents = (['father', 'mother'] as const).map((role) => {
    const link = person[role]
    const name = link ? fullName(people[link.person]) : role === 'father' ? 'inconnu' : 'inconnue'
    const doubt = proofs && link && !holds(link.proof) ? `, lien ${PROOFS[link.proof]}` : ''
    const lead = proofs && place.parents.some((parent) => parent.lead && parent.role === role) ? ', une piste existe' : ''
    const who = parentOf({ role, adopted: link?.adopted })
    return `${who[0].toUpperCase()}${who.slice(1)} : ${name}${doubt}${lead}.`
  })
  if (origins) parents.push(`${origins[place.person]}.`)
  return `${said.join(', ')}. ${parents.join(' ')}`
}
