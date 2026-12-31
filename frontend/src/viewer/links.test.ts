import { expect, test } from 'vitest'
import type { Person } from '../ancestry'
import { sayWhy, type Why } from './links'

const person = (given: string): Person => ({ id: given, sex: 'U', given, surname: 'Valombre', years: '' })
const why = (said: Partial<Why>) => sayWhy({ tie: 'person', lead: false, what: '', register: false, people: [], ...said })

test('a comparison says why it is offered', () => {
  const couple = [person('Ada'), person('Bob')]
  expect(why({ tie: 'event', what: 'Marriage', people: couple })).toBe('Même événement : Mariage, Ada Valombre et Bob Valombre')
  expect(why({ tie: 'family', people: couple })).toBe('Même couple : Ada Valombre et Bob Valombre')
  expect(why({ people: couple.slice(1) })).toBe('Même personne : Bob Valombre')
  expect(why({ people: couple })).toBe('Mêmes personnes : Ada Valombre et Bob Valombre')
  expect(why({ tie: 'source', what: 'Baptêmes', register: true })).toBe('Même source, peut-être une autre page : Baptêmes')
  expect(why({ tie: 'source' })).toBe('Même source')
  expect(why({ tie: 'document' })).toBe('Même document')
})

test('a lead never passes for a proof', () => {
  expect(why({ lead: true, people: [person('Ada')] })).toBe('Même personne, simple piste : Ada Valombre')
})
