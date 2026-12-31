import { expect, test } from 'vitest'
import type { Person } from '../ancestry'
import { durationOf, generationName, progressOf, sortMet, turnIn, whyStill, type Climbing, type Met } from './climb'

const plain = (said: string) => said.replaceAll(/[\u00a0\u202f]/g, ' ')
const person = (id: string): Person => ({ id, sex: 'U', given: id, surname: 'Tisserel', years: '' })
const met = (id: string, generation: number, state: Met['state']): Met => ({ person: person(id), generation, state, kinds: {}, asked: null })
const climbing = (more: Partial<Climbing> = {}): Climbing => ({
  climb: { person: person('Ada'), running: true },
  why: null,
  next: null,
  people: [],
  met: 0,
  ancestors: 12,
  finished: 3,
  left: 10,
  ...more,
})

test('a generation is said from the starting person', () => {
  expect([1, 2, 3, 4, 5].map(generationName).map(plain)).toEqual([
    'la personne de départ',
    'ses parents',
    'ses grands-parents',
    'ses arrière-grands-parents',
    '5e génération',
  ])
})

test('how long it takes is only an order, never a promise', () => {
  const said = (left: number, most = 2) => durationOf(left, most)
  expect([1, 5, 20, 60, 500, 2000].map((left) => said(left))).toEqual([
    'une nuit ou deux',
    'une semaine environ',
    'quelques semaines',
    'plusieurs mois',
    'un à deux ans',
    'plusieurs années',
  ])
  expect(said(60, 10)).toBe('quelques semaines')
})

test('the one who is searched comes before the next one', () => {
  const people = [met('Ada', 1, 'finie'), met('Bo', 2, 'a_chercher'), met('Cy', 2, 'en_cours')]
  expect(turnIn(climbing({ people, next: person('Bo') }))).toEqual({ met: people[2], now: true })
  expect(turnIn(climbing({ people: people.slice(0, 2), next: person('Bo') }))).toEqual({ met: people[1], now: false })
  expect(turnIn(climbing({ people: people.slice(0, 1) }))).toBeNull()
})

test('why it does not go on, and what a stop does', () => {
  expect(whyStill(climbing())).toBeNull()
  expect(whyStill(climbing({ why: 'en_cours' }))).toBeNull()
  expect(whyStill(climbing({ why: 'arretee' }))).toContain('« Reprendre »')
  expect(whyStill(climbing({ why: 'arretee', people: [met('Ada', 1, 'en_cours')] }))).toContain('va à son terme')
  expect(whyStill(climbing({ why: 'confidentielle' }))).toContain('La passer')
  expect(whyStill(climbing({ why: 'finie' }))).toMatch(/^Terminée/)
})

test('how many are finished, the starting person included', () => {
  expect(plain(progressOf(climbing()))).toBe('3 personnes finies sur 13 connues')
  expect(plain(progressOf(climbing({ finished: 1, ancestors: 1500 })))).toBe('1 personne finie sur 1 501 connues')
  expect(progressOf(climbing({ ancestors: 0 }))).toContain('Aucun de ses ancêtres')
})

test('those who stop their branch are apart, the others by generation', () => {
  const people = [met('Ada', 1, 'finie'), met('Bo', 2, 'attend'), met('Cy', 2, 'finie'), met('Di', 3, 'confidentielle'), met('Eve', 3, 'passee')]
  const { blocked, floors } = sortMet(people)
  expect(blocked.map((one) => one.person.id)).toEqual(['Bo', 'Di'])
  expect(floors.map((floor) => floor.map((one) => one.person.id))).toEqual([['Ada'], ['Cy'], ['Eve']])
})
