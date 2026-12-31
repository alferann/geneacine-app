/** What /api/person answers, and how to say it to the user. */
import { fullName, kinship, of, type Person, type Proof, type Role } from '../ancestry'
import type { Area } from '../viewer/view'

export interface Corners {
  x1: number
  y1: number
  x2: number
  y2: number
}

/** A document, as it is named wherever it can be opened. */
export interface Titled {
  id: string
  title: string
  /** Its file is not where the tree says. */
  missing: boolean
  /** Who wrote this title, when it is not that of the tree: a model that read it, or the user. */
  by?: 'model' | 'user' | null
  /** Of a detail that the user cut out: the document that it comes from, and where. */
  cut?: Cut
}

export interface Cut {
  id: string
  title: string
  page: number
  part: Area
  /** The file of the document is another one since. */
  outdated?: boolean
}

export interface Attended extends Person {
  /** What they did there, as Gramps writes it. */
  role: string
}

export interface LifeEvent {
  id: string
  type: string
  date: string
  place: string
  description: string
  proof: Proof | 'candidat'
  /** What the person of the panel did there. */
  role: string
  people: Attended[]
  documents: Titled[]
  /** Does not agree with the version before, which is better proved. */
  other?: true
}

export interface Relative extends Person {
  role: Role
  proof: Proof
  relation: string
}

export interface Sibling extends Person {
  half: boolean
  adopted: boolean
}

/** What a source or a note is about: a type of event, or a kind of record. */
export interface About {
  what: string
  lead?: true
}

export interface Kin {
  /** Generations from you up to the closest common ancestor, then down to them. */
  up: number
  down: number
  side: Role | null
  adopted: boolean
  half: boolean
}

/** Computed each time from the dates, never written in the tree. */
export interface Presumed {
  living: boolean
  rule: 'birth' | 'event' | 'relative' | 'conflict' | 'unknown'
  born_by: string | null
  event: string | null
  through: Person[]
  /** Presumed dead by their birth, that other dates contradict. */
  conflict: boolean
}

export interface Attribute {
  type: string
  value: string
}

export interface Source {
  id: string
  title: string
  author: string
  publication: string
  attributes: Attribute[]
  documents: Titled[]
  repositories: { name: string; call_number: string }[]
  /** On the source itself, whoever it is cited for. */
  notes: Omit<Note, 'about'>[]
  citations: {
    page: string
    date: string
    attributes: Attribute[]
    doubtful: boolean
    about: About[]
    documents: Titled[]
  }[]
}

export interface Note {
  type: string
  text: string
  preformatted: number
  private: number
  about: About[]
}

export interface Known extends Person {
  /** Whether the tree says who "you" are. */
  rooted: boolean
  /** Confidential: nothing of them leaves. */
  private: boolean
  nick: string
  names: { type: string; name: string }[]
  /** Null when their death is recorded. */
  presumed: Presumed | null
  /** Null when nothing in the tree links them to you by blood. */
  kin: Kin | null
  /** From them down to you. */
  paths: { count: number; shown: Person[][] }
  events: LifeEvent[]
  /** What has no date. A birth or a death without one stays in `events`. */
  undated: LifeEvent[]
  documents: Titled[]
  /** Where they are in the pictures, in percent of the upright image. */
  frames: ({ media: string; portrait: number } & Corners)[]
  family: {
    parents: Relative[]
    siblings: Sibling[]
    unions: { type: string; partner: Person | null; children: Relative[] }[]
  }
  sources: Source[]
  notes: Note[]
  leads: { events: LifeEvent[]; people: (Person & { as: Role | 'child' })[] }
}

/** In French; what is not in the table is already in the words of the user. */
export function say(table: Record<string, string>, key: string, unknown = key): string {
  return Object.hasOwn(table, key) ? table[key] : unknown
}

