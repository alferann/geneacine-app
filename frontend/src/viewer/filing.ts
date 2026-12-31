/** What /api/edit/document answers, and how to say what a correction of a document does. */
import { of, type Person } from '../ancestry'
import { names } from '../editing/forms'
import type { Kind, PlaceName } from '../gallery/library'
import type { Caption } from './reading'

export interface Filed extends Omit<Person, 'portrait'> {
  /** Attached to them, and not only to what they lived. */
  own: boolean
  /** Taken off them, it is still on their panel, by what they lived. */
  stays: boolean
  /** Their portrait is a part of it. */
  portrait: boolean
  /** Confidential. */
  private: boolean
}

export interface DocumentForm {
  id: string
  version: string
  /** What the user said that it is, null when they did not. */
  kind: Kind | null
  /** What it is by its title and its links. */
  automatic: Kind
  /** Its own, not that of its source nor of its event. */
  date: string
  /** The one before the user corrected it. */
  first_date: string
  corrected: boolean
  /** It was sent from the application: it can be deleted. */
  sent: boolean
  people: Filed[]
  places: PlaceName[]
  /** Its title and its summary, that are not in the tree. */
  caption: Caption
}

/** Before it is taken off somebody. */
export function sayTakenOff(one: Filed, { kind, automatic }: DocumentForm): string {
  const isPhoto = [kind, automatic].includes('photo')
  return [
    one.stays ? 'Il reste sur sa fiche par un événement où il est attaché.' : 'Il quitte sa fiche, et reste dans vos documents.',
    one.portrait && 'Le portrait de cette personne en vient\u00a0: il part aussi.',
    // What keeps a record of somebody confidential from leaving is this very link.
    one.private &&
      !one.stays &&
      !isPhoto &&
      'Cette personne est confidentielle\u00a0: sans ce lien, une IA pourra lire ce document. S’il la nomme, laissez-le.',
  ]
    .filter(Boolean)
    .join(' ')
}

/** Before a photo is deleted: every panel and every portrait. */
export function sayDeleted({ people, places }: DocumentForm): string {
  const faces = people.filter((one) => one.portrait)
  const all = (some: Filed[]) => of(names(some, Infinity))
  return [
    people.length
      ? `Elle quitte ${people.length > 1 ? 'les fiches' : 'la fiche'} ${all(people)}.`
      : 'Elle n’est sur aucune fiche.',
    faces.length && `Le portrait ${all(faces)} en vient\u00a0: ${faces.length > 1 ? 'ils partent' : 'il part'} aussi.`,
    places.length && `Elle quitte aussi ${places.map((one) => one.label).join(' ; ')}.`,
  ]
    .filter(Boolean)
    .join(' ')
}
