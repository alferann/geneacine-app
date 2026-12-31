import { expect, test } from 'vitest'
import { readSession, signIn, signOut } from './session'

const offline = async () => Promise.reject(new Error('offline'))
const answer = (status: number, body?: object) => async () =>
  new Response(body && JSON.stringify(body), { status })

test('the session is what the server says', async () => {
  const session = { open: false, password: true }
  expect(await readSession(answer(200, session))).toEqual(session)
  expect(await readSession(answer(500))).toBeNull()
  expect(await readSession(offline)).toBeNull()
})

test('a refused password says why, in the words of the server', async () => {
  expect(await signIn('x', answer(204))).toBeNull()
  expect(await signIn('x', answer(429, { detail: 'Trop d’essais.' }))).toBe('Trop d’essais.')
  expect(await signIn('x', answer(502))).toBe('Le serveur ne répond pas.')
  expect(await signIn('x', answer(502, {}))).toBe('Le serveur ne répond pas.')
  expect(await signIn('x', offline)).toBe('Le serveur ne répond pas.')
})

test('signing out never pretends', async () => {
  expect(await signOut(answer(204))).toBe(true)
  expect(await signOut(answer(401))).toBe(true)
  expect(await signOut(answer(500))).toBe(false)
  expect(await signOut(offline)).toBe(false)
})
