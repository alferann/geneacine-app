import { expect, test } from 'vitest'
import { isVague, isWithin } from './period'

const after = { from: '1601-01-01', to: null }
const before = { from: null, to: '1799-12-31' }
const say = (one: { from: string | null; to: string | null }, since: number | null, until: number | null) =>
  isWithin(one, { since, until }) ? 'in' : isVague(one, { since, until }) ? 'vague' : 'out'

test('a date open on one side counts for one long life, and is too vague beyond', () => {
  expect(say(after, 1700, 1750)).toBe('in')
  expect(say(after, 1711, null)).toBe('in')
  expect(say(after, 1712, null)).toBe('vague')
  expect(say(after, 1850, 1900)).toBe('vague')
  expect(say(after, 1500, 1600)).toBe('out')
  expect(say(before, 1600, 1689)).toBe('in')
  expect(say(before, 1600, 1688)).toBe('vague')
  expect(say(before, 1800, null)).toBe('out')
  // Before the first year there is.
  expect(say({ from: null, to: '0050-12-31' }, null, 10)).toBe('in')
})

test('what has no date is vague, and nothing is once all years are', () => {
  const none = { from: null, to: null }
  expect(say(none, 1850, null)).toBe('vague')
  expect(say(none, null, null)).toBe('in')
  expect(isVague(after, { since: null, until: null })).toBe(false)
  // A date with both ends is as wide as it says.
  expect(say({ from: '1500-01-01', to: '1900-12-31' }, 1700, 1750)).toBe('in')
})
