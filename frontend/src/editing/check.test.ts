import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { Check } from './check.svelte'

beforeEach(() => void vi.useFakeTimers())
afterEach(() => void vi.useRealTimers())

test('only the last thing that was typed is asked, after a pause', async () => {
  const check = new Check<string>()
  const asked: string[] = []
  const ask = (said: string) => async () => (asked.push(said), said)
  check.soon(ask('18'))
  check.soon(ask('1850'))
  expect(check.said).toBeNull()
  await vi.runAllTimersAsync()
  expect([asked, check.said]).toEqual([['1850'], '1850'])
  // It was read already: nothing stops the save.
  expect(await check.now()).toBe(false)
})

test('who saves before the answer reads it first', async () => {
  const check = new Check<string>()
  check.soon(async () => 'vers 1850')
  expect(await check.now()).toBe(true)
  expect(check.said).toBe('vers 1850')
  expect(await check.now()).toBe(false)
  // Asked again, it only stops who saves when it says something else.
  check.soon(async () => 'vers 1850')
  expect(await check.now()).toBe(false)
  check.soon(async () => 'vers 1851')
  expect(await check.now()).toBe(true)
  check.soon(null)
  expect(check.said).toBeNull()
})

test('an answer that comes too late says nothing, and what failed is asked again', async () => {
  const check = new Check<string>()
  let answer = (_: string) => {}
  check.soon(() => new Promise((resolve) => (answer = resolve)))
  const late = check.now()
  let works = false
  check.soon(async () => {
    if (!works) throw new Error('offline')
    return 'new'
  })
  answer('old')
  await late
  expect(check.said).toBeNull()
  expect(await check.now()).toBe(true)
  expect(check.refused).toEqual(new Error('offline'))
  works = true
  expect(await check.now()).toBe(true)
  expect([check.said, check.refused]).toEqual(['new', null])
})
