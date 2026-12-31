import { expect, test } from 'vitest'
import type { Person, Proof } from '../ancestry'
import { firstBreak, layFan, samePath, type Place } from '../fan/layout'
import { floorsOf, MOST_FLOORS, outline, placeAt, placesOf, ribbonOf, shareOf, visibleOnPath } from './layout'

const person = (given: string, father?: number, mother?: number, proof: Proof = 'prouve'): Person => ({
  id: given,
  sex: 'U',
  given,
  years: '',
  ...(father !== undefined && { father: { person: father, proof } }),
  ...(mother !== undefined && { mother: { person: mother, proof } }),
})
/** Every cell is filled, up to this generation. */
const full = (generations: number) =>
  Array.from({ length: 2 ** generations - 1 }, (_, i) => {
    const known = i < 2 ** (generations - 1) - 1
    return person(`${i}`, known ? 2 * i + 1 : undefined, known ? 2 * i + 2 : undefined)
  })
const river = (floors: number) => ({ width: 1024, floor: 100, floors })

test('a parent takes half of the width of the child, whatever is known behind', () => {
  // Nothing of the mother; ten generations behind the father, always the same way.
  const people = [person('a', 1, 2), person('b', 3), person('c')]
  for (let i = 3; i < 13; i++) people.push(person(`${i}`, i + 1))
  people.push(person('end'))
  const fan = layFan(people)
  const { known, unknown } = placesOf(fan, MOST_FLOORS)
  for (const place of [...known, ...unknown]) {
    const { share } = shareOf(place)
    expect(share).toBe(0.5 ** (place.generation - 1))
    if (!place.child) continue
    const [own, child] = [place, place.child].map((one) => ribbonOf(one, river(9)))
    expect(own.width).toBeCloseTo(child.width / 2)
    // It leaves its own half of the ribbon of the child.
    expect(own.from).toBeCloseTo(child.left + (place.role === 'mother' ? own.width : 0))
    expect(own.bottom).toBe(child.top)
  }
})

test('what nobody knows goes on up to the last floor', () => {
  const fan = layFan([person('a', 1, 2), person('b', 3, 4), person('c'), person('d'), person('e')])
  expect(floorsOf(fan)).toBe(3)
  const unknown = placesOf(fan, 3).unknown
  expect(unknown.map(({ child, role }) => [child!.person, role])).toEqual([[2, 'father'], [2, 'mother']])
  for (const place of unknown) expect(ribbonOf(place, river(3))).toMatchObject({ bottom: 100, top: 0 })
  // Not those above the last generation that is shown.
  expect(placesOf(fan, 2).unknown).toEqual([])
})

test('nine floors at most, and no more than the user wants', () => {
  const fan = layFan(full(10))
  expect(floorsOf(fan)).toBe(9)
  expect(floorsOf(fan, 4)).toBe(4)
  expect(placesOf(fan, 9).known).toHaveLength(511)
})

test('no two ribbons of a floor touch', () => {
  const { known } = placesOf(layFan(full(6)), 6)
  const floor = known.filter(({ generation }) => generation === 6).map((place) => ribbonOf(place, river(6)))
  floor.slice(1).forEach((one, i) => expect(one.left).toBeGreaterThan(floor[i].left + floor[i].width))
})

test('an ancestor reached by two ways has two ribbons, each with its proof', () => {
  const people = [person('a', 1, 2), person('b', 3), person('c', 3, undefined, 'sans_source'), person('d')]
  const twice = placesOf(layFan(people), 3).known.filter(({ person }) => person === 3)
  expect(twice.map(({ linked }) => linked)).toEqual([true, false])
})

test('switching drawings keeps the selected path, even when another is shorter', () => {
  const people = [person('a', 1, 2), person('b', 3), person('c', 4, undefined, 'recit'), person('d'), person('e', 3)]
  const fan = layFan(people, 0, 4)
  const flow = layFan(people)
  const [short, long] = fan.places.get(3)!
  const ribbon = samePath(flow, long)!
  expect(ribbon).toBe(flow.places.get(3)![1])
  expect(firstBreak(ribbon)?.child?.person).toBe(2)
  expect(samePath(fan, ribbon)).toBe(long)
  const limited = layFan(people, 0, 3)
  expect(samePath(limited, ribbon)).toBeNull()
  expect(samePath(limited, short)).toBe(limited.places.get(3)![0])
  const ribbons = new Map(placesOf(flow, 3).known.map((place) => [place, ribbonOf(place, river(3))]))
  expect(visibleOnPath(ribbon, ribbons)).toBe(ribbon.child)
  expect(visibleOnPath(ribbon, ribbons)?.person).toBe(4)
})

test('a point leads to the closest ribbon, and through what is not known', () => {
  const fan = layFan([person('a', 1), person('b', undefined, 2), person('c')])
  const root = fan.root
  const at = (x: number, y: number): Place | null => placeAt(root, x, y, river(3))
  expect(at(1000, 250)).toBe(root)
  expect(at(10, 150)!.person).toBe(1)
  expect(at(300, 50)!.person).toBe(2)
  expect(at(10, 50)).toMatchObject({ person: null, role: 'father', generation: 3 })
  // The unknown mother of the first one, two floors higher too.
  expect(at(1000, 50)).toMatchObject({ person: null, role: 'mother', generation: 2 })
  expect([at(-1, 50), at(1024, 50), at(5, 300), at(5, -1)]).toEqual([null, null, null, null])
})

test('a ribbon is as wide all along', () => {
  const { left, width, from, bottom } = { left: 10, width: 20, from: 30, bottom: 100 }
  expect(outline({ left, width, from, bottom, top: 0, bend: 40 })).toBe('M30 100C30 80 10 80 10 60V0H30V60C30 80 50 80 50 100Z')
  expect(outline({ left, width, from: left, bottom, top: 0, bend: 0 })).toBe('M10 100V0H30V100Z')
})
