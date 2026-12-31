/** What /api/reading answers about a document, and how to say it to the user. */
import { count, dayOf, hourOf } from '../news/words'
import { untilWhen, type Resting } from '../research/words'
import type { Area } from './view'

export interface Doubt {
  read: string
  /** The other reading; empty when there is none. */
  other: string
}

export interface Line {
  text: string
  /** In the French of today. */
  translation: string
  /** What one would look for there, "la date"; empty for most lines, and not there in a reading made before. */
  landmark?: string
  /** On the whole upright image; null when nobody knows. */
  place: Area | null
  doubts: Doubt[]
}

/** Who can read, the second one while the first one rests. */
export const READERS = { codex: 'Codex', claude: 'Claude' }
export type Model = keyof typeof READERS

/** In what capacity somebody was in an army or a party: what the text says, and when it does not. */
const STATUSES = {
  membre: 'À quel titre, d’après le texte : membre.',
  volontaire: 'À quel titre, d’après le texte : engagé volontaire.',
  appele: 'À quel titre, d’après le texte : appelé, par la conscription.',
  force: 'À quel titre, d’après le texte : incorporé de force.',
  non_dit: 'Le texte ne dit pas à quel titre : membre, volontaire, appelé ou forcé.',
  sans_objet: '',
}
export type Status = keyof typeof STATUSES
export const sayStatus = (status: Status) => STATUSES[status]

/** A remarkable fact, noted while the page was read. */
export interface Noted {
  title: string
  /** As the text names them; empty when it does not. */
  who: string
  /** 0 when the text does not say it. */
  year: number
  context: string
  status: Status
  /** The first one that says it, among all the lines. */
  line: number
}

/** What was not noted, or was refused by the application. */
export interface LeftOut {
  what: string
  why: string
  refused: boolean
}

/** Where to go in what was read: a line, or its page. */
export interface Spot {
  reading: number
  line: number | null
}

export interface Reading {
  id: number
  /** Nobody asked for it. */
  automatic: boolean
  /** Who read it, or tried last. */
  model: Model | null
  /** Once it is read: all of it, nothing written there, not legible, or not all of it. */
  found: 'lue' | 'vide' | 'illisible' | 'incomplete' | null
  /** What is not there when it is not all of it. */
  missing: string
  page: number
  /** What was sent of the upright image. */
  part: Area
  state: 'attend' | 'en_cours' | 'lue' | 'de_cote'
  /** In a row. */
  failures: number
  /** The last failure, or why it was set aside. */
  why: string
  asked: string
  read: string | null
  /** False when the file is not the one that was read: the places are those of another image. */
  same_file: boolean
  language: string
  /** Of this page alone. Not there in a reading made before the titles and the summaries. */
  title?: string
  summary?: string
  /** Not there in a reading made before facts were noted. */
  facts?: Noted[]
  left?: LeftOut[]
  acts: { title: string; lines: Line[] }[]
}

/** What the user can write; null where they did not, and empty when they want none. */
export interface Words {
  title: string | null
  summary: string | null
}

/** What a document is called and what it says, all pages together. */
export interface Caption {
  /** As a model wrote them; empty when none did. */
  title: string
  summary: string
  /** Where that comes from. */
  reading: number | null
  page: number | null
  own: Words
}

export interface Readings {
  /** Until when neither Codex nor Claude can be asked. */
  resting: Pick<Resting, 'until' | 'why'> | null
  /** Whether the pages are read by themselves. */
  running: boolean
  /** Why this document never leaves; null when it can. */
  kept: string | null
  /** The pages whose reading the user removed. */
  removed: number[]
  /** `outdated`: the file changed since the user wrote theirs. */
  caption: Caption & { outdated: boolean }
  /** The last one that was asked for first. */
  readings: Reading[]
}

/** As working.py: it is set aside after these. */
const TRIES = 3

export const isWaiting = ({ state }: Reading) => state === 'attend' || state === 'en_cours'

