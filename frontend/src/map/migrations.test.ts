import { expect, test } from 'vitest'
import {
  bend,
  centuryOf,
  chosenCentury,
  countTrips,
  countVague,
  cutsAt,
  doubtsOf,
  drawable,
  gatherLines,
  MOST_LINES,
  ofBranch,
  ordinal,
  sayBranch,
  sayCut,
  sayInterval,
  stepCentury,
  strokesOf,
  turnOf,
  yearsOfCentury,
  type Migrations,
  type Trip,
} from './migrations'
import { project } from './places'

const ALL = { since: null, until: null }
const place = (id: string, latitude: number | null, longitude: number | null, approximate = false) => ({
  id, label: `${id}, Pays`, region: null, country: 'Pays', latitude, longitude, wide: false, approximate,
})
const event = (place: number, from: string | null, to = from, more = {}) => ({
  id: `E${place}${from}`, type: 'Birth', place, date: from ?? '', from, to, proof: 'prouve' as const, ...more,
})
const person = (id: string) => ({ id, sex: 'U' as const, given: id, years: '' })

/** Bob, born in 1698 in A, father of Ada, born in 1702 in B, who died in A in 1780. */
const FOUND: Migrations = {
  people: ['Ada', 'Bob', 'Cleo', 'Dan'].map(person),
  places: [place('A', 45, 1), place('B', 53, -9, true), place('C', null, null)],
  events: [
    event(0, '1698-05-01'),
    event(1, '1702-01-01'),
    event(0, '1780-01-01', '1780-12-31', { type: 'Death' }),
    event(0, null),
  ],
  trips: [
    { person: 0, parent: 1, start: 0, end: 1, from: '1698-05-01', to: '1702-01-01', branches: [0, 1], proof: 'probable' },
    { person: 0, start: 1, end: 2, from: '1702-01-01', to: '1780-12-31', branches: [0, 1] },
    { person: 2, parent: 3, start: 3, end: 1, from: null, to: null, branches: [2], proof: 'prouve' },
  ],
  cuts: [{ person: 3, last: 0, birth: 1, before: false, why: 'unmapped', place: 2, generation: 2, branches: [0] }],
  branches: [],
}

test('a trip over the end of a century is in both', () => {
  const during = (century: number) => gatherLines(FOUND, yearsOfCentury(century)).map(({ key }) => key)
  expect(during(17)).toEqual(['lignee~A~B'])
  expect(during(18)).toEqual(['lignee~A~B', 'vie~B~A'])
  expect(during(19)).toEqual([])
})

test('a life is not a line of generations, and a trip without a date is only in all the years', () => {
  const lines = gatherLines(FOUND, ALL)
  expect(lines.map(({ key, life, trips }) => [key, life, trips.length])).toEqual([
    ['lignee~A~B', false, 2],
    ['vie~B~A', true, 1],
  ])
  expect(countVague(FOUND, yearsOfCentury(17), null)).toBe(1)
  expect(countVague(FOUND, yearsOfCentury(17), 0)).toBe(0)
  expect(countVague(FOUND, ALL, null)).toBe(0)
})

test('the other branches are in grey, not away', () => {
  const lines = gatherLines(FOUND, ALL)
  expect(countTrips(ofBranch(lines, 2))).toBe(1)
  const grey = (branch: number | null, selected: string | null = null) =>
    strokesOf(lines, branch, selected).filter(({ opacity }) => opacity < 0.5).map(({ key }) => key)
  expect(grey(null)).toEqual([])
  expect(grey(2)).toEqual(['vie~B~A'])
  expect(strokesOf(lines, 3, null)).toHaveLength(2)
  // The open one is over the others, in its own colour.
  const [last] = strokesOf(lines, 2, 'vie~B~A').slice(-1)
  expect([last.key, last.tint.token]).toEqual(['vie~B~A', '--pin-active'])
  // Several branches on one line: none has its colour, unless it is chosen.
  expect(strokesOf(lines, null, null).find(({ key }) => key === 'lignee~A~B')!.tint.token).toBe('--pin')
  expect(strokesOf(lines, 2, null).find(({ key }) => key === 'lignee~A~B')!.tint.token).toBe('--grandparent-3')
})

test('the map draws the open line and those of the branch before any other', () => {
  const [first] = gatherLines(FOUND, ALL)
  const lines = Array.from({ length: MOST_LINES + 5 }, (_, i) => ({ ...first, key: `${i}`, trips: [{ ...first.trips[0], branches: [i % 2] }] }))
  const last = `${MOST_LINES + 4}`
  const drawn = drawable(lines, 1, last)
  expect(drawn).toHaveLength(MOST_LINES)
  expect([drawn[0].key, drawn[1].key]).toEqual([last, '1'])
  expect(drawable(lines.slice(5), 1, null)).toEqual(lines.slice(5))
})

