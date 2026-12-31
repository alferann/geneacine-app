import { afterEach, expect, test, vi } from 'vitest'
import { cssOf, keepColouring, readColouring } from './colours'

afterEach(() => vi.unstubAllGlobals())

test('the colours chosen last come back, and only those that exist', () => {
  const kept = new Map<string, string>()
  vi.stubGlobal('localStorage', {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => kept.set(key, value),
  })
  expect(readColouring()).toBe('branch')
  keepColouring('origin')
  expect(readColouring()).toBe('origin')
  for (const key of kept.keys()) kept.set(key, 'toString')
  expect(readColouring()).toBe('branch')
})

test('a browser that keeps nothing changes nothing else', () => {
  const refuse = () => {
    throw new Error('refused')
  }
  vi.stubGlobal('localStorage', { getItem: refuse, setItem: refuse })
  keepColouring('origin')
  expect(readColouring()).toBe('branch')
})

test('a tint is made of tokens, so that a theme can change them', () => {
  expect(cssOf({ token: '--origin-3' })).toBe('var(--origin-3)')
  expect(cssOf({ token: '--origin-3', towards: '--lift', by: 14 })).toBe(
    'color-mix(in srgb, var(--origin-3), var(--lift) 14%)',
  )
})