/** Where one that is not read yet is, and why it does not go forward. */
export function stateOf(
  { state, failures, why, automatic, model }: Reading,
  { resting, running }: Pick<Readings, 'resting' | 'running'>,
  now = new Date(),
): string {
  if (state === 'de_cote') return `Mise de côté. ${why}`
  if (state === 'en_cours') return `${READERS[model ?? 'codex']} est en train de la lire : une minute ou deux.`
  if (automatic && !running) return 'Elle attend : les lectures automatiques sont en pause.'
  if (resting && new Date(resting.until) > now) {
    return `Elle attend : ${reasonOf(resting)}. Rien ne part ${untilWhen(resting.until, now)}.`
  }
  if (failures) return `${why} Elle sera réessayée ${automatic ? 'après les autres pages' : 'd’ici quelques minutes'}, essai ${failures + 1} sur ${TRIES}.`
  return 'Elle attend son tour : quelques minutes, davantage si une recherche est en cours.'
}

const reasonOf = ({ why }: NonNullable<Readings['resting']>) =>
  why === 'quota' ? 'Codex et Claude sont au repos, quota épuisé' : 'ni Codex ni Claude ne répond sur le serveur'

/** Why there is nothing to read of this page yet. */
export function sayPage({ running, kept, removed }: Readings, page: number): string {
  if (kept) return kept
  if (removed.includes(page)) return 'Vous avez supprimé la lecture de cette page : elle ne revient que si vous la demandez.'
  if (running) return 'Cette page sera lue toute seule, à son tour.'
  return 'Cette page n’est pas encore lue, et les lectures automatiques sont en pause : elles se règlent dans « Recherches ».'
}

/** The whole page, and not a part of it that the user asked for. */
export const isWhole = ({ part: [x1, y1, x2, y2] }: Reading) => Math.max(x1, y1, 100 - x2, 100 - y2) < 1

/** A new reading has a new id even when the title of the document stays the same. */
export function factsOf(readings: Reading[]): string {
  return readings
    .filter((one) => one.state === 'lue' && one.same_file && isWhole(one) && (one.facts?.length || one.left?.length))
    .map((one) => one.id)
    .join(',')
}

/** That of the page that is shown, and all of the page before a part of it. Without any of this page, the last one. */
export function readingOf(read: Reading[], page: number): Reading {
  const there = read.filter((one) => one.page === page)
  return there.find(isWhole) ?? there[0] ?? read[0]
}

/** An older text can still be read, but its summary and landmarks do not describe this image. */
export function onPage(reading: Reading | null, page: number): Reading | null {
  return reading?.same_file && reading.page === page ? reading : null
}

/** The same for all of those that are not read yet, in a few words: the worst first. */
export function sayOthers(others: Reading[], { resting }: Pick<Readings, 'resting'>, now = new Date()): string {
  const aside = others.filter(({ state }) => state === 'de_cote').length
  if (aside) return `${count(aside, 'demande mise', 'demandes mises')} de côté : voir pourquoi`
  const many = count(others.length, 'autre demande', 'autres demandes')
  if (resting && new Date(resting.until) > now) return `${many} en attente : ${reasonOf(resting)}`
  if (others.some(({ failures }) => failures)) return `${many} en attente, après un échec`
  return `${many} sur ce document`
}

/** "à 14 h 30" today, "le 12 mars" before. */
function whenOf(at: string, now: Date): string {
  return new Date(at).toDateString() === now.toDateString() ? `à ${hourOf(at)}` : `le ${dayOf(at, now)}`
}
export const askedWhen = ({ asked, automatic }: Reading, now = new Date()) => `${automatic ? 'commencée' : 'demandée'} ${whenOf(asked, now)}`

/** To choose one among several. */
export function nameOf(one: Reading, pages: number, now = new Date()): string {
  const { page, acts, read, asked, found } = one
  const more = acts.length - 1
  return [
    pages > 1 && `Page ${page}`,
    acts.length ? (acts[0].title || 'Acte sans titre') + (more > 0 ? `, et ${count(more, 'autre', 'autres')}` : '') : found === 'vide' ? 'Rien d’écrit' : 'Rien de lisible',
    !isWhole(one) && 'une partie',
    `lue ${whenOf(read ?? asked, now)}`,
  ]
    .filter(Boolean)
    .join(' · ')
}

/** What is shown: the words of the user before those of a model. */
export const captionOf = ({ title, summary, own }: Caption) => ({ title: own.title ?? title, summary: own.summary ?? summary })

/** "Titre et résumé écrits par vous", nothing when both are of a model. */
export function sayOwn({ own }: Caption): string {
  const [title, summary] = [!!own.title, !!own.summary]
  if (title && summary) return 'Titre et résumé écrits par vous'
  return title ? 'Titre écrit par vous' : summary ? 'Résumé écrit par vous' : ''
}

