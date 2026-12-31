import { expect, test } from 'vitest'
import type { Person } from '../ancestry'
import { alsoOf, changesOf, dayOf, detailOf, figures, proofBefore, returnOf, sinceWhen, stopOf, taskName, titleOf, type Line } from './words'

const person = (given: string, sex: Person['sex'] = 'M'): Person => ({ id: given, sex, given, surname: 'Tisserel', years: '' })
const line = (more: Partial<Line>): Line => ({
  id: 'a1',
  kind: 'fact',
  what: 'event',
  state: 'new',
  person: person('Anselme'),
  others: [],
  at: '',
  proof: 'prouve',
  cancelled: null,
  document: null,
  source: '',
  ...more,
})

test('the figures say what matters, and the small things only when they are alone', () => {
  const said = (counts: Parameters<typeof figures>[0]) => figures(counts).replaceAll('\u00a0', ' ')
  expect(said({ ancestor: 3, record: 5, correction: 1, searched: 4, fact: 2 })).toBe(
    '3 ancêtres, 5 actes, 1 correction, 4 recherches sans résultat',
  )
  expect(said({ fact: 1, unanswered: 2 })).toBe('1 fait, 2 sites qui n’ont pas répondu')
  expect(said({})).toBe('')
})

test('a day is said as in a letter', () => {
  const now = new Date(2027, 2, 20, 9)
  expect(dayOf('2027-03-12T10:00:00Z', now)).toBe('12 mars')
  expect(dayOf('2026-12-01T10:00:00Z', now)).toBe('1er décembre 2026')
  expect(sinceWhen('2027-03-12T10:00:00Z', now)).toBe('Depuis le 12 mars')
  expect(sinceWhen(new Date(2027, 2, 20, 8, 5).toISOString(), now)).toBe('Depuis aujourd’hui, 8 h 05')
})

test('each find says whom it is about and what they are', () => {
  const tie = (as: 'father' | 'child' | 'partner', ...people: Person[]) => ({ as, people })
  const one = line({ what: 'person', tie: tie('father', person('Oscar')) })
  expect([titleOf(one), detailOf(one)]).toEqual(['Anselme Tisserel', 'père d’Oscar Tisserel'])
  const child = line({ what: 'person', person: person('Zélie', 'F'), tie: tie('child', person('Paul'), person('Jeanne', 'F')) })
  expect(detailOf(child)).toBe('fille de Paul Tisserel et Jeanne Tisserel')
  expect(detailOf(line({ type: 'Birth', date: '3 mai 1853', place: 'Valbrume, France' }))).toBe('Naissance · 3 mai 1853 · Valbrume')
  expect(detailOf(line({ type: 'Birth', state: 'removed' }))).toBe('Naissance : retiré')
  expect(titleOf(line({ what: 'media', label: 'Carte postale' }))).toBe('Carte postale')
  expect(titleOf(line({ what: 'place', person: null, label: 'Valbrume' }))).toBe('Valbrume')
})

test('whose place somebody took is said', () => {
  const one = line({ what: 'person', kind: 'correction', tie: { as: 'father', people: [person('Paul')] }, replaces: [person('Oscar')] })
  expect(detailOf(one)).toBe('père de Paul Tisserel · à la place d’Oscar Tisserel')
  const birth = line({ type: 'Birth', date: '1812', replaces: [person('Oscar')] })
  expect(detailOf(birth)).toBe('Naissance · 1812 · à la place d’Oscar Tisserel')
})

test('a correction says before and after, the proof apart', () => {
  const one = line({
    changes: [
      { what: 'date', before: '', after: '3 mai 1853' },
      { what: 'type', before: 'Baptism', after: 'Birth' },
      { what: 'proof', before: 'sans_source', after: 'prouve' },
    ],
  })
  expect(changesOf(one)).toEqual([
    { name: 'date', before: 'rien', after: '3 mai 1853' },
    { name: 'nature', before: 'Baptême', after: 'Naissance' },
  ])
  expect(proofBefore(one)).toBe('sans source')
  expect(proofBefore(line({}))).toBe('')
})

test('what the user did to a document is said, and why a photo cannot come back', () => {
  const said = (state: Line['state'], ...others: Person[]) =>
    detailOf(line({ what: 'media', kind: 'correction', state, label: 'Photo', others }))
  expect(said('removed')).toBe('photo supprimée')
  expect(said('changed')).toBe('document corrigé')
  expect(detailOf(line({ what: 'media', state: 'cited', label: 'À la broche', portrait: true }))).toBe('portrait d’Anselme Tisserel')
  expect(said('unlinked')).toBe('retiré de la fiche d’Anselme Tisserel')
  expect(stopOf({ why: 'over', at: null, by: '', type: '', person: null })).toMatch(/quitté la corbeille après 30 jours/)
})

