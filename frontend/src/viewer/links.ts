/** What /api/document/alike answers, in the words of the page. */
import { fullName, type Person } from '../ancestry'
import { eventName, type Titled } from '../person/known'

/** Why a document is offered beside another one. */
export interface Why {
  tie: 'document' | 'event' | 'family' | 'person' | 'source'
  /** Nothing proves yet that it is the same one. */
  lead: boolean
  /** The type of the event, or the title of the source. */
  what: string
  /** Of a source that has several pages. */
  register: boolean
  people: Person[]
}

export interface Alike extends Titled {
  why: Why
}

export interface Links {
  alike: Alike[]
  details: Titled[]
}

/** "Même couple : Barnabé Valombre et Apolline Aubépinel" */
export function sayWhy({ tie, lead, what, register, people }: Why): string {
  const names = new Intl.ListFormat('fr').format(people.map(fullName))
  const event = [eventName(what), names].filter(Boolean).join(', ')
  const [same, of] = {
    document: ['Même document', ''],
    event: ['Même événement', event],
    family: ['Même couple', names],
    person: [people.length > 1 ? 'Mêmes personnes' : 'Même personne', names],
    source: [register ? 'Même source, peut-être une autre page' : 'Même source', what],
  }[tie]
  return `${same}${lead ? ', simple piste' : ''}${of && ` : ${of}`}`
}
