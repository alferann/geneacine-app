import { expect, test } from 'vitest'
import { between, fitView, keepInSight, zoomAt } from './view'

const BOUNDS = { left: -2000, top: -2400, right: 1000, bottom: 300 }
const SCREEN = { width: 1600, height: 1000 }

test('the whole fan is between the controls, in the middle', () => {
  const { zoom, x, y } = fitView(BOUNDS, SCREEN, { top: 90, bottom: 110, side: 30 })
  expect(y + zoom * BOUNDS.top).toBeCloseTo(90)
  expect(y + zoom * BOUNDS.bottom).toBeCloseTo(890)
  expect(x + zoom * BOUNDS.left).toBeCloseTo(1600 - (x + zoom * BOUNDS.right))
  // A small tree is not blown up.
  const small = { left: -300, top: -300, right: 300, bottom: 300 }
  expect(fitView(small, SCREEN, { top: 0, bottom: 0, side: 0 }).zoom).toBe(0.6)
})

test('zooming keeps what is under the pointer', () => {
  const before = { zoom: 0.5, x: 700, y: 800 }
  const after = zoomAt(before, 2, 300, 200)
  expect((300 - after.x) / after.zoom).toBeCloseTo((300 - before.x) / before.zoom)
  expect((200 - after.y) / after.zoom).toBeCloseTo((200 - before.y) / before.zoom)
  // On the way too.
  const half = between(before, after, 0.5)
  expect(half.zoom).toBeCloseTo(1)
  expect((300 - half.x) / half.zoom).toBeCloseTo((300 - before.x) / before.zoom)
  expect(between(before, after, 1)).toBe(after)
  expect(between(before, { ...before, x: 800 }, 0.5).x).toBeCloseTo(750)
})

test('the fan cannot be lost out of the screen', () => {
  for (const x of [-1e6, 1e6]) {
    const view = keepInSight({ zoom: 1, x, y: x }, BOUNDS, SCREEN)
    expect(view.x + BOUNDS.right).toBeGreaterThan(0)
    expect(view.x + BOUNDS.left).toBeLessThan(SCREEN.width)
    expect(view.y + BOUNDS.bottom).toBeGreaterThan(0)
    expect(view.y + BOUNDS.top).toBeLessThan(SCREEN.height)
  }
  const inside = { zoom: 1, x: 800, y: 900 }
  expect(keepInSight(inside, BOUNDS, SCREEN)).toEqual(inside)
})
