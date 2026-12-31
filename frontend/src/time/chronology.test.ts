import { render } from 'svelte/server'
import { expect, test } from 'vitest'
import type { Period } from '../period'
import { countVague, descend, follow, onlyPicture, picturesOf, UNDATED, type Chronology, type Event } from './chronology'
import FactLine from './FactLine.svelte'

const ALL: Period = { since: null, until: null }
const person = (id: string, parents: number[] = [], branches: number[] = []) => ({
  id, sex: 'U' as const, given: id, years: '', parents, branches, doubt: null,
})
const event = (id: string, day: string | null, people: number[], more: Partial<Event> = {}): Event => ({
  id, type: 'Birth', date: day ?? '', day, from: day, to: day, place: null, description: '', proof: 'prouve',
  people: people.map((one) => ({ person: one, role: 'Primary' })), citations: [], documents: [], ...more,
})

/** You, your parents Dad and Mum, his father Old, whose other son is Uncle, wed to Aunt. */
const FOUND: Chronology = {
  centre: 0,
  apart: 0,
  untold: 0,
  people: [
    person('You', [1, 2], [0, 2]), person('Dad', [3], [0]), person('Mum', [], [2]),
    person('Old', [], [0]), person('Uncle', [3], [0]), person('Aunt'),
  ],
  doubts: [],
  branches: [{ at: 0, person: 3 }],
  places: [],
  events: [
    event('old', '1899-05-01', [3]),
    event('dad', '1901-01-01', [1]),
    event('wed', '1930-01-01', [4, 5], { type: 'Marriage', citations: [0], people: [
      { person: 4, role: 'Family' }, { person: 5, role: 'Family' }, { person: 2, role: 'Witness' },
    ] }),
    event('again', '1935-01-01', [4, 5], { type: 'Marriage', citations: [1, 2], documents: [0], other: true }),
    event('you', null, [0]),
  ],
  facts: [[0], [1], [2, 3]],
  undated: [[4]],
  stories: [{ people: [4, 5], day: '1930-01-01', doubt: null, sentences: [{ event: 2, pieces: [] }, { event: 3, pieces: [] }] }],
  citations: [
    { source: 0, page: '1', doubtful: false, documents: [1] },
    { source: 0, page: '2', doubtful: false, documents: [0, 1] },
    { source: 0, page: '3', doubtful: false, documents: [] },
  ],
  sources: [{ id: 'S1', title: 'Registre', documents: [] }],
  documents: ['O1', 'O2'].map((id) => ({ id, title: id, missing: false })),
}
const names = (followed: string | null) => {
  const some = follow(FOUND, followed)
  return some && [...some].map((at) => FOUND.people[at].id).sort()
}
const keys = (followed: string | null, period = ALL) =>
  descend(FOUND, follow(FOUND, followed), period).map(({ century, items }) => [century, ...items.map(({ key }) => key)])

test('a grandparent is a branch, anybody else is a line up and down', () => {
  expect(names(null)).toBeNull()
  expect(names('Old')).toEqual(['Dad', 'Old', 'Uncle', 'You'])
  // Neither his brother nor his wife.
  expect(names('Dad')).toEqual(['Dad', 'Old', 'You'])
  expect(names('Elsewhere')).toEqual([])
  // The same grandfather on both sides.
  const twice = { ...FOUND, branches: [...FOUND.branches, { at: 2, person: 3 }] }
  expect([...follow(twice, 'Old')!]).toContain(2)
})

test('each fact is there once, its versions together, by century, and the undated are the last', () => {
  expect(keys(null)).toEqual([[19, 'old'], [20, 'dad', 'wed', 'recit~Uncle~Aunt'], [UNDATED, 'you']])
  const [, { items, facts }] = descend(FOUND, null, ALL)
  expect(facts).toBe(2)
  expect('versions' in items[1] && items[1].versions.map(({ id }) => id)).toEqual(['wed', 'again'])
})

test('a witness does not bring the wedding of others in their line', () => {
  expect(keys('Mum')).toEqual([[UNDATED, 'you']])
  expect(keys('Aunt')).toEqual([[20, 'wed', 'recit~Uncle~Aunt']])
})

test('the years keep a fact that one of its versions puts there, with its story', () => {
  expect(keys(null, { since: 1934, until: 1940 })).toEqual([[20, 'wed', 'recit~Uncle~Aunt']])
  expect(countVague(FOUND, null, { since: 1934, until: 1940 })).toBe(1)
  expect(countVague(FOUND, null, ALL)).toBe(0)
})

test('a branch and some years together keep only what is of both', () => {
  expect(keys('Old', { since: 1900, until: 1932 })).toEqual([[20, 'dad', 'wed', 'recit~Uncle~Aunt']])
  expect(keys('Dad', { since: 1900, until: 1932 })).toEqual([[20, 'dad']])
  expect(keys('Old', { since: 1950, until: 1960 })).toEqual([])
})

test('the picture of an event is that of its own record, and opens alone only when it says all', () => {
  const [, , wed, again] = FOUND.events
  expect(picturesOf(FOUND, wed).map(({ id }) => id)).toEqual(['O2'])
  expect(onlyPicture(FOUND, wed)?.id).toBe('O2')
  expect(picturesOf(FOUND, again).map(({ id }) => id)).toEqual(['O1', 'O2'])
  expect(onlyPicture(FOUND, again)).toBeNull()
  // Another record of the same event has no picture: it is to be said too.
  expect(onlyPicture(FOUND, { ...wed, citations: [0, 2] })).toBeNull()
})

test('a thumbnail leaves the other source and any warning within reach, even without a story', () => {
  const wed = FOUND.events[2]
  const noop = () => {}
  const line = (found: Chronology, event: Event) => render(FactLine, {
    props: { found, versions: [event], onperson: noop, onplace: noop, ondocument: noop },
  }).body
  const mixed = line(FOUND, { ...wed, citations: [0, 2] })
  expect(mixed).toContain('aria-label="Ouvrir : O2"')
  expect(mixed).toContain('aria-label="Les documents"')
  expect(line(FOUND, wed)).not.toContain('aria-label="Les documents"')

  const weak = { ...FOUND, citations: [{ ...FOUND.citations[0], doubtful: true }] }
  expect(onlyPicture(weak, wed)).toBeNull()
  expect(line(weak, wed)).toContain('aria-label="Les documents"')
  const missing = { ...FOUND, documents: FOUND.documents.map((one) => ({ ...one, missing: true })) }
  expect(onlyPicture(missing, wed)).toBeNull()
  expect(line(missing, wed)).toContain('aria-label="Les documents"')
})
