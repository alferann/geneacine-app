import { describe, expect, test } from 'vitest'
import type { Person, Proof } from '../ancestry'
import {
  boundsOf,
  centreOf,
  firstBreak,
  GAP,
  innerRadius,
  layFan,
  LEAST,
  narrowest,
  outerRadius,
  placeAt,
  SPAN,
  type Fan,
  type Place,
} from './layout'

type Line = [father: string | null, mother: string | null, proof?: Proof]

/** A tree in a few words: who are the parents of whom, the centre first. */
function tree(lines: Record<string, Line>): Person[] {
  const ids = [...new Set(Object.entries(lines).flatMap(([id, [f, m]]) => [id, f, m]))].filter(
    (id) => id !== null,
  )
  return ids.map((id) => {
    const [father, mother, proof = 'probable'] = lines[id] ?? [null, null]
    const link = (parent: string | null) =>
      parent === null ? undefined : { person: ids.indexOf(parent), proof }
    return { id, sex: 'U', years: '', father: link(father), mother: link(mother) }
  })
}

const FOUR: Record<string, Line> = { me: ['f', 'm'], f: ['ff', 'fm'], m: ['mf', 'mm'] }

/** Every parent known behind one of the ancestors, down to a generation. */
function fill(lines: Record<string, Line>, from: string, generations: number) {
  if (!generations) return lines
  lines[from] = [`${from}f`, `${from}m`]
  fill(lines, `${from}f`, generations - 1)
  fill(lines, `${from}m`, generations - 1)
  return lines
}

function all(fan: Fan): Place[] {
  return [...fan.rings.flat(), ...fan.unknown]
}

function width(place: Place): number {
  return place.end - place.start
}

function find(people: Person[], fan: Fan, id: string): Place[] {
  return fan.places.get(people.findIndex((one) => one.id === id)) ?? []
}

/** Nothing sticks out and nothing is lost, whatever the tree. */
function expectWhole(fan: Fan) {
  for (const place of all(fan)) {
    expect(width(place)).toBeGreaterThan(0)
    if (!place.parents.length) continue
    expect(place.parents[0].start).toBe(place.start)
    expect(place.parents.at(-1)!.end).toBe(place.end)
    if (place.parents.length === 2) expect(place.parents[0].end).toBe(place.parents[1].start)
  }
  expect(fan.root.end - fan.root.start).toBeCloseTo(SPAN)
}

describe('the widths', () => {
  test('four grandparents alike share the fan alike', () => {
    const fan = layFan(tree(FOUR))
    expectWhole(fan)
    for (const place of fan.rings[2]) expect(width(place)).toBeCloseTo(SPAN / 4)
    expect(fan.rings[2].map((place) => place.branch)).toEqual([0, 1, 2, 3])
    expect(fan.rings[2][1].end).toBeCloseTo(0)
  })

  test('a grandparent with a thousand ancestors leaves a readable width to the others', () => {
    const people = tree(fill({ ...FOUR }, 'ff', 9))
    const fan = layFan(people)
    expectWhole(fan)
    const [long, ...short] = fan.rings[2].map(width)
    expect(long).toBeGreaterThan(SPAN / 2)
    for (const one of short) expect(one).toBeGreaterThanOrEqual(LEAST)
    expect(fan.rings[2][0].count).toBe(1023)
    const oldest = Math.min(...fan.rings.at(-1)!.map(width))
    expect(narrowest(fan)).toBeCloseTo((oldest * (innerRadius(12) + outerRadius(12))) / 2)
  })

  test('the rest goes to each according to the ancestors found', () => {
    const fan = layFan(tree(fill(fill({ ...FOUR }, 'ff', 3), 'mm', 1)))
    const over = fan.rings[2].map((place) => width(place) - LEAST)
    expect(over[0] / over[1]).toBeCloseTo(15)
    expect(over[3] / over[2]).toBeCloseTo(3)
  })

  test('a missing grandparent leaves a gap, a missing parent too', () => {
    const fan = layFan(tree({ me: ['f', null], f: [null, 'fm'] }))
    expectWhole(fan)
    expect(fan.unknown.filter((place) => place.generation <= 3).map(width)).toEqual([
      expect.closeTo(GAP),
      expect.closeTo(GAP),
    ])
    expect(width(fan.rings[2][0])).toBeCloseTo(SPAN - 2 * GAP)
  })

  test('the outermost cells of a line all have the same length', () => {
    const lines = fill({ ...FOUR }, 'ff', 5)
    lines.fff = [null, null]
    const people = tree(lines)
    const fan = layFan(people)
    const ends = fan.rings.flat().filter((place) => place.branch === 0 && !place.parents.some((p) => p.person !== null))
    const lengths = ends.map(
      (place) => (width(place) * (innerRadius(place.generation) + outerRadius(place.generation))) / 2,
    )
    expect(ends.length).toBeGreaterThan(16)
    expect(Math.max(...lengths) / Math.min(...lengths)).toBeCloseTo(1)
  })
})

