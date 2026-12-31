import { expect, test } from 'vitest'
import { CLOSEST, closeTo, fitted, frameIn, grab, hold, moveOf, pull, seenIn, stretch, toImage, toScreen, touched, upright, WHOLE, zoomAt, type Area } from './view'

const SHAPE = { width: 1000, height: 2000 }
const FREE = { width: 800, height: 600 }

test('the whole document is seen, turned or not', () => {
  expect(fitted(SHAPE, FREE, 0)).toEqual({ width: 300, height: 600 })
  expect(fitted(SHAPE, FREE, 180)).toEqual({ width: 300, height: 600 })
  expect(fitted(SHAPE, FREE, 90)).toEqual({ width: 800, height: 400 })
  // Before the screen is measured.
  expect(fitted(SHAPE, { width: -10, height: 0 }, 0)).toEqual({ width: 0, height: 0 })
})

test('the point under the pointer stays under it', () => {
  const view = { scale: 2, x: 30, y: -10 }
  const at = (one: typeof view) => [(100 - one.x) / one.scale, (50 - one.y) / one.scale]
  expect(at(zoomAt(view, 5, 100, 50))).toEqual(at(view))
  // Even near the edge of a page narrower than the screen.
  const whole = fitted(SHAPE, FREE, 0)
  const closer = zoomAt(WHOLE, 1.5, -149, 299)
  expect(hold(closer, whole)).toEqual(closer)
})

test('the zoom has two ends', () => {
  expect(zoomAt(WHOLE, 0.2, 9, 9)).toEqual(WHOLE)
  expect(zoomAt(WHOLE, 1000, 0, 0).scale).toBe(CLOSEST)
})

test('a document cannot be lost out of the screen', () => {
  const whole = fitted(SHAPE, FREE, 0)
  expect(hold({ scale: 1, x: 500, y: -500 }, whole)).toEqual(WHOLE)
  // Its edges stop where they were.
  expect(hold({ scale: 2, x: 500, y: -500 }, whole)).toEqual({ scale: 2, x: 150, y: -300 })
})

const TURNS = [0, 90, 180, 270]
const rounded = (area: Area | null) => area?.map((at) => Math.round(at * 10) / 10)

test('a place of the image is found on the screen and back, however it is turned', () => {
  // Its top left corner goes around the screen with it, clockwise.
  const corners = TURNS.map((turn) => {
    const whole = fitted(SHAPE, FREE, turn)
    const { x, y } = toScreen({ x: 0, y: 0 }, WHOLE, whole, turn)
    return [Math.sign(x), Math.sign(y)]
  })
  expect(corners).toEqual([[-1, -1], [1, -1], [1, 1], [-1, 1]])
  for (const turn of TURNS) {
    const whole = fitted(SHAPE, FREE, turn)
    const view = hold({ scale: 3, x: 40, y: -70 }, whole)
    const back = toImage(toScreen({ x: 12, y: 81 }, view, whole, turn), view, whole, turn)
    expect(back.x).toBeCloseTo(12)
    expect(back.y).toBeCloseTo(81)
  }
})

test('what is seen of the image is said in percent of the upright one', () => {
  const window: Area = [-400, -300, 400, 300]
  for (const turn of TURNS) expect(seenIn(window, WHOLE, fitted(SHAPE, FREE, turn), turn)).toEqual([0, 0, 100, 100])
  // Four times closer, 1200 x 2400 pixels, on its top left quarter: 800 x 600 are seen.
  const whole = fitted(SHAPE, FREE, 0)
  expect(rounded(seenIn(window, { scale: 4, x: 200, y: 900 }, whole, 0))).toEqual([0, 0, 66.7, 25])
  // On its side, 3200 x 1600 pixels: the left of the screen is the bottom of the page.
  const aside = fitted(SHAPE, FREE, 90)
  expect(rounded(seenIn(window, { scale: 4, x: 1200, y: 500 }, aside, 90))).toEqual([0, 75, 37.5, 100])
  expect(rounded(seenIn(window, { scale: 4, x: 1200, y: 500 }, aside, 270))).toEqual([62.5, 0, 100, 25])
  // Before the image is there.
  expect(seenIn(window, WHOLE, { width: 0, height: 0 }, 0)).toBeNull()
})