const EVENTS: Record<string, string> = {
  Adopted: 'Adoption',
  'Adult Christening': 'Baptême d’adulte',
  'Alternate Marriage': 'Autre mariage',
  Annulment: 'Annulation du mariage',
  Baptism: 'Baptême',
  'Bar Mitzvah': 'Bar-mitsva',
  'Bas Mitzvah': 'Bat-mitsva',
  'Bat Mitzvah': 'Bat-mitsva',
  Birth: 'Naissance',
  Blessing: 'Bénédiction',
  Burial: 'Inhumation',
  'Cause Of Death': 'Cause du décès',
  Census: 'Recensement',
  Christening: 'Baptême',
  Confirmation: 'Confirmation',
  Cremation: 'Crémation',
  Death: 'Décès',
  Degree: 'Diplôme',
  Divorce: 'Divorce',
  'Divorce Filing': 'Demande de divorce',
  Education: 'Études',
  Elected: 'Élection',
  Emigration: 'Émigration',
  Engagement: 'Fiançailles',
  'First Communion': 'Première communion',
  Graduation: 'Diplôme',
  Immigration: 'Immigration',
  Marriage: 'Mariage',
  'Marriage Banns': 'Bans de mariage',
  'Marriage Contract': 'Contrat de mariage',
  'Marriage License': 'Autorisation de mariage',
  'Marriage Settlement': 'Contrat de mariage',
  'Medical Information': 'Santé',
  'Military Service': 'Service militaire',
  Naturalization: 'Naturalisation',
  'Nobility Title': 'Titre de noblesse',
  'Number of Marriages': 'Nombre de mariages',
  Occupation: 'Métier',
  Ordination: 'Ordination',
  Probate: 'Succession',
  Property: 'Propriété',
  Religion: 'Religion',
  Residence: 'Domicile',
  Retirement: 'Retraite',
  Unknown: 'Événement',
  Will: 'Testament',
}

const RECORDS: Record<string, string> = {
  person: 'la personne',
  name: 'son nom',
  child: 'le lien avec ses parents',
  family: 'son couple',
  citation: 'une source',
}

export function eventName(type: string): string {
  return say(EVENTS, type)
}

/** "Naissance, son nom", for what a source or a note is about. */
export function aboutWhat(about: About[]): string {
  return about
    .map(({ what, lead }) => say(RECORDS, what, eventName(what)) + (lead ? ' (piste)' : ''))
    .join(', ')
}

const THEIRS = ['Primary', 'Family', 'Bride', 'Groom']
const ROLES: Record<string, string> = {
  Aide: 'Aide',
  Celebrant: 'Officiant',
  Clergy: 'Prêtre',
  Informant: 'Déclarant',
  Resident: 'Habitant',
  Unknown: 'Présent',
  Witness: 'Témoin',
}

/** What they did at an event of somebody else; null when it is theirs. */
export function roleName(role: string): string | null {
  return THEIRS.includes(role) ? null : say(ROLES, role)
}

/** The others at an event, grouped: "avec " or "d’" first, then "Témoins : ". */
export function companions(event: LifeEvent): [string, Attended[]][] {
  const theirs = ''
  const groups = new Map<string, Attended[]>([[theirs, []]])
  for (const one of event.people) {
    const role = roleName(one.role) ?? theirs
    groups.set(role, [...(groups.get(role) ?? []), one])
  }
  return [...groups]
    .filter(([, people]) => people.length)
    .map(([role, people]) => {
      if (role) return [`${role}${people.length > 1 && Object.values(ROLES).includes(role) ? 's' : ''} : `, people]
      const name = fullName(people[0])
      return [roleName(event.role) ? of(name).slice(0, -name.length) : 'avec ', people]
    })
}

export const NAME_TYPES: Record<string, string> = {
  'Also Known As': 'aussi',
  'Birth Name': 'à la naissance',
  'Married Name': 'nom marital',
  Unknown: 'aussi',
}

export const NOTE_TYPES: Record<string, string> = {
  Research: 'Recherche',
  Transcript: 'Transcription',
  'To Do': 'À faire',
  'Source text': 'Texte de la source',
}

/** How a parent or a child is one: nothing to say when it is by birth. */
const RELATIONS: Record<string, string> = {
  Birth: '',
  Unknown: '',
  Adopted: 'par adoption',
  Foster: 'famille d’accueil',
  Sponsored: 'parrainage',
  Stepchild: 'par alliance',
}

export function relationName(relation: string): string {
  return relation === 'None' ? 'sans lien de parenté' : say(RELATIONS, relation)
}

/** "père, autre version", or "Tuteur": a guardian is not a father. */
export function parentName(one: Relative, parents: Relative[]): string {
  const relation = relationName(one.relation)
  if (!Object.hasOwn(RELATIONS, one.relation)) return relation
  const name = one.role === 'father' ? 'père' : 'mère'
  if (relation) return `${name} · ${relation}`
  // Two fathers by birth cannot both be: the first is the best proved.
  const born = parents.find(
    (other) => other.role === one.role && Object.hasOwn(RELATIONS, other.relation) && !RELATIONS[other.relation],
  )
  return born === one ? name : `${name}, autre version`
}

export const UNIONS: Record<string, string> = {
  Unknown: '',
  'Civil Union': 'union civile',
  Married: 'mariés',
  Unmarried: 'non mariés',
}

type Words = [woman: string, man: string, either: string]
const HALF: Words = ['demi-sœur', 'demi-frère', 'demi-frère ou demi-sœur']

