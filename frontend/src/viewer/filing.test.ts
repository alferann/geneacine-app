import { expect, test } from 'vitest'
import { sayDeleted, sayTakenOff, type DocumentForm, type Filed } from './filing'

const one = (given: string, more: Partial<Filed> = {}): Filed => ({
  id: given,
  sex: 'U',
  given,
  years: '',
  own: true,
  stays: false,
  portrait: false,
  private: false,
  ...more,
})
const form = (more: Partial<DocumentForm> = {}): DocumentForm => ({
  id: 'O1',
  version: 'v',
  kind: null,
  automatic: 'photo',
  date: '',
  first_date: '',
  corrected: false,
  sent: true,
  people: [],
  places: [],
  caption: { title: '', summary: '', reading: null, page: null, own: { title: null, summary: null } },
  ...more,
})

test('every panel and every portrait is named before a photo is deleted', () => {
  expect(sayDeleted(form())).toBe('Elle n’est sur aucune fiche.')
  expect(sayDeleted(form({ people: [one('Ada', { portrait: true })] }))).toBe(
    'Elle quitte la fiche d’Ada. Le portrait d’Ada en vient\u00a0: il part aussi.',
  )
  const many = ['Ada', 'Bob', 'Cléo', 'Dan', 'Ève', 'Flo'].map((name) => one(name, { portrait: name < 'C' }))
  expect(sayDeleted(form({ people: many, places: [{ id: 'P1', label: 'Valbrume' }] }))).toBe(
    'Elle quitte les fiches d’Ada, Bob, Cléo, Dan, Ève et Flo. Le portrait d’Ada et Bob en vient\u00a0: ils partent aussi. Elle quitte aussi Valbrume.',
  )
})

test('what stays on a panel is said, and what opens the way to an AI', () => {
  expect(sayTakenOff(one('Ada', { stays: true }), form())).toMatch(/reste sur sa fiche/)
  expect(sayTakenOff(one('Ada', { portrait: true }), form())).toMatch(/quitte sa fiche.*portrait/)
  const kept = one('Ada', { private: true })
  expect(sayTakenOff(kept, form({ automatic: 'acte' }))).toMatch(/confidentielle/)
  // A photo never leaves, whoever says that it is one; nor what an event still ties to them.
  for (const kind of ['photo', 'acte'] as const) expect(sayTakenOff(kept, form({ kind }))).not.toMatch(/confidentielle/)
  expect(sayTakenOff(kept, form({ automatic: 'acte', kind: 'photo' }))).not.toMatch(/confidentielle/)
  expect(sayTakenOff({ ...kept, stays: true }, form({ automatic: 'acte' }))).not.toMatch(/confidentielle/)
})
