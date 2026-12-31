import { expect, test } from 'vitest'
import { around, cornersOf, frameOf, hold, move, rotateTo, smallest, START, turnCorners, turned, zoom } from './frame'

const WIDE = { width: 1600, height: 1100 }
const TALL = { width: 900, height: 1200 }
const RIBBON = { width: 6000, height: 300 }
const SHAPES = [WIDE, TALL, RIBBON]
const FACE = { x: 0.3, y: 0.4, size: 0.2 }
const round = (values: object) => Object.values(values).map((value) => Math.round(value * 1000) / 1000)

test('what is kept is a square of the picture, that gives the same circle again', () => {
  for (const shape of SHAPES) {
    const corners = cornersOf(FACE, shape)
    const across = ((corners.x2 - corners.x1) * shape.width) / 100
    const down = ((corners.y2 - corners.y1) * shape.height) / 100
    expect(across).toBeCloseTo(down)
    expect(round(frameOf(corners, shape))).toEqual(round(FACE))
  }
})

test('the circle never leaves the picture, wherever it is pushed', () => {
  for (const shape of SHAPES) {
    let frame = hold(START, shape)
    for (const [x, y, size] of [[900, 0, 0.1], [0, -9000, 0.02], [-40000, 300, 0], [5, 9999, 9]]) {
      frame = move(zoom(frame, shape, 300, size, x / 10, y / 10), shape, 300, x, y)
      const { x1, y1, x2, y2 } = cornersOf(frame, shape)
      expect(Math.min(x1, y1)).toBeGreaterThanOrEqual(0)
      expect(Math.max(x2, y2)).toBeLessThanOrEqual(100)
      // Smaller, the server would refuse it.
      expect(Math.min(x2 - x1, y2 - y1)).toBeGreaterThan(0.5)
      expect(frame.size).toBeGreaterThanOrEqual(smallest(shape))
    }
    expect(frame.size).toBe(1)
  }
})

test('the picture follows the finger, and what is under it stays there', () => {
  const circle = 300
  const picture = around(FACE, WIDE, circle)
  const moved = move(FACE, WIDE, circle, 30, -20)
  expect((FACE.x - moved.x) * picture.width).toBeCloseTo(30)
  expect((FACE.y - moved.y) * picture.height).toBeCloseTo(-20)

  const closer = zoom(FACE, WIDE, circle, 0.1, 80, 50)
  const under = (frame: typeof FACE) => {
    const { width, height } = around(frame, WIDE, circle)
    return [frame.x + 80 / width, frame.y + 50 / height]
  }
  expect(round(under(closer))).toEqual(round(under(FACE)))
})

test('a turned picture keeps the same face under the circle', () => {
  const lying = { width: WIDE.height, height: WIDE.width }
  const corners = cornersOf(FACE, WIDE)
  expect(round(cornersOf(turned(FACE), lying))).toEqual(round(turnCorners(corners, 90)))
  for (const degrees of [0, 90, 180, 270]) {
    // As it is kept: before the picture was turned.
    expect(round(turnCorners(turnCorners(corners, degrees), 360 - degrees))).toEqual(round(corners))
  }
  expect(turnCorners({ x1: 0, y1: 0, x2: 10, y2: 20 }, 90)).toEqual({ x1: 80, y1: 0, x2: 100, y2: 10 })
})

test('a part that is not a square is held whole', () => {
  const { x1, y1, x2, y2 } = cornersOf(frameOf({ x1: 20, y1: 20, x2: 30, y2: 50 }, WIDE), WIDE)
  expect(x1 < 20 && x2 > 30).toBe(true)
  expect([y1, y2].map(Math.round)).toEqual([20, 50])
})

test('rotating and reverting keeps any movement made in between', () => {
  const step1 = rotateTo(FACE, WIDE, 0, 90)
  expect(step1.shape).toEqual({ width: WIDE.height, height: WIDE.width })
  const panned = move(step1.frame, step1.shape, 300, 40, -20)
  const reverted = rotateTo(panned, step1.shape, 90, 0)
  expect(reverted.shape).toEqual(WIDE)
  expect(round(cornersOf(reverted.frame, WIDE))).toEqual(round(turnCorners(cornersOf(panned, step1.shape), 270)))

  const twice = rotateTo(FACE, WIDE, 0, 180)
  const back = rotateTo(twice.frame, twice.shape, 180, 0)
  expect(back.shape).toEqual(WIDE)
  expect(round(back.frame)).toEqual(round(FACE))
})
