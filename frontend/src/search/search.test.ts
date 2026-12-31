import { expect, test } from 'vitest'
import { foundAs, readIndex, search, wordsOf, type Index } from './search'
import { spent } from '../spent'

const person = (id: string, given: string, surname: string, years = '', ...others: string[]) => ({
  id,
  sex: 'U' as const,
  given,
  surname,
  years,
  others: [`${given} ${surname}`, ...others],
})
const index: Index = {
  people: [
    person('1', 'Élodie-Anne', 'Aubépinel', '1801 – 1870'),
    person('2', 'Øystein', 'Kvitnesdal'),
    person('3', 'Duarte', 'Pedralmar (ou Pedralmare, Pedra-Mar, Gilsharrow)', '1760'),
    person('4', '?', '?'),
    person('5', 'Clémence', 'Vaudoré', 'née en 1964', 'Clémence Valombre'),
    person('6', 'Anne', 'Aubin', '1760'),
    person('7', 'Aubin', "O'Farrowen"),
    person('8', '', ''),
  ],
  places: [{ id: 'P1', label: 'Valbrume, Haute-Vienne', others: ['Vallis Bruma'], people: ['1', '2'] }],
  documents: [{ id: 'O1', label: 'Acte de Valbrume', others: [], people: [] }],
}
const entries = readIndex(index)
const found = (query: string) => search(entries, query).map((one) => one.id)

test('accents, capitals and the order of the words do not count', () => {
  expect(wordsOf('Élodie-Anne ŒUVRÉ (ou Łucja)')).toEqual(['elodie', 'anne', 'oeuvre', 'ou', 'lucja'])
  expect(found('aubepinel elodie')).toEqual(['1'])
  expect(found('OYSTEIN')).toEqual(['2'])
})

test('it answers from the first letter', () => {
  expect(found('kv')).toEqual(['2'])
  // "Valombre" is one letter away, but these two begin as it was typed.
  expect(found('valb')).toEqual(['O1', 'P1'])
  expect(found('valbo')).toContain('5')
})

test('one fault of each kind, but not two', () => {
  for (const typed of ['aubepinel', 'aubapinel', 'aubpinel', 'aubeppinel', 'auebpinel', 'aubap', 'ubepinel']) {
    expect(found(typed), typed).toContain('1')
  }
  expect(found('abpinal')).toEqual([])
  // Neither in a short word nor in a year.
  expect(found('kvi')).toEqual(['2'])
  expect(found('kva')).toEqual([])
  expect(found('1761')).toEqual([])
})

test('each spelling of a name finds the person', () => {
  for (const typed of ['pedralmar', 'pedralmare', 'pedra-mar', 'gilsharrow', 'gilsharow', 'duarte pedra']) {
    expect(found(typed), typed).toEqual(['3'])
  }
  expect(found('o’farrowen')).toEqual(['7'])
  expect(found('ofarrowen')).toEqual(['7'])
})

test('the exact word comes first, and a year tells two people apart', () => {
  expect(found('aubin')).toEqual(['6', '7'])
  expect(found('aubi')[0]).toBe('6')
  expect(found('1760')).toEqual(['6', '3'])
  expect(found('anne 1801')).toEqual(['1'])
})

test('somebody found by another name says which', () => {
  const [clemence] = search(entries, 'valombre')
  expect(clemence.id).toBe('5')
  expect(foundAs(clemence, 'valombre')).toBe('Clémence Valombre')
  expect(foundAs(clemence, 'vaudore')).toBeNull()
  expect(foundAs(search(entries, 'pedra-mar')[0], 'pedra-mar')).toBeNull()
})

test('a place says how many people it has', () => {
  const [place] = search(entries, 'vallis bruma')
  expect([place.kind, place.detail, place.people]).toEqual(['place', '2 personnes', ['1', '2']])
})

test('a large tree answers while typing', () => {
  const many = readIndex({
    ...index,
    people: Array.from({ length: 3000 }, (_, i) => person(`${i}`, 'Marie Apolline Zoé', `Aubépinel ${i}`)),
  })
  // The best of a few.
  const times = Array.from({ length: 4 }, () => {
    const began = spent()
    expect(search(many, 'apoline aubepinnel 29').length).toBeGreaterThan(100)
    return spent(began)
  })
  expect(Math.min(...times)).toBeLessThan(300)
})
