/** What /api/news answers, and how to say it to the user. */
import { fullName, of, PROOFS, type Person, type Proof } from '../ancestry'
import { eventName, type Titled } from '../person/known'

export type Kind = 'ancestor' | 'correction' | 'proof' | 'relative' | 'fact' | 'document' | 'lead'
export type Counts = Partial<Record<Kind | 'record' | 'searched' | 'unanswered' | 'import', number>>

export interface Change {
  what: string
  before: string
  after: string
}

/** One find. */
export interface Line {
  id: string
  kind: Kind
  /** The kind of record that it is about. */
  what: string
  /** `cited` when only a source or a document was added to it; `unlinked` for a document
   * or an event that was only taken off somebody. */
  state: 'new' | 'changed' | 'removed' | 'cited' | 'unlinked'
  person: Person | null
  others: Person[]
  /** Those whose place was taken: they left the fan with their ancestors. */
  replaces?: Person[]
  /** Those who were taken off, when nobody takes their place. */
  gone?: Person[]
  /** A document that was only chosen as a portrait. */
  portrait?: boolean
  at: string
  proof: Proof | 'candidat' | null
  tie?: { as: 'father' | 'mother' | 'child' | 'partner'; people: Person[] }
  type?: string
  date?: string
  place?: string
  label?: string
  changes?: Change[]
  cancelled: { id: string; at: string } | null
  document: Titled | null
  source: string
}

export interface Session {
  id: string
  at: string
  counts: Counts
  /** What puts it back, when nothing is left of it. */
  cancelled: string | null
  over: boolean
}

export interface Task {
  id: number
  at: string
  kind: 'acte' | 'fusion' | 'paiement' | 'question'
  /** What stopped the browser of the search. */
  why: '' | 'refus' | 'morceaux'
  person: Person | null
  said: string
  address: string
  done: number
}

export interface Searched {
  id: number
  at: string
  person: Person | null
  place: string
  sought: string
  /** 0 when the site did not answer. */
  answered: number
}

export interface Yours {
  id: string
  at: string
  lines: Line[]
  /** What puts it back. */
  cancelled: { id: string; at: string } | null
}

export interface News {
  /** What « Vu » sends back. Null when it was already seen. */
  mark: string | null
  since: string | null
  seen?: string | null
  new: boolean
  /** How many were seen before. */
  sheets: number
  counts: Counts
  lines: Line[]
  /** Those who shine in the fan. */
  people: string[]
  sessions: Session[]
  imports: { at: string; people: number; documents: number }[]
  /** What the user did themselves, one save at a time. It is never news. */
  yours: Yours[]
  searched: Searched[]
  waiting: Task[]
  /** How many more wait and are not in `waiting`. */
  unsaid: number
}

export interface Seen {
  id: number
  since: string | null
  seen: string
  counts: Counts
}

export interface Undoing {
  /** The search it came with, to cancel it whole. */
  session: string | null
  /** What stops it: another search, to cancel first. */
  later: string | null
  what: 'line' | 'session' | 'cancelled' | 'yours'
  at: string
  digest: string
  nothing: boolean
  counts: Counts
  lines: Line[]
  /** What rests on it, and goes too. */
  also: {
    what: string
    yours: boolean
    person?: Person | null
    people?: Person[]
    type?: string
    date?: string
    /** The source and the page of a record. */
    label?: string
    /** It is about something said above, that another search changed since. */
    changed?: boolean
  }[]
  more: number
  /** Those whose place was taken, and who have it again. */
  returns: { what: 'father' | 'mother' | 'event' | 'child'; person: Person; people?: Person[]; type?: string; date?: string }[]
  stops: { why: 'changed' | 'missing' | 'centre' | 'together' | 'over'; at: string | null; by: string; type: string; person: Person | null }[]
}

/** The groups of the sheet, the most important first, and how many lines each shows at once. */
export const GROUPS: { kind: Kind; name: string; most: number }[] = [
  { kind: 'ancestor', name: 'Ancêtres trouvés', most: 5 },
  { kind: 'correction', name: 'Corrections', most: 3 },
  { kind: 'proof', name: 'Mieux prouvé', most: 3 },
  { kind: 'relative', name: 'Dans la famille', most: 3 },
  { kind: 'fact', name: 'Dans leur vie', most: 3 },
  { kind: 'document', name: 'Documents', most: 0 },
  { kind: 'lead', name: 'Pistes', most: 0 },
]

const FIGURES: [keyof Counts, string, string][] = [
  ['ancestor', 'ancêtre', 'ancêtres'],
  ['record', 'acte', 'actes'],
  ['correction', 'correction', 'corrections'],
  ['relative', 'autre personne', 'autres personnes'],
  ['document', 'document', 'documents'],
  ['lead', 'piste', 'pistes'],
  ['searched', 'recherche sans résultat', 'recherches sans résultat'],
]
/** Said only when there is nothing else: most of them come with a record. */
const SMALL: typeof FIGURES = [
  ['proof', 'fait mieux prouvé', 'faits mieux prouvés'],
  ['fact', 'fait', 'faits'],
  ['unanswered', 'site qui n’a pas répondu', 'sites qui n’ont pas répondu'],
  ['import', 'import', 'imports'],
]