test('a line comes on the screen, large enough to be read', () => {
  const line: Area = [30, 90, 90, 92]
  for (const turn of TURNS) {
    const whole = fitted(SHAPE, FREE, turn)
    const view = closeTo(line, WHOLE, whole, FREE, turn)
    const [one, other] = [toScreen({ x: 30, y: 90 }, view, whole, turn), toScreen({ x: 90, y: 92 }, view, whole, turn)]
    const [across, down] = [Math.abs(one.x - other.x), Math.abs(one.y - other.y)]
    expect(Math.min(across, down)).toBeGreaterThan(19)
    for (const { x, y } of [one, other]) {
      expect(Math.abs(x)).toBeLessThanOrEqual(FREE.width / 2)
      expect(Math.abs(y)).toBeLessThanOrEqual(FREE.height / 2)
    }
    // It is there: nothing moves any more.
    expect(closeTo(line, view, whole, FREE, turn)).toBe(view)
  }
  // Closer than needed, it stays so as long as the line fits.
  const whole = fitted(SHAPE, FREE, 0)
  expect(closeTo([10, 10, 20, 12], { scale: 6, x: 0, y: 0 }, whole, FREE, 0).scale).toBe(6)
  expect(closeTo([0, 10, 100, 12], { scale: 6, x: 0, y: 0 }, whole, FREE, 0).scale).toBeLessThan(2.7)
})

test('a finger beside a line touches it, far from all of them it touches none', () => {
  const lines: Area[] = [[10, 10, 90, 14], [10, 13, 90, 17], [10, 40, 50, 44]]
  const size = { width: 300, height: 600 }
  const at = (x: number, y: number) => touched(lines, { x, y }, size, 12)
  // Where two of them are over each other, the one whose middle is closer.
  expect([at(50, 13.2), at(50, 13.8), at(20, 38.5), at(53, 42), at(80, 42), at(50, 70)]).toEqual([0, 1, 2, 2, -1, -1])
})

const SIZE = { width: 1000, height: 500 }
const FRAME: Area = [20, 20, 60, 80]
const ALL_OF_IT = [true, true, true, true]

test('a frame is held by a corner, a side or its middle', () => {
  const at = (x: number, y: number, frame = FRAME) => grab(frame, { x, y }, SIZE, 14)
  expect(at(20.5, 21)).toEqual([true, true, false, false])
  expect(at(61, 82)).toEqual([false, false, true, true])
  expect(at(40, 79)).toEqual([false, false, false, true])
  expect(at(40, 50)).toEqual(ALL_OF_IT)
  // Beyond the reach of a finger, it is the image that moves.
  expect(at(62, 50)).toBeNull()
  expect(at(40, 90)).toBeNull()
  // So small that every side is near: the opposite one never comes with it.
  expect(at(20.2, 21.9, [20, 20, 21, 22])).toEqual([true, false, false, true])
})

test('a frame stays in the image, and never closes', () => {
  expect(pull(FRAME, [true, true, true, true], 10, -5)).toEqual([30, 15, 70, 75])
  expect(pull(FRAME, [true, true, true, true], 90, -90)).toEqual([60, 0, 100, 60])
  expect(pull(FRAME, [true, false, false, true], -50, 50)).toEqual([0, 20, 60, 100])
  expect(pull(FRAME, [true, false, false, true], 90, -90)).toEqual([59, 20, 60, 21])
})

test('it starts around what was chosen, or in the middle of what is seen', () => {
  expect(frameIn([0, 0, 100, 40], null)).toEqual([25, 10, 75, 30])
  expect(frameIn([0, 0, 100, 40], [0.5, 10, 30, 12])).toEqual([0, 9, 31, 13])
})

test('a move on the screen follows the document as it is turned', () => {
  expect(moveOf(10, 0, SIZE, 0)).toEqual({ x: 1, y: 0 })
  // A quarter turn clockwise: to the right of the screen is up the image.
  const turned = moveOf(10, 0, SIZE, 90)
  expect([turned.x, turned.y].map((one) => Math.round(one) || 0)).toEqual([0, -2])
})

test('stretching a frame moves its right and bottom edges on screen, however it is turned', () => {
  for (const turn of TURNS) {
    const whole = fitted(SHAPE, FREE, turn)
    const size = upright(whole, 1, turn)
    const box = ([x1, y1, x2, y2]: Area) => {
      const [a, b] = [toScreen({ x: x1, y: y1 }, WHOLE, whole, turn), toScreen({ x: x2, y: y2 }, WHOLE, whole, turn)]
      return [Math.min(a.x, b.x), Math.min(a.y, b.y), Math.max(a.x, b.x), Math.max(a.y, b.y)]
    }
    const before = box(FRAME)
    const wider = box(stretch(FRAME, 10, 0, size, turn))
    const taller = box(stretch(FRAME, 0, 10, size, turn))
    for (const [actual, expected] of [
      [wider, [before[0], before[1], before[2] + 10, before[3]]],
      [taller, [before[0], before[1], before[2], before[3] + 10]],
    ]) {
      for (let i = 0; i < 4; i++) expect(actual[i]).toBeCloseTo(expected[i])
    }
  }
})
