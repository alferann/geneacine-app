import { expect, test } from 'vitest'
import {
  chooseLabel,
  DATES,
  HEIGHT,
  HEIGHT_WITH_DATES,
  placeFace,
  SMALLEST,
  type Cell,
  type Text,
} from './label'

const NAMES: Text[] = [
  { text: 'Marie Zoé Aubépinel', width: 8.6, shortened: 0 },
  { text: 'Marie Aubépinel', width: 6.8, shortened: 1 },
  { text: 'M. Aubépinel', width: 5.4, shortened: 2 },
]
const GIVEN: Text = { text: 'Marie', width: 2.4, shortened: 1 }
const YEARS = 5.5

function choose(cell: Cell, tallest = 17) {
  return chooseLabel(cell, NAMES, GIVEN, YEARS, tallest)
}

test('no name ever comes out of its cell', () => {
  let written = 0
  for (let inner = 20; inner < 4000; inner *= 1.35) {
    for (let depth = 8; depth < 600; depth *= 1.4) {
      for (let angle = 0.002; angle < 4; angle *= 1.5) {
        const cell = { inner, outer: inner + depth, angle }
        const label = choose(cell)
        if (!label) continue
        written++
        const name = [...NAMES, GIVEN].find((one) => one.text === label.text)!
        const wide = label.size * (label.dates ? Math.max(name.width, YEARS * DATES) : name.width)
        const high = label.size * (label.dates ? HEIGHT_WITH_DATES : HEIGHT)
        const [along, across] = label.radial ? [wide, high] : [high, wide]
        const middle = inner + depth / 2
        for (const x of [middle - along / 2, middle + along / 2]) {
          const corner = Math.hypot(x, across / 2)
          expect(corner).toBeLessThanOrEqual(cell.outer)
          expect(x).toBeGreaterThanOrEqual(cell.inner)
          expect(Math.atan2(across / 2, x)).toBeLessThanOrEqual(angle / 2)
        }
        expect(label.size).toBeGreaterThanOrEqual(SMALLEST)
      }
    }
  }
  expect(written).toBeGreaterThan(300)
})

test('a large cell has the whole name and the dates, along the radius', () => {
  expect(choose({ inner: 900, outer: 1200, angle: 0.1 })).toEqual({
    text: 'Marie Zoé Aubépinel',
    size: 17,
    radial: true,
    dates: true,
  })
})

test('a thin cell has a smaller name without dates, then nothing', () => {
  const thin = choose({ inner: 900, outer: 1040, angle: 0.013 })
  expect(thin).toMatchObject({ radial: true, dates: false })
  expect(choose({ inner: 900, outer: 1040, angle: 0.006 })).toBeNull()
})

test('a short cell shortens the name, a wide one turns it', () => {
  const short = chooseLabel({ inner: 900, outer: 958, angle: 0.03 }, NAMES, null, YEARS, 17)
  expect(short?.text).toBe('M. Aubépinel')
  expect(choose({ inner: 900, outer: 930, angle: 0.3 })).toMatchObject({ radial: false })
  // The grandparents of a whole fan: the given name says it better.
  expect(choose({ inner: 90, outer: 134, angle: 0.7 })).toMatchObject({ text: 'Marie' })
})

test('a face stays inside its cell, and the name keeps the rest', () => {
  let shown = 0
  for (let inner = 20; inner < 4000; inner *= 1.35) {
    for (let depth = 8; depth < 600; depth *= 1.4) {
      for (let angle = 0.002; angle < 4; angle *= 1.5) {
        const cell = { inner, outer: inner + depth, angle }
        const face = placeFace(cell)
        if (!face) continue
        shown++
        const half = face.size / 2
        expect(face.radius + half).toBeLessThan(cell.outer)
        // How far its middle is from the two sides.
        const aside = angle >= Math.PI ? face.radius : face.radius * Math.sin(angle / 2)
        expect(aside).toBeGreaterThan(half)
        expect(face.rest.outer).toBeLessThanOrEqual(face.radius - half + 1e-9)
        expect(face.rest.outer - inner).toBeGreaterThan(0.35 * depth)
      }
    }
  }
  expect(shown).toBeGreaterThan(100)
})