export function count(number: number, one: string, many: string): string {
  // The number never stays alone at the end of a line.
  return `${number.toLocaleString('fr-FR')}\u00a0${number > 1 ? many : one}`
}

/** "3 ancêtres, 5 actes, 2 corrections". */
export function figures(counts: Counts): string {
  const said = (some: typeof FIGURES) => some.flatMap(([kind, ...words]) => (counts[kind] ? [count(counts[kind], ...words)] : []))
  const most = said(FIGURES)
  return (most.length ? most : said(SMALL)).join(', ')
}

/** "12 mars", with the year when it is not this one. */
export function dayOf(at: string, now = new Date()): string {
  const day = new Date(at)
  const year = day.getFullYear() === now.getFullYear() ? undefined : 'numeric'
  return day.toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year }).replace(/^1 /, '1er ')
}

export function hourOf(at: string): string {
  return new Date(at).toLocaleTimeString('fr-FR', { hour: 'numeric', minute: '2-digit' }).replace(':', ' h ')
}

/** "Depuis le 12 mars". */
export function sinceWhen(at: string | null, now = new Date()): string {
  if (!at) return 'Depuis le début'
  const today = new Date(at).toDateString() === now.toDateString()
  return today ? `Depuis aujourd’hui, ${hourOf(at)}` : `Depuis le ${dayOf(at, now)}`
}

const both = (people: Person[]) => people.map(fullName).join(' et ')

type Words = [string, string, string]
const word = (person: Person | null, [woman, man, either]: Words) =>
  person?.sex === 'F' ? woman : person?.sex === 'M' ? man : either

const RELATIONS: Record<string, string> = {
  Birth: 'par le sang',
  Adopted: 'par adoption',
  Stepchild: 'par remariage',
  Foster: 'famille d’accueil',
  Unknown: 'inconnu',
  None: 'aucun',
}
const SEXES: Record<string, string> = { F: 'femme', M: 'homme', X: 'autre', U: 'inconnu' }

const CHANGED: Record<string, string> = {
  date: 'date',
  place: 'lieu',
  type: 'nature',
  description: 'précision',
  name: 'nom',
  call: 'prénom usuel',
  nick: 'surnom',
  sex: 'sexe',
  private: 'confidentielle',
  father: 'père',
  mother: 'mère',
  father_relation: 'lien avec le père',
  mother_relation: 'lien avec la mère',
  label: 'nom',
  coordinates: 'coordonnées',
  title: 'titre',
  page: 'page',
}

/** What was corrected, before and after. The proof has a tag of its own. */
export function changesOf(line: Line): { name: string; before: string; after: string }[] {
  return (line.changes ?? [])
    .filter((one) => !one.what.endsWith('proof'))
    .map(({ what, before, after }) => {
      const say = (value: string) => {
        if (what === 'private') return value ? 'oui' : 'non'
        if (!value) return 'rien'
        if (what === 'type') return line.what === 'event' ? eventName(value) : value
        if (what === 'sex') return SEXES[value] ?? value
        return what.endsWith('_relation') ? (RELATIONS[value] ?? value) : value
      }
      return { name: CHANGED[what] ?? what, before: say(before), after: say(after) }
    })
}

/** The proof that it had: "sans source". Empty when it is still the same. */
export function proofBefore(line: Line): string {
  const change = line.changes?.find((one) => one.what.endsWith('proof'))
  if (!change || change.before === line.proof) return ''
  return change.before === 'candidat' ? 'piste' : (PROOFS[change.before as Proof] ?? '')
}

/** Whom or what the line is about. */
export function titleOf(line: Line): string {
  const people = [line.person, ...line.others].filter((one) => one !== null)
  if (people.length && (line.what !== 'media' || line.state === 'removed')) return both(people)
  return line.label || (people.length ? both(people) : 'Détail de l’arbre')
}

/** What is said of them: "père de Donatien Tisserel", "Naissance · 3 mai 1853". */
export function detailOf(line: Line): string {
  const replaced = line.what === 'family' ? [] : (line.replaces ?? [])
  return [factOf(line), replaced.length && `à la place ${of(both(replaced))}`].filter(Boolean).join(' · ')
}

