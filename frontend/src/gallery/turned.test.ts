import { afterEach, expect, test, vi } from 'vitest'
import { turned, turnOf, turnTo } from './turned.svelte'

afterEach(() => vi.unstubAllGlobals())

/** A server that answers when it is told to. */
function server() {
  const asked: { degrees: string | null; answer: (status: number) => void }[] = []
  vi.stubGlobal('fetch', (address: string) => {
    const degrees = new URLSearchParams(address.split('?')[1]).get('degrees')
    return new Promise((resolve) => {
      asked.push({ degrees, answer: (status) => resolve(status === 204 ? new Response(null, { status }) : Response.json({}, { status })) })
    })
  })
  return asked
}
const soon = () => new Promise((resolve) => setTimeout(resolve))

test('two quick turns that both fail show what is kept', async () => {
  const asked = server()
  const both = [turnTo('a', 90), (await soon(), turnTo('a', 180))].map((one) => one.catch(() => 'refused'))
  expect(turnOf('a')).toBe(180)
  asked[0].answer(503)
  await soon()
  expect(turnOf('a')).toBe(180)
  asked[1].answer(503)
  expect(await Promise.all(both)).toEqual(['refused', 'refused'])
  expect(turnOf('a')).toBe(0)
  expect(turnOf('a', 270)).toBe(270)
})

test('a slow one is still shown when one comes back to the document', async () => {
  const asked = server()
  const kept = turnTo('b', 90)
  await soon()
  // What the server said before it was kept.
  expect(turnOf('b', 0)).toBe(90)
  asked[0].answer(204)
  await kept
  expect([turnOf('b', 0), turned.b]).toEqual([90, 90])
})

test('only the last of many quick turns is asked for', async () => {
  const asked = server()
  const all = [90, 180, 270].map((degrees) => turnTo('c', degrees))
  await soon()
  expect(asked.map((one) => one.degrees)).toEqual(['270'])
  asked[0].answer(204)
  await Promise.all(all)
  expect(turnOf('c')).toBe(270)
})
