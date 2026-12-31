/** What /api/gaps answers, and how to say it to the user. */
import { kinship, type Person, type Proof, type Role } from '../ancestry'
import { count, dayOf, type Task } from '../news/words'
import type { Line } from './words'

type End = 'birth' | 'death'

/** What is missing about somebody, by kind. */
export interface Gaps {
  /** Nothing in the tree. */
  absent?: (Role | End)[]
  /** Nothing in the tree, but there is a lead. */
  lead?: (Role | End)[]
  undated?: End[]
  unplaced?: End[]
  unproved?: Role[]
  /** The dates that cannot be, in words: one of them is a mistake. */
  odd?: string[]
}

/** Without the zeros. */
interface Counts {
  /** The events that no record proves. */
  facts?: number
  /** The requests that found nothing, then those that the site did not answer. */
  searched?: number
  unanswered?: number
  waiting?: number
  searches?: number
  /** How many wrote in their record, about them or not, cancelled since or not. */
  written?: number
  /** Of the searches, those set aside before they began. */
  shelved?: number
}

interface Tried {
  counts: Counts
  /** False when nothing says that anybody looked: it is not that nobody did. */
  noted: boolean
}

/** Somebody who lacks something. The ancestry has their name. */
export interface Lacking extends Tried {
  id: string
  /** 1 for the one at the centre, who is in no branch. */
  generation: number
  /** The grandparents that they come through, 0 to 3 as in the fan. */
  branches: number[]
  living: boolean
  gaps: Gaps
}

/** The last ones of each kind: the counts are of all. */
export interface Traces extends Tried {
  tries: { at: string; place: string; sought: string; answered: number }[]
  waiting: { id: number; at: string; kind: Task['kind']; why: Task['why']; said: string; address: string }[]
  searches: { id: number; at: string; question: string; state: Line['state']; started: number; report: string; ended: string | null }[]
}

export interface AllGaps {
  ancestors: number
  /** The closest first. */
  people: Lacking[]
  /** What does not say whom it is about. */
  nobody: Traces
}

export interface PersonGaps extends Traces {
  id: string
  living: boolean
  gaps: Gaps
  facts: { id: string; type: string; proof: Proof; date: string; place: string }[]
}

export type Kind = 'parents' | 'ends' | 'proofs'
export const KINDS: Record<Kind, string> = { parents: 'Parents', ends: 'Dates et lieux', proofs: 'Preuves' }

const ROLES: Role[] = ['father', 'mother']
const ENDS: End[] = ['birth', 'death']
const THEIRS = { father: 'son père', mother: 'sa mère', birth: 'sa naissance', death: 'son décès' }

const together = (some: string[]) => [some.slice(0, -1).join(', '), ...some.slice(-1)].filter(Boolean).join(' et ')

/** "père inconnu", "naissance sans lieu", "lien avec sa mère et 2 faits sans preuve". */
export function sayGaps({ absent = [], lead = [], undated = [], unplaced = [], unproved = [], odd = [] }: Gaps, facts = 0): string[] {
  const unknown = (keys: (Role | End)[], both: string, first: string, second: string) => {
    const [one, other] = keys.map((key) => absent.includes(key))
    return one && other ? both : one ? first : other && second
  }
  const without = (end: End, name: string) => {
    const no = [undated.includes(end) && 'date', unplaced.includes(end) && 'lieu'].filter(Boolean)
    return no.length > 0 && `${name} sans ${no.join(' ni ')}`
  }
  const weak = [
    unproved.length > 1 ? 'liens avec ses parents' : unproved.length && `lien avec ${THEIRS[unproved[0]]}`,
    facts && count(facts, 'fait', 'faits'),
  ].filter(Boolean)
  return [
    unknown(ROLES, 'parents inconnus', 'père inconnu', 'mère inconnue'),
    unknown(ENDS, 'naissance et décès inconnus', 'naissance inconnue', 'décès inconnu'),
    without('birth', 'naissance'),
    without('death', 'décès'),
    lead.length > 0 && `${lead.length > 1 ? 'des pistes' : 'une piste'} à vérifier pour ${together(lead.map((key) => THEIRS[key]))}`,
    weak.length > 0 && `${weak.join(' et ')} sans preuve`,
    odd.length > 0 && `dates à vérifier\u00a0: ${together(odd)}`,
  ].filter((said) => typeof said === 'string')
}

