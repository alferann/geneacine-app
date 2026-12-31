import { expect, test } from 'vitest'
import { draft, leave } from './draft.svelte'

test('leaving waits only when something would be lost', () => {
  const left: string[] = []
  leave(() => left.push('at once'))
  draft.typed = true
  leave(() => left.push('later'))
  expect(left).toEqual(['at once'])
  draft.then?.()
  expect(left).toEqual(['at once', 'later'])
})