export interface Landmark {
  name: string
  /** Among all the lines of the reading. */
  line: number
  /** What is written there, in French. */
  text: string
}

/** Of each act that has some, each thing once: where it is said first. */
export function landmarksOf({ acts }: Pick<Reading, 'acts'>): { title: string; landmarks: Landmark[] }[] {
  let first = 0
  return acts
    .map(({ title, lines }) => {
      const found = new Map<string, Landmark>()
      for (const [at, { landmark, translation, text }] of lines.entries()) {
        const key = landmark?.toLowerCase()
        if (landmark && key && !found.has(key)) found.set(key, { name: landmark, line: first + at, text: translation || text })
      }
      first += lines.length
      return { title, landmarks: [...found.values()] }
    })
    .filter(({ landmarks }) => landmarks.length)
}

/** "2 faits relevés, 1 écarté". */
export const sayNoted = (facts: Noted[], left: LeftOut[]): string =>
  [facts.length || !left.length ? count(facts.length, 'fait relevé', 'faits relevés') : '', left.length && count(left.length, 'fait écarté', 'faits écartés')]
    .filter(Boolean)
    .join(', ')

/** Who left it out. */
export const whoLeft = ({ refused }: Pick<LeftOut, 'refused'>) => (refused ? 'Refusé par l’application' : 'Écarté par l’IA')

export const linesOf = ({ acts }: Reading): Line[] => acts.flatMap(({ lines }) => lines)

/** The text of a line, cut where a doubt is, and the doubts whose words are not in it. */
export function piecesOf({ text, doubts }: Pick<Line, 'text' | 'doubts'>): {
  pieces: { text: string; doubt: number | null }[]
  apart: number[]
} {
  const found: { from: number; to: number; doubt: number }[] = []
  const apart: number[] = []
  const letter = (at: number) => /\p{L}|\p{N}/u.test(text[at] ?? '')
  for (const [doubt, { read }] of doubts.entries()) {
    const places: number[] = []
    if (read) for (let at = text.indexOf(read); at >= 0; at = text.indexOf(read, at + 1)) places.push(at)
    const free = places.filter((at) => found.every(({ from, to }) => at >= to || at + read.length <= from))
    // Rather a word than the middle of another one.
    const from = free.find((at) => !letter(at - 1) && !letter(at + read.length)) ?? free[0]
    if (from === undefined) apart.push(doubt)
    else found.push({ from, to: from + read.length, doubt })
  }
  const pieces: { text: string; doubt: number | null }[] = []
  let at = 0
  for (const { from, to, doubt } of found.sort((a, b) => a.from - b.from)) {
    if (from > at) pieces.push({ text: text.slice(at, from), doubt: null })
    pieces.push({ text: text.slice(from, to), doubt })
    at = to
  }
  if (at < text.length) pieces.push({ text: text.slice(at), doubt: null })
  return { pieces, apart }
}

/** "« Zélie », ou peut-être « Julie »". */
export function sayDoubt({ read, other }: Doubt): string {
  const said = read ? `« ${read} »` : 'Un mot'
  return other ? `${said}, ou peut-être « ${other} »` : `${said} : lecture incertaine`
}

/** A doubt among all those of a reading. */
export interface DoubtSpot {
  line: number
  doubt: number
}
export const spotsOf = (lines: Line[]): DoubtSpot[] => lines.flatMap(({ doubts }, line) => doubts.map((_, doubt) => ({ line, doubt })))

/** The one after where the user is, and after the last one the first again. */
export function nextSpot(spots: DoubtSpot[], line: number | null, doubt: number | null): DoubtSpot | undefined {
  const after = (one: DoubtSpot) => line === null || one.line > line || (one.line === line && one.doubt > (doubt ?? -1))
  return spots.find(after) ?? spots[0]
}

/** What a line says, for whoever hears it. */
export function sayLine({ text, translation, doubts }: Line, at: number, total: number): string {
  const french = translation && translation !== text ? `En français : ${translation}` : ''
  return [`Ligne ${at + 1} sur ${total}. ${text}`, french, ...doubts.map(sayDoubt)].filter(Boolean).join('. ')
}
