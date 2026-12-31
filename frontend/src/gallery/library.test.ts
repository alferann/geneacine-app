import { expect, test } from 'vitest'
import { NO_FILTER } from '../address'
import { aroundOf, choicesOf, choose, countUndated, originalOf, readSort, sayCut, sortBy, whenOf, whyOf, type Document } from './library'

const one = (id: string, said: Partial<Document> = {}): Document => ({
  id,
  title: id,
  original: id,
  missing: false,
  kind: 'autre',
  date: '',
  dated: null,
  from: null,
  to: null,
  people: [],
  leads: [],
  around: [],
  places: [],
  ...said,
})
const year = (first: number, last = first): Partial<Document> => ({
  dated: 'document',
  from: `${first}-01-01`,
  to: `${last}-12-31`,
})
const ids = (documents: Document[]) => documents.map((one) => one.id).join(' ')

const ALL = [
  one('birth', { kind: 'acte', people: ['ada'], places: ['V'], ...year(1850) }),
  one('album', { kind: 'photo', people: ['ada', 'bob'], leads: ['cleo'], ...year(1900, 1920) }),
  one('old', { kind: 'acte', people: ['bob'], places: ['V'], dated: 'document', to: '1799-12-31' }),
  one('lost', { people: ['ada'] }),
]

test('the filters add up', () => {
  const by = (filters: object) => ids(choose(ALL, { ...NO_FILTER, ...filters }))
  expect(by({})).toBe('birth album old lost')
  expect(by({ who: 'ada' })).toBe('birth album lost')
  expect(by({ who: 'bob', kind: 'acte', place: 'V' })).toBe('old')
  // Only a lead: the album is not said to be hers.
  expect(by({ who: 'cleo' })).toBe('')
})

test('a period takes what may be of it, and never what has no date', () => {
  const by = (since: number | null, until: number | null) => ids(choose(ALL, { ...NO_FILTER, since, until }))
  expect(by(1850, 1850)).toBe('birth')
  expect(by(1910, null)).toBe('album')
  expect(by(null, 1850)).toBe('birth old')
  expect(by(800, 1700)).toBe('old')
  // Too long before for "before 1800" to say it.
  expect(by(800, 1600)).toBe('')
  expect(countUndated(ALL, { ...NO_FILTER, since: 800, until: 1600 })).toBe(2)
  expect(countUndated(ALL, { ...NO_FILTER, since: 1850 })).toBe(1)
  expect(countUndated(ALL, { ...NO_FILTER, since: 1850, who: 'bob' })).toBe(0)
  expect(countUndated(ALL, NO_FILTER)).toBe(0)
})

test('what has no date is last, both ways', () => {
  expect(ids(sortBy(ALL, null))).toBe('old birth album lost')
  expect(ids(sortBy(ALL, '-date'))).toBe('album birth old lost')
  expect(ids(sortBy(ALL, 'titre'))).toBe('album birth lost old')
  expect(ids(sortBy(ALL, 'type'))).toBe('birth old lost album')
  expect(readSort('constructor')).toEqual({ by: 'date', down: false })
})

test('the same title twice keeps one order', () => {
  const twins = [one('b', { title: 'Acte' }), one('a', { title: 'Acte' })]
  expect(ids(sortBy(twins, 'titre'))).toBe('a b')
  expect(ids(sortBy(twins, '-titre'))).toBe('a b')
})

test('a filter only proposes what gives something', () => {
  const person = (id: string, given: string) => ({ id, sex: 'F' as const, given, surname: 'Valombre', years: '' })
  const library = {
    folder: true,
    documents: ALL,
    people: [person('bob', 'Bob'), person('ada', 'Ada'), person('cleo', 'Cléo')],
    places: [{ id: 'V', label: 'Valbrume' }, { id: 'W', label: 'Ailleurs' }],
  }
  const found = choicesOf(library, NO_FILTER)
  expect(found.who.map(({ id, count }) => [id, count])).toEqual([['ada', 3], ['bob', 2]])
  expect(found.kind.map((one) => one.name)).toEqual(['Actes et sources', 'Photos', 'Autres'])
  expect(found.place).toEqual([{ id: 'V', name: 'Valbrume', count: 2 }])
  // Beside the other filters: what is counted is what one gets.
  const both = choicesOf(library, { ...NO_FILTER, kind: 'photo', place: 'V' })
  expect(both.who).toEqual([])
  expect(both.kind.map(({ id, count }) => [id, count])).toEqual([['acte', 2], ['photo', 0]])
  const photos = choicesOf(library, { ...NO_FILTER, kind: 'photo' })
  expect(photos.who.map(({ id, count }) => [id, count])).toEqual([['ada', 1], ['bob', 1]])
})

test('the title of the tree is said beside another one only', () => {
  expect(originalOf(one('scan.jpg'))).toBe('')
  expect(originalOf(one('scan.jpg', { title: 'Mariage', by: 'model' }))).toBe('scan.jpg')
  expect(originalOf(one('scan.jpg', { by: 'user' }))).toBe('')
})

test('from one document to the next', () => {
  const cited = [...ALL, one('register', { around: ['cleo'] })]
  const among = (id: string, shown: Document[], person: string | null) => ids(aroundOf(id, cited, shown, person))
  expect(among('birth', ALL.slice(0, 2), null)).toBe('birth album')
  // An open panel is about somebody, over the gallery as over the fan.
  expect(among('birth', ALL.slice(0, 2), 'ada')).toBe('birth album lost')
  expect(among('album', [], 'cleo')).toBe('album register')
  // One that is in neither: found by the search.
  expect(among('old', ALL.slice(0, 2), 'ada')).toBe('old birth album lost register')
})

test('a detail says where it comes from, and is not among the documents of somebody', () => {
  const cut = { id: 'birth', title: 'Baptême', page: 1, part: [0, 0, 50, 50] as [number, number, number, number] }
  const some = [...ALL, one('detail:1', { kind: 'detail', people: ['ada'], cut })]
  expect(sayCut(cut)).toBe('Découpé dans « Baptême »')
  expect(sayCut({ ...cut, page: 3 })).toBe('Découpé dans « Baptême », page 3')
  expect(ids(choose(some, { ...NO_FILTER, kind: 'detail', who: 'ada' }))).toBe('detail:1')
  expect(ids(aroundOf('birth', some, [], 'ada'))).toBe('birth album lost')
  expect(ids(aroundOf('detail:1', some, some.slice(3), 'ada'))).toBe('lost detail:1')
})

test('the date of an event is not that of the document', () => {
  const dated = { date: '1936', from: null, to: null }
  expect(whenOf({ ...dated, dated: 'document' })).toBe('1936')
  expect(whenOf({ ...dated, dated: 'event' })).toBe('événement : 1936')
  expect(whenOf({ ...dated, date: '', dated: null })).toBe('')
})

test('why somebody is there, and what is only a lead', () => {
  expect(whyOf([{ what: 'person' }])).toBe('')
  expect(whyOf([{ what: 'Birth' }, { what: 'family' }])).toBe('Naissance, son couple')
  expect(whyOf([{ what: 'Census', lead: true }])).toBe('Recensement (piste)')
})