test('who was taken off is named', () => {
  const gone = [line({}).person!]
  const said = (more: Partial<Line>) => detailOf(line({ kind: 'correction', person: null, ...more }))
  expect(said({ what: 'event', state: 'unlinked', type: 'Marriage', date: '1920', gone })).toBe('Mariage · 1920 : Anselme Tisserel n’y est plus')
  expect(said({ what: 'child', state: 'changed', tie: { as: 'child', people: [] }, gone })).toBe('lien avec Anselme Tisserel retiré')
  expect(said({ what: 'child', state: 'removed', tie: { as: 'child', people: gone } })).toBe('lien avec Anselme Tisserel retiré')
})

test('the usual name is corrected, it is not another name', () => {
  const change = { what: 'call', before: '', after: 'Nabé' }
  const one = line({ what: 'name', state: 'changed', label: 'Barnabé Valombre', changes: [change] })
  expect(detailOf(one)).toBe('nom corrigé')
  expect(changesOf(one)).toEqual([{ name: 'prénom usuel', before: 'rien', after: 'Nabé' }])
  expect(detailOf({ ...one, state: 'new' })).toBe('autre nom : Barnabé Valombre')
})

test('who is kept confidential, and who is not any more', () => {
  const said = (before: string, after: string) =>
    changesOf(line({ what: 'person', state: 'changed', changes: [{ what: 'private', before, after }] }))
  expect(said('', 'yes')).toEqual([{ name: 'confidentielle', before: 'non', after: 'oui' }])
  expect(said('yes', '')).toEqual([{ name: 'confidentielle', before: 'oui', after: 'non' }])
})

test('a place that gets its coordinates is on the map', () => {
  const spot = { what: 'coordinates', before: '', after: '46.02, 2.05 (endroit approximatif)' }
  const one = line({ what: 'place', state: 'changed', person: null, label: 'Valbrume', changes: [spot] })
  expect(detailOf(one)).toBe('lieu placé sur la carte')
  expect(changesOf(one)).toEqual([{ name: 'coordonnées', before: 'rien', after: spot.after }])
})

test('what goes too, and what stops it, are said without a technical word', () => {
  expect(alsoOf({ what: 'portrait', yours: true, person: person('Anselme') })).toBe('le portrait d’Anselme Tisserel, choisi par vous')
  const stop = { why: 'changed' as const, at: '2020-03-12T10:00:00Z', by: 'you', type: 'Birth', person: person('Paul') }
  expect(stopOf(stop)).toBe('Naissance, Paul Tisserel : changé le 12 mars 2020 par vous.')
  expect(stopOf({ ...stop, why: 'missing' })).toContain('Rétablissez-le d’abord')
  expect(stopOf({ ...stop, why: 'together' })).toContain('toute la recherche')
  expect(alsoOf({ what: 'record', yours: false, person: person('Paul'), label: 'Mariages, vue 3' })).toBe(
    'l’acte « Mariages, vue 3 », pour Paul Tisserel',
  )
  expect(alsoOf({ what: 'child', yours: false, changed: true, person: person('Paul') })).toBe(
    'le lien de Paul Tisserel avec ses parents : ce qu’une autre recherche y a changé depuis',
  )
  expect(alsoOf({ what: 'name', yours: false, person: person('Anselme') })).toBe('un autre nom d’Anselme Tisserel')
})

test('what a site did not give is said as it is, never as nothing found', () => {
  expect(taskName({ kind: 'acte', why: '' })).toBe('Acte à télécharger')
  expect(taskName({ kind: 'acte', why: 'refus' })).toBe('Ce site refuse les robots : page à ouvrir vous-même')
  expect(taskName({ kind: 'acte', why: 'morceaux' })).toBe('Registre consultable, image entière indisponible')
})

test('who takes back a place is said with whom', () => {
  const back = { what: 'father' as const, person: person('Paul'), people: [person('Jeanne', 'F')] }
  expect(returnOf(back)).toBe('Paul Tisserel, père de Jeanne Tisserel')
  expect(returnOf({ ...back, what: 'child' })).toBe('Paul Tisserel, fils de Jeanne Tisserel')
  expect(returnOf({ what: 'event', person: back.person, type: 'Birth', date: '1812' })).toBe('Paul Tisserel, Naissance · 1812')
})
