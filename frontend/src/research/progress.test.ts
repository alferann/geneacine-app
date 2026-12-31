import { expect, test } from 'vitest'
import { sayNext, sayProgress, type Progress } from './progress'

const plain = (said: string) => said.replaceAll('\u00a0', ' ')
/** In winter, Paris is one hour ahead. */
const NOON = new Date(Date.UTC(2027, 0, 12, 11))
const progress = (more: Partial<Progress> = {}): Progress => ({ running: true, resting: null, minutes: 15, read: 0, waiting: 3, apart: {}, ...more })

test('how many are read and how many wait', () => {
  expect(plain(sayProgress(progress()))).toBe('Aucun document lu · 3 attendent')
  expect(plain(sayProgress(progress({ read: 1, waiting: 0 })))).toBe('1 document lu · aucun n’attend')
  expect(plain(sayProgress(progress({ read: 12, waiting: 1 })))).toBe('12 documents lus · 1 attend')
})

test('what comes next, or why nothing does', () => {
  const said = (more: Partial<Progress>) => plain(sayNext(progress(more), NOON))
  const resting = { until: '2027-01-12T14:40:00+00:00', why: 'quota' as const }
  expect(said({})).toContain('Une page toutes les 15 minutes')
  expect(said({ resting })).toBe('Codex et Claude sont au repos jusqu’à 15 h 40 (quota épuisé). Rien n’est à refaire.')
  // It is over.
  expect(said({ resting: { ...resting, until: '2027-01-12T10:00:00+00:00' } })).toContain('Une page')
  expect(said({ resting, running: false })).toContain('En pause')
  expect(said({ resting, waiting: 0 })).toContain('ajouté sera lu')
})