function word(sex: Person['sex'], [woman, man, either]: Words): string {
  return sex === 'F' ? woman : sex === 'M' ? man : either
}

/** Beside a brother or a sister, when they are not wholly one by blood. */
export function siblingName({ sex, half, adopted }: Sibling): string {
  return half ? word(sex, HALF) : adopted ? 'par adoption' : ''
}

/** "arrière-grand-tante, côté maternel", from you. */
export function kinName(sex: Person['sex'], kin: Kin): string {
  const { up, down, side, adopted, half } = kin
  const by = adopted ? ' (par adoption)' : ''
  if (!up && !down) return 'vous'
  if (!down) return kinship(sex, up + 1, side!) + by
  const great = (generations: number, words: Words) => {
    const prefix = 'arrière-'.repeat(Math.max(0, generations))
    const named = word(sex, words)
    return prefix ? named.split(' ou ').map((part) => prefix + part).join(' ou ') : named
  }
  if (!up) {
    if (down > 4) return `${word(sex, ['descendante', 'descendant', 'descendant'])} à la ${down}e génération${by}`
    const words: Words =
      down === 1 ? ['fille', 'fils', 'enfant'] : ['petite-fille', 'petit-fils', 'petit-enfant']
    return great(down - 2, words) + by
  }
  if (up === 1) {
    if (down === 1) return word(sex, half ? HALF : ['sœur', 'frère', 'frère ou sœur']) + by
    if (down > 5) return `${word(sex, ['descendante', 'descendant', 'descendant'])} d’un frère ou d’une sœur${by}`
    const words: Words =
      down === 2
        ? ['nièce', 'neveu', 'neveu ou nièce']
        : ['petite-nièce', 'petit-neveu', 'petit-neveu ou petite-nièce']
    return great(down - 3, words) + by
  }
  const way = side === 'father' ? 'côté paternel' : 'côté maternel'
  if (down === 1) {
    if (up > 5) {
      const sibling = word(sex, ['sœur', 'frère', 'frère ou sœur'])
      return `${sibling} d’un ancêtre à la ${up}e génération, ${way}${by}`
    }
    const words: Words =
      up === 2
        ? ['tante', 'oncle', 'oncle ou tante']
        : ['grand-tante', 'grand-oncle', 'grand-oncle ou grand-tante']
    return `${great(up - 3, words)}, ${way}${by}`
  }
  return `${word(sex, ['cousine', 'cousin', 'cousin ou cousine'])}, ${way}${by}`
}

export function presumedName(sex: Person['sex'], { living, conflict }: Pick<Presumed, 'living' | 'conflict'> & Partial<Presumed>): string {
  const words: Words = living
    ? ['Présumée vivante', 'Présumé vivant', 'Présumé vivant']
    : ['Présumée décédée', 'Présumé décédé', 'Décès présumé']
  const name = word(sex, words)
  return conflict ? `${name} · dates contradictoires` : name
}

/** What makes think that somebody may still be alive, or not. */
export function whyPresumed({ living, rule, born_by, event, through, conflict }: Presumed): string {
  const doubt = 'Dans le doute, l’application tient la personne pour vivante.'
  if (rule === 'conflict') return `Ses dates et celles de ses proches se contredisent. ${doubt}`
  if (rule === 'unknown') return `Aucune date utilisable, même chez ses proches. ${doubt}`
  const from = [...through.map(fullName), eventName(event ?? '').toLowerCase()].join(', ')
  return (
    `Aucun décès n’est noté, et la naissance date au plus tard du ${born_by}, ` +
    (living ? 'il y a 110 ans ou moins' : 'il y a plus de 110 ans') +
    (rule === 'birth' ? '.' : ` (d’après : ${from}).`) +
    (conflict ? ' Mais ses dates et celles de ses proches se contredisent : l’une d’elles est à corriger.' : '')
  )
}

export interface Piece {
  text: string
  href?: string
}

const ENDS = ".,;:!?'’…"

/** The addresses of a text, which came from outside: only http and https are links. */
export function findLinks(text: string): Piece[] {
  return text.split(/(\bhttps?:\/\/[^\s<>"«»]+)/i).flatMap((part, i): Piece[] => {
    if (i % 2 === 0) return part ? [{ text: part }] : []
    // The end of a sentence is not in the address, nor the parenthesis around it.
    const ends = part.includes('(') ? ENDS : `${ENDS})`
    let end = part.length
    while (ends.includes(part[end - 1])) end--
    const address = part.slice(0, end)
    const rest = part.slice(address.length)
    const link = URL.canParse(address) ? { text: address, href: address } : { text: address }
    return rest ? [link, { text: rest }] : [link]
  })
}