describe('odd trees', () => {
  test('one person alone: a centre, and two parents to look for', () => {
    const fan = layFan(tree({ me: [null, null] }))
    expectWhole(fan)
    expect(fan.rings).toEqual([[fan.root]])
    expect(fan.unknown.map(width)).toEqual([expect.closeTo(SPAN / 2), expect.closeTo(SPAN / 2)])
    expect(boundsOf(fan)).toEqual({ left: -300, top: -300, right: 300, bottom: 300 })
  })

  test('parents without any known parent', () => {
    const fan = layFan(tree({ me: ['f', 'm'] }))
    expectWhole(fan)
    expect(fan.rings[1].map(width)).toEqual([expect.closeTo(SPAN / 2), expect.closeTo(SPAN / 2)])
  })

  test('an ancestor through both parents has a place on each side', () => {
    const people = tree({ me: ['f', 'm'], f: ['a', null], m: [null, 'b'], a: ['old', null], b: ['old', null], old: ['older', null] })
    const fan = layFan(people)
    expectWhole(fan)
    const places = find(people, fan, 'old')
    expect(places.map((place) => place.branch)).toEqual([0, 3])
    expect(find(people, fan, 'older')).toHaveLength(2)
    expect(fan.rings.flat()).toHaveLength(9)
  })

  test('it stops at a whole generation when there are too many places', () => {
    const people = tree(fill({}, 'me', 6))
    const fan = layFan(people, 0, Infinity, SPAN, 40)
    expect(fan.rings.map((ring) => ring.length)).toEqual([1, 2, 4, 8, 16])
    expect(fan.cut).toBe(true)
    expectWhole(fan)
  })

  test('nobody would be drawn for ever, were the tree to turn in circles', () => {
    const people = tree({ me: ['f', 'm'], f: ['me', 'm'], m: ['me', null] })
    expect(layFan(people).cut).toBe(true)
  })
})

describe('a lead for a parent nobody knows', () => {
  const people = tree({ me: ['f', 'm'], f: [null, 'fm'], m: [null, null], fm: ['x', null] })
  const plain = layFan(people)
  for (const id of ['f', 'm']) people.find((one) => one.id === id)!.possible = { father: true }
  const fan = layFan(people)
  const marked = (one: Fan) => one.unknown.filter((place) => place.lead)

  test('its empty place is marked, on the right side', () => {
    expect(marked(fan).map((place) => [people[place.child!.person!].id, place.role, place.person])).toEqual([
      ['f', 'father', null],
      ['m', 'father', null],
    ])
    expect(marked(plain)).toEqual([])
  })

  test('it counts nowhere, and takes no more room', () => {
    const shape = (one: Fan) => all(one).map(({ start, end, count, linked }) => [start, end, count, linked])
    expect(shape(fan)).toEqual(shape(plain))
    expect(fan.places.size).toBe(plain.places.size)
  })

  test('it stays when the generations after are not drawn', () => {
    expect(marked(layFan(people, 0, 2)).map((place) => people[place.child!.person!].id)).toEqual(['m'])
  })
})

describe('fewer generations', () => {
  const people = tree({ ...fill({ ...FOUR }, 'ff', 4), mf: ['x', null] })

  test('the last ones drawn have no parent to look for when theirs are known', () => {
    const fan = layFan(people, 0, 3)
    expect(fan.rings).toHaveLength(3)
    expect(fan.cut).toBe(true)
    expect(fan.unknown.map((place) => people[place.child!.person!].id)).toEqual(['fm', 'fm', 'mm', 'mm'])
    expectWhole(fan)
  })

  test('any ancestor can be the centre', () => {
    const fan = layFan(people, people.findIndex((one) => one.id === 'ff'))
    expect(fan.rings.map((ring) => ring.length)).toEqual([1, 2, 4, 8, 16])
    expectWhole(fan)
  })
})

describe('proofs', () => {
  const people = tree({
    me: ['f', 'm', 'prouve'],
    f: ['ff', 'fm', 'sans_source'],
    ff: ['fff', null, 'prouve'],
    m: ['mf', null, 'probable'],
    mf: ['mff', null, 'recit'],
  })
  const fan = layFan(people)
  const place = (id: string) => find(people, fan, id)[0]

  test('a chain holds until the first link without a proof', () => {
    const linked = people.filter((one) => place(one.id).linked).map((one) => one.id)
    expect(linked).toEqual(['me', 'f', 'm', 'mf'])
  })

  test('what broke first is shown, not what follows', () => {
    expect(firstBreak(place('fff'))).toBe(place('ff'))
    expect(firstBreak(place('mff'))).toBe(place('mff'))
    expect(firstBreak(place('mf'))).toBeNull()
  })
})

test('the pointer finds each place where it is drawn', () => {
  const fan = layFan(tree(fill({ ...FOUR }, 'mf', 5)))
  for (const place of all(fan)) {
    const { x, y } = centreOf(place)
    expect(placeAt(fan, x, y)).toBe(place)
  }
  expect(placeAt(fan, 0, 700)).toBeNull()
  expect(placeAt(fan, 0, -99999)).toBeNull()
})

test('the bounds hold every corner', () => {
  const fan = layFan(tree(fill({ ...FOUR }, 'ff', 4)))
  const { left, top, right, bottom } = boundsOf(fan)
  for (const place of fan.rings.slice(1).flat()) {
    for (const angle of [place.start, (place.start + place.end) / 2, place.end]) {
      const x = outerRadius(place.generation) * Math.sin(angle)
      const y = -outerRadius(place.generation) * Math.cos(angle)
      expect(x).toBeGreaterThanOrEqual(left - 1e-6)
      expect(x).toBeLessThanOrEqual(right + 1e-6)
      expect(y).toBeGreaterThanOrEqual(top - 1e-6)
      expect(y).toBeLessThanOrEqual(bottom + 1e-6)
    }
  }
  expect(-left).toBeGreaterThan(right)
})
