import { expect, test } from 'vitest'
import { hasParent, linkNow, nameOf, names, rebase, splitName, typeChoices, type EventValues, type Links, type Tie } from './forms'

const person = (given: string) => ({ id: given, sex: 'U' as const, given, years: '' })
const tie = (link: number, given: string, more: Partial<Tie> = {}): Tie => ({
  link,
  role: 'father',
  person: person(given),
  proof: 'sans_source',
  relation: 'Birth',
  cited: false,
  ...more,
})
const links = (...parents: Tie[]): Links => ({ links: 'v', parents, couples: [] })

test('what the user did not touch is not put back over what changed meanwhile', () => {
  const base: EventValues = { type: 'Birth', date: '1850', place: 'Valbrume', place_id: 'P1', description: '' }
  const typed = { ...base, date: 'vers 1850' }
  const now = { ...base, date: '1851', place: 'Pontvermeil', place_id: 'P2' }
  expect(rebase(base, typed, now)).toEqual({ ...now, date: 'vers 1850' })
  // A place never keeps the number of another one.
  const elsewhere = { ...base, place: 'Ailleurs', place_id: null }
  expect(rebase(base, elsewhere, now)).toEqual({ ...now, place: 'Ailleurs', place_id: null })
  // Another place of the same name.
  expect(rebase(base, { ...base, place_id: 'P3' }, now)).toEqual({ ...now, place: 'Valbrume', place_id: 'P3' })
})

test('after a conflict, only the parent of this very place is replaced', () => {
  const adopted = tie(1, 'Hugo', { relation: 'Adopted' })
  expect(linkNow(links(tie(2, 'Paul')), links(tie(2, 'Jean')), 'father', 2)).toBe(2)
  expect(linkNow(links(tie(2, 'Paul')), links(), 'father', 2)).toBeNull()
  expect(linkNow(links(adopted), links(adopted, tie(3, 'Jean')), 'father', null)).toBe(3)
  expect(linkNow(links(adopted), links(adopted), 'father', null)).toBeNull()
  expect(linkNow(links(), links(adopted), 'father', null)).toBeNull()
  expect(linkNow(links(), links(adopted, tie(3, 'Jean')), 'father', null)).toBe(3)
  expect(linkNow(links(), links(tie(4, 'Jean', { proof: 'candidat' })), 'father', null)).toBeNull()
  expect(linkNow(links(), links(tie(5, 'Anne', { role: 'mother' })), 'father', null)).toBeNull()
})

test('a father by birth is replaced, one by adoption or a lead leaves the place', () => {
  expect(hasParent(links(tie(1, 'Paul')), 'father')).toBe(true)
  expect(hasParent(links(tie(1, 'Paul')), 'mother')).toBe(false)
  expect(hasParent(links(tie(1, 'Paul', { relation: 'Adopted' })), 'father')).toBe(false)
  expect(hasParent(links(tie(1, 'Paul', { proof: 'candidat' })), 'father')).toBe(false)
})

test('each type is said once, and the one of the event stays the same', () => {
  const types = ['Baptism', 'Birth', 'Christening', 'Education', 'Will']
  const { common, others } = typeChoices(types, 'Christening')
  expect(common).toEqual([
    { type: 'Birth', name: 'Naissance' },
    { type: 'Christening', name: 'Baptême' },
  ])
  expect(others.map((one) => one.name)).toEqual(['Études', 'Testament'])
  expect(typeChoices(types, 'Veillée').others).toContainEqual({ type: 'Veillée', name: 'Veillée' })
  expect(typeChoices(types, '').common[1].type).toBe('Baptism')
})

test('a name typed in the search fills the form', () => {
  expect(splitName(' marie zoé  aubin ')).toEqual({ given: 'Marie Zoé', surname: 'Aubin' })
  expect(splitName('paul')).toEqual({ given: 'Paul', surname: '' })
})

test('the particle is in the name', () => {
  const name = { given: 'Léonard', call: '', prefix: 'de', surname: 'Valombre', sex: 'M' as const }
  expect(nameOf(name)).toBe('Léonard de Valombre')
  expect(nameOf({ ...name, given: '', prefix: '', surname: '' })).toBe('Nom inconnu')
})

test('a few names, then how many more', () => {
  const some = (...all: string[]) => names(all.map(person))
  expect(some()).toBe('')
  expect(some('Paul', 'Anne')).toBe('Paul et Anne')
  expect(some('Paul', 'Anne', 'Luc', 'Zoé')).toBe('Paul, Anne, Luc et Zoé')
  expect(some('Paul', 'Anne', 'Luc', 'Zoé', 'Jean')).toBe('Paul, Anne, Luc et 2 autres')
})
