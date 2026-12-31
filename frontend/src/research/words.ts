/** What /api/research answers, and how to say it to the user. */
import { fullName, type Person } from '../ancestry'
import { count, dayOf } from '../news/words'

/** One thing to look for. */
export interface Line {
  id: number
  at: string
  /** Empty: all that is missing about this person. */
  question: string
  /** Null too when they are not in the tree any more. */
  person: Person | null
  /** 1 when a search proposed it, not the user. */
  proposed: number
  /** 1 when it is one of the climb. */
  of_climb: number
  state: 'a_faire' | 'en_cours' | 'a_relire' | 'attend' | 'finie' | 'de_cote'
  started: string | null
  /** Since when Codex reads for it: null when it does not now. */
  reading: string | null
  /** 1 once it is decided what goes in the tree. */
  writing: number
  /** In a row. */
  failures: number
  report: string
  ended: string | null
  /** When the question that it waits for is asked again. */
  later: string | null
}

export interface Pace {
  running: boolean
  /** Hours of Paris, wherever the server is. */
  start: number
  end: number
  /** How many in a night. */
  most: number
}

export interface Resting {
  model: 'claude' | 'codex'
  until: string
  why: 'quota' | 'absent'
}

export interface Asked {
  id: number
  at: string
  said: string
  person: Person | null
}

/** What the user tells all the searches. */
export interface Instructions {
  /** Empty when there is nothing. */
  said: string
  /** False once it may have named somebody who was not to be told: no search has it any more. */
  told: boolean
}

export interface Research {
  pace: Pace
  instructions: Instructions
  resting: Resting[]
  /** The only question to ask now. */
  asked: Asked | null
  /** Whose ancestors are searched one after the other. */
  climb: { id: string; running: boolean } | null
  queue: Line[]
  ended: Line[]
  /** Another number once the searches wrote in the tree. */
  written: number
}

/** As research.py allows it. */
export const MOST = 10

const PARIS = 'Europe/Paris'

export const hourName = (hour: number) => (hour ? `${hour}\u00a0h` : 'minuit')

/** "En marche · de 1 h à 6 h · 2 questions par nuit au plus". */
export function paceOf({ running, start, end, most }: Pace): string {
  if (!running) return 'À l’arrêt'
  return `En marche · de ${hourName(start)} à ${hourName(end)} · ${count(most, 'question', 'questions')} par nuit au plus`
}

/** Whether a search may start now. The hours can go over midnight. */
export function isTime({ start, end }: Pace, now = new Date()): boolean {
  const said = new Intl.DateTimeFormat('en-GB', { hour: 'numeric', hourCycle: 'h23', timeZone: PARIS }).format(now)
  const hour = Number(said)
  return start < end ? hour >= start && hour < end : hour >= start || hour < end
}

/** Why nothing is looked for at the moment. `coming`: the climb has somebody to search,
 * who only comes in the queue when their turn does. */
export function whyIdle({ pace, queue, resting, climb }: Research, now = new Date(), coming = false): string {
  if (!pace.running) return 'Rien n’est cherché : les recherches sont à l’arrêt.'
  const ready = (one: Line) => one.state === 'a_faire' && (!one.of_climb || climb?.running)
  if (!coming && !queue.some(ready)) {
    if (!queue.length) return 'Rien à chercher : la liste est vide, et rien n’est consommé.'
    if (queue.some((one) => one.state === 'a_faire')) return 'Ce qui reste est à la remontée, qui est arrêtée.'
    const again = queue.every((one) => isLater(one, now))
    return again ? 'Ce qui reste attend une question remise à plus tard.' : 'Ce qui reste attend votre réponse.'
  }
  if (resting.some((one) => one.model === 'claude' && new Date(one.until) > now)) return 'Rien ne part tant que Claude est au repos.'
  if (!isTime(pace, now)) return `La prochaine recherche partira après ${hourName(pace.start)}, heure de Paris.`
  return 'La prochaine recherche part bientôt, sauf si la limite de la nuit est atteinte.'
}

/** Those among which a line can move, as research.py ranks them. */
export function peersOf(line: Line, { queue, climb }: Research): Line[] {
  const rank = (one: Line) => (one.of_climb ? 1 : one.proposed && climb?.running ? 2 : 0)
  return queue.filter((one) => one.state === 'a_faire' && rank(one) === rank(line))
}

/** "jusqu’à 15 h 40", with the day when it is not today. */
export function untilWhen(until: string, now: Date): string {
  const at = new Date(until)
  const day = (date: Date) => date.toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', timeZone: PARIS })
  const hour = at.toLocaleTimeString('fr-FR', { hour: 'numeric', minute: '2-digit', timeZone: PARIS }).replace(':', '\u00a0h\u00a0')
  return day(at) === day(now) ? `jusqu’à ${hour}` : `jusqu’au ${day(at).replace(/^1 /, '1er ')}, ${hour}`
}

/** Until when a model rests, why, and what that stops. */
export function restOf({ model, until, why }: Resting, now = new Date()): string {
  const [name, stops] = {
    claude: ['Claude', 'aucune recherche n’avance d’ici là'],
    codex: ['Codex', 'ce que Claude trouve attend sa relecture'],
  }[model]
  return `${name} est au repos ${untilWhen(until, now)} (${why === 'quota' ? 'quota épuisé' : 'il ne répond pas'}) : ${stops}.`
}

/** What a search goes through, for the bar and in words: the colour never says it alone. */
export const STEPS = 3
export function stepOf(line: Line, now = new Date()): { at: number; said: string } {
  const since = (said: string, at: string | null) => [said, sinceOf(at, now)].filter(Boolean).join(' · ')
  if (line.state !== 'a_relire') return { at: 1, said: since('Claude cherche', line.started) }
  if (line.writing) return { at: 3, said: 'Écriture dans l’arbre de ce qui est confirmé' }
  if (line.reading) return { at: 2, said: since('Codex relit les mêmes pièces sans voir la réponse', line.reading) }
  return { at: 2, said: 'Claude a cherché, Codex doit relire les mêmes pièces sans voir la réponse' }
}

function sinceOf(at: string | null, now: Date): string {
  if (!at) return ''
  const minutes = Math.floor((now.getTime() - new Date(at).getTime()) / 60_000)
  if (minutes < 1) return 'depuis un instant'
  if (minutes < 60) return `depuis ${minutes}\u00a0min`
  return minutes < 24 * 60 ? `depuis ${Math.floor(minutes / 60)}\u00a0h` : `depuis le ${dayOf(at, now)}`
}

/** What it is about, in one line. */
export function titleOf({ question, person }: Line): string {
  if (question) return question
  return person ? `Tout ce qui manque sur ${fullName(person)}` : 'Une personne qui n’est plus dans l’arbre'
}

/** This very question about this person, whatever became of it. */
export function findLine({ queue, ended }: Research, question: string, person: string): Line | null {
  return [...queue, ...ended].find((one) => one.question === question && one.person?.id === person) ?? null
}

const isLater = ({ later }: Line, now: Date) => later !== null && new Date(later) > now

/** What else there is to know of a line that has not ended. */
export function detailOf(line: Line, now = new Date()): string {
  const waits = isLater(line, now) ? `question remise à plus tard, reposée le ${dayOf(line.later!, now)}` : 'attend votre réponse'
  return [
    line.state === 'attend' && waits,
    line.proposed && 'proposée par une recherche',
    line.failures && `${count(line.failures, 'échec', 'échecs')} de suite, mise de côté au troisième`,
  ]
    .filter(Boolean)
    .join(' · ')
}
