/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import { expect, test } from 'vitest'

const file = readFileSync('src/opening.js', 'utf8')

/** The page as the browser opens it, before anything else is there. */
function open(kept: string | null | Error, device: { matches: boolean }, writable = true) {
  const page = Object.assign(new EventTarget(), { root: { dataset: {} as Record<string, string> }, metas: {} as Record<string, string>, kept })
  const answers = Object.assign(new EventTarget(), device)
  runInNewContext(file, {
    Event,
    matchMedia: () => answers,
    document: {
      documentElement: page.root,
      querySelector: (one: string) => ({ setAttribute: (_: string, value: string) => (page.metas[one] = value) }),
    },
    localStorage: {
      getItem() {
        if (page.kept instanceof Error) throw page.kept
        return page.kept
      },
      setItem(_: string, value: string) {
        if (!writable) throw new Error('full')
        if (page.kept instanceof Error) throw page.kept
        page.kept = value
      },
    },
    addEventListener: page.addEventListener.bind(page),
    dispatchEvent: page.dispatchEvent.bind(page),
  })
  const change = (matches: boolean) => {
    answers.matches = matches
    answers.dispatchEvent(new Event('change'))
  }
  const restore = () => page.dispatchEvent(Object.assign(new Event('pageshow'), { persisted: true }))
  return { page, change, answers, restore, theme: () => page.root.dataset.theme }
}

test('what was chosen on this device comes first, then the device', () => {
  const themes = [null, 'light', 'dark', 'pink'].map((kept) => [false, true].map((matches) => open(kept, { matches }).theme()))
  expect(themes).toEqual([['light', 'dark'], ['light', 'light'], ['dark', 'dark'], ['light', 'dark']])
  expect(open('dark', { matches: false }).page.metas).toEqual({ 'meta[name="theme-color"]': '#121311', 'meta[name="color-scheme"]': 'dark' })
})

test('the page follows the device until something is chosen, even if nothing can be kept', () => {
  for (const kept of [null, new Error('refused')]) {
    const { page, change, theme } = open(kept, { matches: false })
    change(true)
    expect(theme()).toBe('dark')
    page.dispatchEvent(new CustomEvent('choose-theme', { detail: 'light' }))
    change(true)
    expect(theme()).toBe('light')
    page.dispatchEvent(new CustomEvent('choose-theme', { detail: 'auto' }))
    expect(theme()).toBe('dark')
  }
})

test('another tab chooses for this one, and paper is always light', () => {
  const { page, theme } = open(null, { matches: false })
  page.kept = 'dark'
  page.dispatchEvent(Object.assign(new Event('storage'), { key: 'couleurs' }))
  expect(theme()).toBe('light')
  page.dispatchEvent(Object.assign(new Event('storage'), { key: 'affichage' }))
  expect(theme()).toBe('dark')
  page.dispatchEvent(new Event('beforeprint'))
  expect(theme()).toBe('light')
  page.dispatchEvent(new Event('afterprint'))
  expect(theme()).toBe('dark')
})

test('Back picks up the other tab and the device even without a change event', () => {
  const { page, answers, restore, theme } = open('light', { matches: false })
  page.kept = 'dark'
  restore()
  expect(theme()).toBe('dark')
  expect(page.root.dataset.choice).toBe('dark')
  page.kept = null
  restore()
  expect(page.root.dataset.choice).toBe('auto')
  expect(theme()).toBe('light')
  answers.matches = true
  restore()
  expect(theme()).toBe('dark')
})

test('an old or unreadable preference cannot undo a choice that could not be saved', () => {
  const { page, restore, theme } = open('light', { matches: false }, false)
  page.dispatchEvent(new CustomEvent('choose-theme', { detail: 'dark' }))
  restore()
  expect(theme()).toBe('dark')
  page.kept = new Error('refused')
  page.dispatchEvent(Object.assign(new Event('storage'), { key: 'affichage' }))
  expect(theme()).toBe('dark')
})

test('changes during printing apply to the screen once printing ends', () => {
  const { page, change, theme } = open(null, { matches: false })
  page.dispatchEvent(new Event('beforeprint'))
  change(true)
  expect(theme()).toBe('light')
  page.kept = 'dark'
  page.dispatchEvent(Object.assign(new Event('storage'), { key: 'affichage' }))
  change(false)
  expect(theme()).toBe('light')
  page.dispatchEvent(new Event('afterprint'))
  expect(theme()).toBe('dark')
})
