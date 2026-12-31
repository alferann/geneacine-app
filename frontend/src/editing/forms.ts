/** What /api/edit answers and takes, and what a form makes of it. */
import { fullName, type Person, type Proof, type Role } from '../ancestry'
import { eventName, relationName } from '../person/known'

/** The body or the address of a request. */
export type Said = Record<string, unknown>

export interface Name {
  given: string
  call: string
  prefix: string
  surname: string
  sex: Person['sex']
}

export interface EventValues {
  type: string
  date: string
  place: string
  /** Which one it is, when several places have this name. */
  place_id: string | null
  description: string
}

export interface EditedEvent extends EventValues {
  id: string
  version: string
  proof: Proof | 'candidat'
  /** A record is attached to it: it can be proved. */
  cited: boolean
  /** The one of a couple. */
  couple: boolean
  /** Taken off this person, others still have it. */
  stays: boolean
  /** A record of somebody confidential is attached to it: it does not leave because of that. */
  holds: boolean
}

/** A child and one of their parents: `person` is the other one than the one of the form. */
export interface Tie {
  link: number
  role: Role
  person: Person
  proof: Proof | 'candidat'
  relation: string
  cited: boolean
}

export interface Couple {
  id: string
  partner: Person | null
  children: Tie[]
  /** Nothing holds it. */
  removable: boolean
}

/** What a link is saved from, all with one version. */
export interface Links {
  links: string
  parents: Tie[]
  couples: Couple[]
}

export interface Form extends Name, Links {
  id: string
  version: string
  events: EditedEvent[]
  types: { person: string[]; couple: string[] }
}

/** What somebody is to the person of the form. */
export type Place = Role | 'partner' | 'child'

/** Somebody of the tree by their number, or somebody new by their name. */
export type Somebody = { id: string } | Name

export interface Preview {
  /** What changes elsewhere, then what is only surprising. */
  told: string[]
  doubts: string[]
  /** Those who would not be presumed alive any more. */
  dead: Person[]
}

/** What can leave again once somebody is not confidential any more. */
export const LIFTED =
  'Les recherches pourront de nouveau transmettre ses informations aux IA et aux sites, et ses documents seront lus par une IA.' +
  ' Les recherches arrêtées ne reprendront que si vous les relancez.'

/** Whether there is something to read in it. */
export const tells = (said: Preview | null) => said !== null && said.told.length + said.doubts.length + said.dead.length > 0

export interface Saved {
  /** What cancels it in the tree. Null when it is not known. */
  undo: string | null
  /** The same, for what the tree does not hold. */
  back?: () => Promise<unknown>
  /** Instead of « C’est enregistré ». */
  said?: string
  /** Who was added or chosen, and what was added. */
  person?: string
  event?: string
}

/** It was saved, and only the answer was lost. */
export const FOUND: Saved = { undo: null, said: 'C’était bien enregistré. Pour l’annuler, ouvrez « Quoi de neuf ».' }

export const SEXES: Record<Name['sex'], string> = { F: 'Femme', M: 'Homme', X: 'Autre', U: 'Inconnu' }
export const NAME = ['given', 'call', 'prefix', 'surname', 'sex'] as const
export const EVENT = ['type', 'date', 'place', 'place_id', 'description'] as const

/** Only these values, of all that the server gave. */
export function pick<T extends object, K extends keyof T>(from: T, names: readonly K[]): Pick<T, K> {
  return Object.fromEntries(names.map((name) => [name, from[name]])) as Pick<T, K>
}

export function same<T extends object>(one: T, other: T): boolean {
  return (Object.keys(one) as (keyof T)[]).every((name) => one[name] === other[name])
}

/** What was typed over `base`, over what the tree says `now`: what the user did not touch
 * is not theirs to change. A place goes with its number. */
export function rebase<T extends object>(base: T, typed: T, now: T): T {
  const names = Object.keys(base) as (keyof T)[]
  const touched = names.filter((name) => typed[name] !== base[name])
  const place = ['place', 'place_id'] as (keyof T)[]
  const together = touched.some((name) => place.includes(name)) ? [...touched, ...place] : touched
  return { ...now, ...pick(typed, together) }
}

/** The link to replace once the tree changed: the same one, or the one that came meanwhile
 * at this place. Never a parent who was already beside it. */
export function linkNow(before: Links, now: Links, role: Role, link: number | null): number | null {
  const there = now.parents.filter((one) => one.role === role)
  if (link !== null && there.some((one) => one.link === link)) return link
  // An adoption that appeared meanwhile cannot take the place of a birth parent.
  const old = before.parents.find((one) => one.link === link && one.role === role)
  const relation = old ? relationName(old.relation) : ''
  const isNew = (one: Tie) => !before.parents.some((old) => old.link === one.link && old.role === role)
  return there.find((one) => one.proof !== 'candidat' && relationName(one.relation) === relation && isNew(one))?.link ?? null
}

/** Whether a father or a mother by birth is there already: they are replaced, not added. */
export function hasParent({ parents }: Links, role: Role): boolean {
  return parents.some((one) => one.role === role && one.proof !== 'candidat' && !relationName(one.relation))
}

/** The most common ones first, as they are looked for. */
const COMMON = ['Birth', 'Baptism', 'Marriage', 'Residence', 'Occupation', 'Census', 'Death', 'Burial']

export interface TypeChoice {
  type: string
  name: string
}

/** Two groups of types, each name once: several types can have the same in French. */
export function typeChoices(types: string[], current: string): { common: TypeChoice[]; others: TypeChoice[] } {
  // The one that it has, whatever it is, then the common ones: the first keeps the name.
  const all = [...new Set([current, ...COMMON.filter((one) => types.includes(one)), ...types])].filter(Boolean)
  const byName = new Map<string, string>()
  for (const type of all) if (!byName.has(eventName(type))) byName.set(eventName(type), type)
  const choices = [...byName].map(([name, type]) => ({ type, name }))
  const isCommon = ({ name }: TypeChoice) => COMMON.some((one) => types.includes(one) && eventName(one) === name)
  const place = ({ name }: TypeChoice) => COMMON.findIndex((one) => eventName(one) === name)
  return {
    common: choices.filter(isCommon).sort((a, b) => place(a) - place(b)),
    others: choices.filter((one) => !isCommon(one)).sort((a, b) => a.name.localeCompare(b.name, 'fr')),
  }
}

/** "Marie Aubin" typed in the search: the last word is most often the surname. */
export function splitName(typed: string): Pick<Name, 'given' | 'surname'> {
  const words = typed.trim().split(/\s+/).map((word) => word.charAt(0).toLocaleUpperCase('fr') + word.slice(1))
  return { given: words.slice(0, -1).join(' ') || words[0], surname: words.length > 1 ? words.at(-1)! : '' }
}

/** As the panel says it, the particle too. */
export function nameOf({ given, prefix, surname }: Name): string {
  return fullName({ given, surname: [prefix, surname].filter(Boolean).join(' ') })
}

export function coupleName({ partner }: Couple): string {
  return partner ? fullName(partner) : 'Une personne inconnue'
}

/** "Paul Tisserel, Jeanne Tisserel et 3 autres". */
export function names(people: Pick<Person, 'given' | 'surname'>[], most = 3): string {
  const said = people.length > most + 1 ? [...people.slice(0, most).map(fullName), `${people.length - most} autres`] : people.map(fullName)
  return said.length > 1 ? `${said.slice(0, -1).join(', ')} et ${said.at(-1)}` : (said[0] ?? '')
}