/** "cherché 3 fois sans résultat, 1 site n’a pas répondu". */
export function sayTried({ counts, noted }: Tried): string {
  const { searched = 0, unanswered = 0, waiting = 0, searches = 0, shelved = 0, written = 0 } = counts
  const planned = searches - shelved
  const said = [
    !noted && 'rien de noté',
    written && sayWritten(written),
    searched && `cherché ${searched}\u00a0fois sans résultat`,
    // Several may be the same site, asked for something else.
    unanswered && (unanswered > 1 ? `${unanswered}\u00a0demandes sans réponse du site` : '1\u00a0site n’a pas répondu'),
    noted && searches && `${count(searches, 'recherche', 'recherches')} à son nom`,
    !noted && planned && count(planned, 'recherche prévue', 'recherches prévues'),
    !noted && shelved && count(shelved, 'recherche mise de côté', 'recherches mises de côté'),
    waiting && (waiting > 1 ? `${waiting}\u00a0choses vous attendent` : 'quelque chose vous attend'),
  ].filter(Boolean)
  return said.join(', ') || SETTLED
}

export const sayWritten = (written: number) => `${count(written, 'recherche a', 'recherches ont')} écrit dans sa fiche`

/** All that is left is something that the user answered. */
export const SETTLED = 'une demande déjà réglée par vous'

export function isAbout({ gaps, counts }: Lacking, kind: Kind): boolean {
  if (kind === 'proofs') return !!gaps.unproved?.length || !!counts.facts
  const unknown: string[] = [...(gaps.absent ?? []), ...(gaps.lead ?? [])]
  if (kind === 'parents') return ROLES.some((role) => unknown.includes(role))
  return ENDS.some((end) => unknown.includes(end)) || !!gaps.undated?.length || !!gaps.unplaced?.length || !!gaps.odd?.length
}

export interface Branch {
  /** 0 to 3, as in the fan. */
  at: number
  /** The grandparent. Null when nobody knows them. */
  person: Person | null
  /** "grand-mère paternelle", of the one at the centre. */
  kin: string
  lines: Lacking[]
  /** How many ancestors lack something of each kind. */
  figures: Record<Kind, number>
}

/** The branches where something is missing. An ancestor may be in several. */
export function branchesOf(lines: Lacking[], people: Person[], centre: Person): Branch[] {
  return ROLES.flatMap((role, first) =>
    ROLES.map((side, second) => {
      const parent = centre[role] && people[centre[role].person]
      const person = (parent?.[side] && people[parent[side].person]) ?? null
      const at = 2 * first + second
      const those = lines.filter((one) => one.branches.includes(at))
      const number = (kind: Kind) => those.filter((one) => isAbout(one, kind)).length
      return {
        at,
        person,
        kin: kinship(person?.sex ?? (side === 'father' ? 'M' : 'F'), 3, role),
        lines: those,
        figures: { parents: number('parents'), ends: number('ends'), proofs: number('proofs') },
      }
    }),
  ).filter((one) => one.lines.length)
}

/** How many of the ancestors lack something. `whose` is null for those of the user. */
export function sayAll(lacking: number, ancestors: number, whose: string | null): string {
  if (!ancestors) return 'Aucun ancêtre n’est encore connu.'
  const many = ancestors > 1
  const known = `${many ? count(ancestors, '', 'ancêtres connus') : 'seul ancêtre connu'}${whose === null ? '' : ` ${whose}`}`
  const start = lacking ? 'Il manque quelque chose à' : 'Rien ne manque à'
  if (lacking && lacking < ancestors) return `${start} ${lacking.toLocaleString('fr-FR')} ${whose === null ? 'de vos' : 'des'} ${known}.`
  if (whose === null) return `${start} ${many ? 'vos' : 'votre'} ${known}.`
  return `${start.slice(0, -1)}${many ? 'aux' : 'au'} ${known}.`
}

/** Where one of the searches is: "finie le 12 mars". */
export function sayState({ state, ended }: Traces['searches'][number]): string {
  const when = ended ? ` le ${dayOf(ended)}` : ''
  return {
    a_faire: 'dans la liste',
    en_cours: 'en cours',
    a_relire: 'en cours de relecture',
    attend: 'attend votre réponse',
    finie: `finie${when}`,
    de_cote: `mise de côté${when}`,
  }[state]
}
