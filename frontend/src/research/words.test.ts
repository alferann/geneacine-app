import { expect, test } from 'vitest'
import type { Person } from '../ancestry'
import { detailOf, findLine, isTime, paceOf, peersOf, restOf, stepOf, titleOf, whyIdle, type Line, type Research } from './words'

const plain = (said: string) => said.replaceAll('\u00a0', ' ')
const MELANIE: Person = { id: 'I1', sex: 'F', given: 'Mélanie', surname: 'Quatrevignes', years: '' }
const line = (more: Partial<Line> = {}): Line => ({
  id: 1,
  at: '',
  question: 'Où est-elle née ?',
  person: null,
  proposed: 0,
  of_climb: 0,
  state: 'a_faire',
  started: null,
  reading: null,
  writing: 0,
  failures: 0,
  report: '',
  ended: null,
  later: null,
  ...more,
})
const PACE = { running: true, start: 1, end: 6, most: 2 }
const research = (more: Partial<Research> = {}): Research => ({ pace: PACE, instructions: { said: '', told: true }, resting: [], asked: null, climb: null, queue: [line()], ended: [], written: 0, ...more })
/** In winter, Paris is one hour ahead. */
const at = (hour: number, minute = 0) => new Date(Date.UTC(2027, 0, 12, hour - 1, minute))

test('the pace is said, and first of all when nothing runs', () => {
  expect(plain(paceOf(PACE))).toBe('En marche · de 1 h à 6 h · 2 questions par nuit au plus')
  expect(plain(paceOf({ ...PACE, start: 22, end: 0, most: 1 }))).toBe('En marche · de 22 h à minuit · 1 question par nuit au plus')
  expect(paceOf({ ...PACE, running: false })).toBe('À l’arrêt')
})

test('the hours are those of Paris, and can go over midnight', () => {
  const during = (start: number, end: number) => [0, 1, 5, 6, 22, 23].filter((hour) => isTime({ ...PACE, start, end }, at(hour)))
  expect(during(1, 6)).toEqual([1, 5])
  expect(during(22, 6)).toEqual([0, 1, 5, 22, 23])
  expect(during(22, 0)).toEqual([22, 23])
  // In summer, two hours.
  expect(isTime(PACE, new Date('2027-07-12T23:30:00Z'))).toBe(true)
  expect(isTime(PACE, new Date('2027-07-12T04:30:00Z'))).toBe(false)
})

test('why nothing is looked for', () => {
  const why = (more: Partial<Research>, hour = 12) => plain(whyIdle(research(more), at(hour)))
  expect(why({ pace: { ...PACE, running: false }, queue: [] })).toContain('à l’arrêt')
  expect(why({ queue: [] })).toContain('la liste est vide')
  expect(why({ queue: [line({ state: 'attend' })] })).toBe('Ce qui reste attend votre réponse.')
  expect(why({})).toBe('La prochaine recherche partira après 1 h, heure de Paris.')
  expect(why({}, 2)).toContain('part bientôt')
})

test('the climb brings somebody by itself, unless it is stopped', () => {
  const its = [line({ of_climb: 1 })]
  expect(plain(whyIdle(research({ queue: [] }), at(12), true))).toBe('La prochaine recherche partira après 1 h, heure de Paris.')
  expect(whyIdle(research({ queue: its, climb: { id: 'I1', running: true } }), at(2))).toContain('part bientôt')
  expect(whyIdle(research({ queue: its, climb: { id: 'I1', running: false } }), at(2))).toBe('Ce qui reste est à la remontée, qui est arrêtée.')
})

test('a line only moves among those of the same rank', () => {
  const queue = [line({ id: 1 }), line({ id: 2, of_climb: 1 }), line({ id: 3, proposed: 1 }), line({ id: 4, state: 'attend' })]
  const peers = (running: boolean) => queue.map((one) => peersOf(one, research({ queue, climb: { id: 'I1', running } })).map(({ id }) => id))
  expect(peers(true).slice(0, 3)).toEqual([[1], [2], [3]])
  expect(peers(false).slice(0, 3)).toEqual([[1, 3], [2], [1, 3]])
})

test('nothing is said to start soon while Claude rests', () => {
  const until = at(5).toISOString()
  const idle = whyIdle(research({ resting: [{ model: 'claude', until, why: 'quota' }] }), at(2))
  expect(idle).not.toContain('bientôt')
})

test('a model at rest says until when, and what it stops', () => {
  const until = at(15, 40).toISOString()
  expect(plain(restOf({ model: 'claude', until, why: 'quota' }, at(12)))).toBe(
    'Claude est au repos jusqu’à 15 h 40 (quota épuisé) : aucune recherche n’avance d’ici là.',
  )
  expect(plain(restOf({ model: 'codex', until, why: 'absent' }, at(-20)))).toBe(
    'Codex est au repos jusqu’au 12 janvier, 15 h 40 (il ne répond pas) : ce que Claude trouve attend sa relecture.',
  )
})

test('where a search is', () => {
  const said = (minutes: number) => {
    const started = new Date(at(12).getTime() - minutes * 60_000).toISOString()
    return plain(stepOf(line({ state: 'en_cours', started }), at(12)).said)
  }
  expect([0, 12, 125].map(said)).toEqual([
    'Claude cherche · depuis un instant',
    'Claude cherche · depuis 12 min',
    'Claude cherche · depuis 2 h',
  ])
  expect(stepOf(line({ state: 'a_relire' }))).toMatchObject({ at: 2, said: expect.stringContaining('Codex doit relire') })
  const reading = new Date(at(12).getTime() - 3 * 60_000).toISOString()
  expect(plain(stepOf(line({ state: 'a_relire', reading }), at(12)).said)).toBe(
    'Codex relit les mêmes pièces sans voir la réponse · depuis 3 min',
  )
  expect(stepOf(line({ state: 'a_relire', writing: 1 }))).toMatchObject({ at: 3, said: expect.stringContaining('Écriture') })
})

test('a line says what it is about, even about somebody who left', () => {
  expect(titleOf(line({ person: MELANIE }))).toBe('Où est-elle née ?')
  expect(titleOf(line({ question: '', person: MELANIE }))).toBe('Tout ce qui manque sur Mélanie Quatrevignes')
  expect(titleOf(line({ question: '' }))).toBe('Une personne qui n’est plus dans l’arbre')
  expect(plain(detailOf(line({ state: 'attend', proposed: 1, failures: 2 })))).toBe(
    'attend votre réponse · proposée par une recherche · 2 échecs de suite, mise de côté au troisième',
  )
  expect(detailOf(line())).toBe('')
})

test('a question that was put off says when it comes back', () => {
  const later = line({ state: 'attend', later: at(36).toISOString() })
  expect(detailOf(later, at(12))).toBe('question remise à plus tard, reposée le 13 janvier')
  expect(whyIdle(research({ queue: [later] }), at(12))).toContain('remise à plus tard')
  expect(detailOf(later, at(37))).toBe('attend votre réponse')
})

test('a question is found again only for the same person, wherever its line is', () => {
  const waits = line({ person: MELANIE })
  const over = line({ id: 2, question: 'Où est-elle morte ?', person: MELANIE, state: 'de_cote' })
  const found = research({ queue: [line({ id: 3 }), waits], ended: [over] })
  expect(findLine(found, waits.question, 'I1')).toBe(waits)
  expect(findLine(found, over.question, 'I1')).toBe(over)
  expect(findLine(found, over.question, 'I2')).toBeNull()
  expect(findLine(found, '', 'I1')).toBeNull()
})
