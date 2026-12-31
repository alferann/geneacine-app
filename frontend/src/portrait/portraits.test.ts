import { expect, test } from 'vitest'
import { turned } from '../gallery/turned.svelte'
import { portraitOf, setPortrait } from './portraits.svelte'

const person = { id: 'I 1', sex: 'F' as const, years: '' }

test('a portrait has another address each time that it changes', () => {
  expect(portraitOf(person)).toBeNull()
  const ada = { ...person, portrait: 12, photo: 'O1' }
  const bob = { ...person, id: 'I2', portrait: 13, photo: 'O2' }
  const before = [portraitOf(ada), portraitOf(bob)]
  expect(before[0]).toBe('/api/portrait/image?person=I%201&version=12.')
  // It turns with its document, and those of the other documents are not asked for again.
  turned.O1 = 90
  expect(portraitOf(ada)).not.toBe(before[0])
  expect(portraitOf(bob)).toBe(before[1])
  // The answer that came before does not know the choice of the user.
  setPortrait('I 1', { portrait: 14, photo: 'O2' })
  expect(portraitOf(ada)).toContain('version=14.')
  turned.O2 = 180
  expect(portraitOf(ada)).toContain('version=14.180')
  setPortrait('I 1', null)
  expect(portraitOf(ada)).toBeNull()
  expect(portraitOf({ ...ada, id: 'constructor' })).not.toBeNull()
})