test('a hole is told next to the last one who is on the map', () => {
  const [cut] = FOUND.cuts
  expect(sayCut(cut, FOUND)).toMatch(/, pas sur la carte · 2e génération · après /)
  expect(sayCut({ ...cut, before: true, generation: 1, why: 'nothing' }, FOUND)).toMatch(/^naissance inconnue · 1re génération · avant /)
})

test('a line that is lost is marked where it was last seen, in the years of that birth', () => {
  expect([...cutsAt(FOUND, ALL, null)]).toEqual([['B', 1]])
  expect(cutsAt(FOUND, ALL, 1).size).toBe(0)
  expect(cutsAt(FOUND, yearsOfCentury(17), 0).size).toBe(0)
})

test('the centuries', () => {
  expect([1700, 1701, 1800, 1801, 5].map(centuryOf)).toEqual([17, 18, 18, 19, 1])
  expect([1, 14, 16, 18, 19, 20, 21].map(ordinal)).toEqual(['Ier', 'XIVe', 'XVIe', 'XVIIIe', 'XIXe', 'XXe', 'XXIe'])
  expect(yearsOfCentury(18)).toEqual({ since: 1701, until: 1800 })
  expect(chosenCentury({ since: 1701, until: 1800 })).toBe(18)
  for (const other of [ALL, { since: 1700, until: 1799 }, { since: 1701, until: null }]) expect(chosenCentury(other)).toBeNull()
})

test('from one century to the next', () => {
  const step = (since: number | null, until: number | null, by: 1 | -1) => stepCentury({ since, until }, [17, 19], by)
  expect(step(1701, 1800, 1)).toEqual(yearsOfCentury(19))
  expect(step(1701, 1800, -1)).toEqual(yearsOfCentury(17))
  expect(step(1801, 1900, 1)).toBeNull()
  expect(step(1601, 1700, -1)).toBeNull()
  // From all the years, by either end; from others, to the century that they are in.
  expect([step(null, null, 1), step(null, null, -1)]).toEqual([yearsOfCentury(17), yearsOfCentury(19)])
  expect([step(1750, 1820, 1), step(1750, 1820, -1)]).toEqual([yearsOfCentury(19), yearsOfCentury(18)])
  expect(step(1650, null, 1)).toEqual(yearsOfCentury(17))
})

test('there and back are two curves between the same two points', () => {
  const [from, to] = FOUND.places
  const there = bend({ from, to, life: false })
  const back = bend({ from: to, to: from, life: false }).reverse()
  for (const [one, wanted] of [[there[0], from], [there.at(-1)!, to]] as const) {
    expect(one[0]).toBeCloseTo(wanted.longitude!, 6)
    expect(one[1]).toBeCloseTo(wanted.latitude!, 6)
  }
  const middle = (points: [number, number][]) => project(points[16][1], points[16][0], 5)
  expect(turnOf({ from: to, to: { ...to, longitude: 20 } })).toBe(0)
  expect(turnOf({ from: to, to: { ...to, latitude: 20 } })).toBe(90)
  expect(Math.hypot(middle(there)[0] - middle(back)[0], middle(there)[1] - middle(back)[1])).toBeGreaterThan(50)
})

test('when it was, and what makes it less sure', () => {
  const said = (from: string | null, to: string | null) => sayInterval({ from, to })
  expect(said('1698-05-01', '1702-01-01')).toBe('Entre 1698 et 1702')
  expect(said('1698-05-01', '1698-07-01')).toBe('En 1698')
  expect(said(null, '1720-12-31')).toBe('Au plus tard en 1720')
  expect(said('1690-01-01', null)).toBe('Pas avant 1690')
  expect(said(null, null)).toBe('À une date inconnue')
  const doubts = (start: object, end: object) => {
    const events = [{ ...FOUND.events[0], ...start }, { ...FOUND.events[1], ...end }]
    return doubtsOf({ ...FOUND, events }, { ...FOUND.trips[0], start: 0, end: 1 } as Trip)
  }
  expect(doubts({}, { place: 0 })).toEqual([])
  expect(doubts({ contested: true }, {})).toEqual([
    'Un autre acte, aussi sûr, dit un autre endroit que A.',
    'B : emplacement approximatif.',
  ])
  expect(doubts({ from: '1710-01-01' }, { place: 0 })).toEqual(['Ces deux dates se contredisent.'])
  expect(doubts({ type: 'Residence', to: '1705-01-01' }, { place: 0 })).toEqual([
    'Les deux dates se chevauchent : le sens n’est pas sûr.',
  ])
})

test('what a branch lacks', () => {
  const branch = { at: 0, person: 0, people: 9, unplaced: 0, furthest: null }
  expect(sayBranch({ ...branch, generations: 14, empty: 3 })).toBe('14 générations connues, dont 3 sans aucun lieu de naissance utilisable.')
  expect(sayBranch({ ...branch, generations: 4, empty: 0 })).toBe('4 générations connues, toutes avec un lieu de naissance utilisable.')
})
