/** What /api/reading/all answers: how many documents are read, and which ones are not. */
import { count } from '../news/words'
import { untilWhen, type Resting } from './words'

export interface Apart {
  id: string
  title: string
  /** Empty when the name of its group says it all. */
  why: string
}

export interface Progress {
  /** Whether the pages are read without being asked. */
  running: boolean
  /** Until when neither Codex nor Claude can be asked. */
  resting: Pick<Resting, 'until' | 'why'> | null
  /** Between two pages, at least. */
  minutes: number
  read: number
  waiting: number
  apart: Partial<Record<keyof typeof GROUPS, Apart[]>>
}

/** What is neither read nor waits, what the user can do something about first. */
export const GROUPS = {
  failed: ['en échec', 'en échec'],
  partial: ['lu en partie', 'lus en partie'],
  closed: ['qui ne s’ouvre pas', 'qui ne s’ouvrent pas'],
  illegible: ['illisible', 'illisibles'],
  removed: ['dont vous avez supprimé la lecture', 'dont vous avez supprimé la lecture'],
  private: ['gardé ici, confidentiel', 'gardés ici, confidentiels'],
  blank: ['où rien n’est écrit', 'où rien n’est écrit'],
  photo: ['photo : rien à lire', 'photos : rien à lire'],
} as const

/** "12 documents lus · 3 attendent". */
export function sayProgress({ read, waiting }: Progress): string {
  const done = read ? count(read, 'document lu', 'documents lus') : 'Aucun document lu'
  return `${done} · ${waiting ? count(waiting, 'attend', 'attendent') : 'aucun n’attend'}`
}

/** What comes next, or why nothing does. */
export function sayNext({ running, resting, minutes, waiting }: Progress, now = new Date()): string {
  if (!running) return 'En pause : rien n’est lu, sauf ce que vous demandez sur un document.'
  if (!waiting) return 'Un document ajouté sera lu tout seul.'
  if (resting && new Date(resting.until) > now) {
    const why = resting.why === 'quota' ? 'quota épuisé' : 'aucun ne répond'
    return `Codex et Claude sont au repos ${untilWhen(resting.until, now)} (${why}). Rien n’est à refaire.`
  }
  return `Une page toutes les ${minutes}\u00a0minutes au plus, jour et nuit, pour vous laisser vos quotas de Codex et de Claude.`
}
