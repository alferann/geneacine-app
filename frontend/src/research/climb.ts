/** What /api/climb answers, and how to say it to the user. */
import { usualName, type Person } from '../ancestry'
import type { IconName } from '../Icon.svelte'
import { count } from '../news/words'

/** What became of a kind of act. */
export type Mark = 'trouvee' | 'rien' | 'a_refaire' | 'a_chercher'

/** Somebody whose turn has come, now or before. */
export interface Met {
  person: Person
  /** The starting person is the first one. */
  generation: number
  state: 'finie' | 'passee' | 'en_cours' | 'a_chercher' | 'attend' | 'confidentielle'
  /** Only those that are expected of them, as kinds.py names them. */
  kinds: Record<string, Mark>
  /** What their search needs to know. */
  asked: { id: number; said: string } | null
}

export interface Climbing {
  climb: {
    /** Null once they are not in the tree any more. */
    person: Person | null
    running: boolean
  }
  /** Why nobody comes next. */
  why: 'arretee' | 'introuvable' | 'en_cours' | 'attend' | 'confidentielle' | 'finie' | null
  next: Person | null
  /** The closest first; not all of them when they are too many. */
  people: Met[]
  met: number
  /** All those that the tree has, without the starting person. */
  ancestors: number
  finished: number
  /** Neither finished nor left aside. */
  left: number
}

/** Never told by the colour alone. */
export const MARKS: Record<Mark, { icon: IconName; said: string }> = {
  trouvee: { icon: 'check', said: 'trouvé' },
  rien: { icon: 'minus', said: 'rien trouvé' },
  a_refaire: { icon: 'turn', said: 'à refaire, le site n’a pas répondu' },
  a_chercher: { icon: 'round', said: 'à chercher' },
}

const KINDS: Record<string, string> = {
  naissance: 'naissance',
  mariage: 'mariage',
  deces: 'décès',
  recensement: 'recensement',
  armee: 'armée',
  notaire: 'notaire',
  presse: 'presse',
  cimetiere: 'cimetière',
  arbres: 'arbres en ligne',
}
export const kindName = (kind: string) => KINDS[kind] ?? kind

export const STATES: Record<Met['state'], string> = {
  finie: 'recherches finies',
  passee: 'vous passez cette personne',
  en_cours: 'recherche en cours',
  a_chercher: 'à chercher',
  attend: 'une question vous attend',
  confidentielle: 'personne confidentielle, jamais cherchée',
}

/** Seen from the starting person. */
export function generationName(generation: number): string {
  const close = ['', 'la personne de départ', 'ses parents', 'ses grands-parents', 'ses arrière-grands-parents']
  return close[generation] ?? `${generation}e\u00a0génération`
}

export const callOf = (person: Person) => usualName(person) || 'cette personne'

/** Whose turn it is: the one who is searched, else the one who comes next. */
export function turnIn({ people, next }: Climbing): { met: Met; now: boolean } | null {
  const now = people.find((one) => one.state === 'en_cours')
  const met = now ?? people.find((one) => one.person.id === next?.id)
  return met ? { met, now: now !== undefined } : null
}

/** Why it does not go on, or null when it does. */
export function whyStill(climbing: Climbing): string | null {
  const now = turnIn(climbing)?.now
  switch (climbing.why) {
    case 'introuvable':
      return 'Arrêtée : la personne de départ n’est plus dans l’arbre. Une autre remontée peut commencer depuis n’importe quelle fiche.'
    case 'arretee':
      return now ? 'Arrêtée : la recherche en cours va à son terme, aucune autre ne part.' : 'Arrêtée : « Reprendre » la fait repartir d’où elle était.'
    case 'attend':
      return 'Elle attend votre réponse : il n’y a rien d’autre à chercher d’ici là.'
    case 'confidentielle':
      return 'Elle s’arrête à une personne confidentielle, qui n’est jamais cherchée. La passer ouvre la branche de ses parents.'
    case 'finie':
      return 'Terminée : tout ce qui pouvait se chercher l’a été. Elle repartira d’elle-même si un parent entre dans l’arbre.'
    default:
      return null
  }
}

export function progressOf({ finished, ancestors }: Climbing): string {
  if (!ancestors) return 'Aucun de ses ancêtres n’est encore dans l’arbre.'
  return `${count(finished, 'personne finie', 'personnes finies')} sur ${(ancestors + 1).toLocaleString('fr-FR')} connues`
}

/** From one to three searches for each: two, more or less. */
const EACH = 2

/** Only an order: nobody knows how many ancestors are still to be found. */
export function durationOf(left: number, most: number): string {
  const nights = (left * EACH) / most
  if (nights <= 2) return 'une nuit ou deux'
  if (nights <= 8) return 'une semaine environ'
  if (nights <= 45) return 'quelques semaines'
  if (nights <= 330) return 'plusieurs mois'
  return nights <= 730 ? 'un à deux ans' : 'plusieurs années'
}

/** Those who stop their branch, then the others by generation. */
export function sortMet(people: Met[]): { blocked: Met[]; floors: Met[][] } {
  const blocks = ({ state }: Met) => state === 'attend' || state === 'confidentielle'
  const others = people.filter((one) => !blocks(one))
  const generations = [...new Set(others.map((one) => one.generation))].sort((one, other) => one - other)
  return { blocked: people.filter(blocks), floors: generations.map((at) => others.filter((one) => one.generation === at)) }
}
