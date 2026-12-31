import { expect, test } from 'vitest'
import type { Person } from '../ancestry'
import { branchesOf, isAbout, sayAll, sayGaps, sayState, sayTried, type Lacking } from './gaps'

const plain = (said: string) => said.replaceAll('\u00a0', ' ')
const line = (more: Partial<Lacking> = {}): Lacking => ({
  id: 'I1',
  generation: 2,
  branches: [0],
  living: false,
  gaps: {},
  counts: {},
  noted: false,
  ...more,
})

test('each kind of gap has its own words, with their gender', () => {
  const said = (...of: Parameters<typeof sayGaps>) => sayGaps(...of).map(plain).join(', ')
  expect(said({ absent: ['father'], unplaced: ['birth'] })).toBe('père inconnu, naissance sans lieu')
  expect(said({ absent: ['mother', 'birth'] })).toBe('mère inconnue, naissance inconnue')
  expect(said({ absent: ['death'] })).toBe('décès inconnu')
  expect(said({ absent: ['father', 'mother', 'birth', 'death'] })).toBe('parents inconnus, naissance et décès inconnus')
  expect(said({ undated: ['birth', 'death'], unplaced: ['death'] })).toBe('naissance sans date, décès sans date ni lieu')
  expect(said({ lead: ['father'], absent: ['mother'] })).toBe('mère inconnue, une piste à vérifier pour son père')
  expect(said({ lead: ['father', 'mother', 'birth'] })).toBe('des pistes à vérifier pour son père, sa mère et sa naissance')
  expect(said({ unproved: ['mother'] })).toBe('lien avec sa mère sans preuve')
  expect(said({ unproved: ['father', 'mother'] }, 3)).toBe('liens avec ses parents et 3 faits sans preuve')
  expect(said({}, 1)).toBe('1 fait sans preuve')
  expect(said({ odd: ['une mère d’au moins 70 ans à la naissance', 'un décès avant la naissance'] })).toBe(
    'dates à vérifier : une mère d’au moins 70 ans à la naissance et un décès avant la naissance',
  )
  expect(said({})).toBe('')
})

test('a site that did not answer is never a search without a result', () => {
  const said = (counts: Lacking['counts'], noted = true) => plain(sayTried({ counts, noted }))
  expect(said({ searched: 3, unanswered: 1 })).toBe('cherché 3 fois sans résultat, 1 site n’a pas répondu')
  expect(said({ unanswered: 2 })).toBe('2 demandes sans réponse du site')
  expect(said({ searches: 2, waiting: 1 })).toBe('2 recherches à son nom, quelque chose vous attend')
  expect(said({ waiting: 2 })).toBe('2 choses vous attendent')
})

test('nothing noted is said so, and a search that only waits for its turn is no trace', () => {
  expect(sayTried({ counts: { facts: 2 }, noted: false })).toBe('rien de noté')
  expect(plain(sayTried({ counts: { searches: 1 }, noted: false }))).toBe('rien de noté, 1 recherche prévue')
  // One of the two was removed before its turn.
  expect(plain(sayTried({ counts: { searches: 2, shelved: 1 }, noted: false }))).toBe(
    'rien de noté, 1 recherche prévue, 1 recherche mise de côté',
  )
  expect(plain(sayTried({ counts: { written: 2, searched: 1 }, noted: true }))).toBe(
    '2 recherches ont écrit dans sa fiche, cherché 1 fois sans résultat',
  )
  // The user answered: it is one.
  expect(sayTried({ counts: {}, noted: true })).toBe('une demande déjà réglée par vous')
})

test('a lead is looked for with what it is about, a weak link with the proofs', () => {
  const kinds = (more: Partial<Lacking>) => (['parents', 'ends', 'proofs'] as const).filter((kind) => isAbout(line(more), kind))
  expect(kinds({ gaps: { lead: ['father'] } })).toEqual(['parents'])
  expect(kinds({ gaps: { lead: ['death'], absent: ['mother'] } })).toEqual(['parents', 'ends'])
  expect(kinds({ gaps: { unplaced: ['birth'] } })).toEqual(['ends'])
  expect(kinds({ gaps: { odd: ['une vie d’au moins 130 ans'] } })).toEqual(['ends'])
  expect(kinds({ gaps: { unproved: ['father'] } })).toEqual(['proofs'])
  expect(kinds({ counts: { facts: 1 } })).toEqual(['proofs'])
  expect(kinds({ counts: { searched: 1 } })).toEqual([])
})

test('a branch has the name of its grandparent, known or not', () => {
  const link = (person: number) => ({ person, proof: 'prouve' as const })
  const person = (id: string, sex: Person['sex'], more: Partial<Person> = {}): Person => ({ id, sex, years: '', ...more })
  const people = [
    person('I0', 'F', { father: link(1), mother: link(2) }),
    person('I1', 'M', { mother: link(3) }),
    person('I2', 'F'),
    person('I3', 'F'),
  ]
  const lines = [
    line({ id: 'I0', generation: 1, branches: [], gaps: { absent: ['birth'] } }),
    line({ id: 'I1', gaps: { absent: ['father'] } }),
    line({ id: 'I2', branches: [2], gaps: { absent: ['father', 'mother'] }, counts: { facts: 1 } }),
    line({ id: 'I3', branches: [1, 2], gaps: { unproved: ['mother'] } }),
  ]
  const found = branchesOf(lines, people, people[0])
  expect(found.map(({ at, person, kin, lines }) => [at, person?.id, kin, lines.map((one) => one.id)])).toEqual([
    [0, undefined, 'grand-père paternel', ['I1']],
    [1, 'I3', 'grand-mère paternelle', ['I3']],
    [2, undefined, 'grand-père maternel', ['I2', 'I3']],
  ])
  expect(found[2].figures).toEqual({ parents: 1, ends: 0, proofs: 2 })
})

test('how many ancestors lack something, theirs or yours', () => {
  const said = (...of: Parameters<typeof sayAll>) => plain(sayAll(...of)).replaceAll('\u202f', ' ')
  expect(said(240, 7256, null)).toBe('Il manque quelque chose à 240 de vos 7 256 ancêtres connus.')
  expect(said(2, 2, null)).toBe('Il manque quelque chose à vos 2 ancêtres connus.')
  expect(said(1, 1, null)).toBe('Il manque quelque chose à votre seul ancêtre connu.')
  expect(said(0, 3, null)).toBe('Rien ne manque à vos 3 ancêtres connus.')
  expect(said(1, 3, 'd’Anne')).toBe('Il manque quelque chose à 1 des 3 ancêtres connus d’Anne.')
  expect(said(3, 3, 'de Paul')).toBe('Il manque quelque chose aux 3 ancêtres connus de Paul.')
  expect(said(1, 1, 'de Paul')).toBe('Il manque quelque chose au seul ancêtre connu de Paul.')
  expect(said(0, 0, 'de Paul')).toBe('Aucun ancêtre n’est encore connu.')
})

test('a search says where it is, and when it ended', () => {
  const search = { id: 1, at: '', question: '', started: 1, report: '', ended: '2025-03-01T12:00:00Z' }
  expect(sayState({ ...search, state: 'finie' })).toBe('finie le 1er mars 2025')
  expect(sayState({ ...search, state: 'attend', ended: null })).toBe('attend votre réponse')
})