function factOf(line: Line): string {
  const { what, state, tie, person } = line
  if (what === 'person') {
    if (!tie) return state === 'new' ? 'sans lien connu' : 'fiche corrigée'
    return tieOf(person, tie)
  }
  if (what === 'child') {
    if (line.gone?.length) return `lien avec ${both(line.gone)} retiré`
    if (!tie || state === 'removed') return `lien avec ${tie ? both(tie.people) : 'ses parents'} retiré`
    if (state === 'new') return tieOf(person, tie)
    return `lien avec ${both(tie.people)}`
  }
  if (what === 'event') {
    const said = [eventName(line.type ?? ''), line.date, line.place?.split(',')[0]].filter(Boolean).join(' · ')
    if (line.gone?.length) return `${said} : ${both(line.gone)} n’y ${line.gone.length > 1 ? 'sont' : 'est'} plus`
    return state === 'removed' ? `${said} : retiré` : said
  }
  if (what === 'name' && state === 'changed') return 'nom corrigé'
  if (what === 'name') return state === 'removed' ? `nom retiré : ${line.label}` : `autre nom : ${line.label}`
  if (what === 'family') return state === 'removed' ? 'couple retiré' : 'couple'
  if (what === 'note') return state === 'removed' ? 'note retirée' : 'note ajoutée'
  if (what === 'media') {
    const people = both([person, ...line.others].filter((one) => one !== null))
    if (state === 'removed') return 'photo supprimée'
    if (state === 'changed') return 'document corrigé'
    if (state === 'unlinked' && people) return `retiré de la fiche ${of(people)}`
    if (line.portrait && people) return `portrait ${of(people)}`
    return people || 'ajouté à l’arbre'
  }
  if (what === 'place' && line.changes?.some((one) => one.what === 'coordinates' && !one.before)) return 'lieu placé sur la carte'
  const names: Record<string, string> = { place: 'lieu', source: 'source', citation: 'source', repository: 'archives' }
  return `${names[what] ?? 'détail'} ${state === 'removed' ? 'retiré' : 'corrigé'}`
}

function tieOf(person: Person | null, { as, people }: NonNullable<Line['tie']>): string {
  const names = both(people)
  if (as === 'partner') return `en couple avec ${names}`
  if (as === 'child') return `${word(person, ['fille', 'fils', 'enfant'])} ${of(names)}`
  return `${as === 'father' ? 'père' : 'mère'} ${of(names)}`
}

const TASKS: Record<Task['kind'], string> = {
  acte: 'Acte à télécharger',
  fusion: 'Deux fiches à réunir ?',
  paiement: 'Accès payant',
  question: 'Une question',
}
/** Seen or refused: never that nothing was found. */
const STOPPED: Record<Exclude<Task['why'], ''>, string> = {
  refus: 'Ce site refuse les robots : page à ouvrir vous-même',
  morceaux: 'Registre consultable, image entière indisponible',
}
export const taskName = (task: Pick<Task, 'kind' | 'why'>) => (task.why ? STOPPED[task.why] : TASKS[task.kind])

/** What goes with what is cancelled: "Anselme Tisserel", "le portrait de Paul". */
export function alsoOf(one: Undoing['also'][number]): string {
  const name = one.person ? fullName(one.person) : ''
  const yours = one.yours ? ', ajouté par vous' : ''
  if (one.what === 'record') return `l’acte « ${one.label || 'sans titre'} »${name && `, pour ${name}`}`
  if (one.changed) {
    const what = one.what === 'event' ? `${eventName(one.type ?? '')}, ${name}` : one.what === 'child' ? `le lien ${of(name)} avec ses parents` : name
    return `${what || 'un détail de l’arbre'} : ce qu’une autre recherche y a changé depuis`
  }
  if (one.what === 'portrait') return `le portrait ${of(name)}, choisi par vous`
  if (one.what === 'photo') return `le lien ${of(name)} avec une photo, qui reste dans les documents`
  if (one.what === 'event')
    return [[eventName(one.type ?? ''), one.date].filter(Boolean).join(' · '), name].filter(Boolean).join(', ') + yours
  if (one.what === 'child') return `le lien ${of(name)} avec ${both(one.people ?? [])}${yours}`
  if (one.what === 'name') return `un autre nom ${of(name)}${yours}`
  if (one.what === 'note') return 'une note que vous avez ajoutée'
  return name + yours
}

/** Who is there again: "Paul Tisserel, père de Jeanne Tisserel". */
export function returnOf({ what, person, people = [], type, date }: Undoing['returns'][number]): string {
  const name = fullName(person)
  if (what === 'event') return `${name}, ${[eventName(type ?? ''), date].filter(Boolean).join(' · ')}`
  if (!people.length) return name
  if (what === 'child') return `${name}, ${word(person, ['fille', 'fils', 'enfant'])} ${of(both(people))}`
  return `${name}, ${what === 'father' ? 'père' : 'mère'} ${of(both(people))}`
}

/** Why it cannot be done: always something that the user can look at. */
export function stopOf({ why, at, by, type, person }: Undoing['stops'][number]): string {
  const name = person ? fullName(person) : 'un détail de l’arbre'
  const what = type ? `${eventName(type)}, ${name}` : name
  if (why === 'over') return 'La photo a quitté la corbeille après 30 jours : elle ne peut plus revenir.'
  if (why === 'centre') return `${name} est au centre de l’arbre.`
  if (why === 'missing') return `${what} : cela repose sur un autre ajout annulé. Rétablissez-le d’abord.`
  if (why === 'together') return `${what} : le même acte donne aussi l’autre parent. Annulez plutôt toute la recherche.`
  const who = { you: 'par vous', search: 'par une autre recherche', import: 'par un import' }[by]
  const when = at ? ` le ${dayOf(at)}` : ' depuis'
  return `${what} : changé${when}${who ? ` ${who}` : ''}.`
}
