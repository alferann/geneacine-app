import { expect, test } from 'vitest'
import type { Role } from '../ancestry'
import {
  aboutWhat,
  companions,
  eventName,
  findLinks,
  kinName,
  NOTE_TYPES,
  parentName,
  presumedName,
  relationName,
  roleName,
  say,
  siblingName,
  whyPresumed,
  type Kin,
  type LifeEvent,
  type Relative,
} from './known'
import { spent } from '../spent'

const kin = (up: number, down: number, more: Partial<Kin> = {}): Kin => ({
  up,
  down,
  side: up ? 'mother' : null,
  adopted: false,
  half: false,
  ...more,
})

test('how anybody is related to you', () => {
  expect(kinName('F', kin(0, 0))).toBe('vous')
  expect(kinName('F', kin(3, 0))).toBe('arrière-grand-mère, côté maternel')
  expect(kinName('M', kin(1, 0, { adopted: true }))).toBe('père (par adoption)')
  expect(kinName('M', kin(0, 1))).toBe('fils')
  expect(kinName('F', kin(0, 3))).toBe('arrière-petite-fille')
  expect(kinName('F', kin(1, 1))).toBe('sœur')
  expect(kinName('M', kin(1, 1, { half: true }))).toBe('demi-frère')
  expect(kinName('M', kin(1, 2))).toBe('neveu')
  expect(kinName('F', kin(1, 4))).toBe('arrière-petite-nièce')
  expect(kinName('U', kin(1, 4))).toBe('arrière-petit-neveu ou arrière-petite-nièce')
  expect(kinName('F', kin(2, 1))).toBe('tante, côté maternel')
  expect(kinName('M', kin(4, 1))).toBe('arrière-grand-oncle, côté maternel')
  expect(kinName('U', kin(4, 1))).toBe('arrière-grand-oncle ou arrière-grand-tante, côté maternel')
  expect(kinName('M', kin(6, 1))).toBe('frère d’un ancêtre à la 6e génération, côté maternel')
  expect(kinName('F', kin(0, 5))).toBe('descendante à la 5e génération')
  expect(kinName('F', kin(1, 6))).toBe('descendante d’un frère ou d’une sœur')
  expect(kinName('F', kin(2, 2))).toBe('cousine, côté maternel')
  expect(kinName('U', kin(3, 2))).toBe('cousin ou cousine, côté maternel')
})

test('an event in French, or in the words of the user', () => {
  expect([eventName('Birth'), eventName('Traversée')]).toEqual(['Naissance', 'Traversée'])
  expect([roleName('Family'), roleName('Witness'), roleName('Parrain')]).toEqual([null, 'Témoin', 'Parrain'])
  const about = [{ what: 'Birth' }, { what: 'name' }, { what: 'Census', lead: true as const }]
  expect(aboutWhat(about)).toBe('Naissance, son nom, Recensement (piste)')
})

test('who else was there', () => {
  const at = (role: string, ...roles: string[]) =>
    companions({ role, people: roles.map((one, i) => ({ id: `${i}`, given: 'Odile', role: one })) } as LifeEvent).map(
      ([label, people]) => [label, people.length],
    )
  expect(at('Family', 'Witness', 'Family', 'Witness')).toEqual([['avec ', 1], ['Témoins : ', 2]])
  expect(at('Witness', 'Family', 'Family')).toEqual([['d’', 2]])
  expect(at('Primary', 'Witness', 'Parrain', 'Parrain')).toEqual([['Témoin : ', 1], ['Parrain : ', 2]])
})

test('why somebody may be alive, or not', () => {
  const bob = { id: 'I2', sex: 'M' as const, given: 'Bob', years: '' }
  expect(
    whyPresumed({
      living: true,
      rule: 'relative',
      born_by: '1er mars 1978',
      event: 'Birth',
      through: [bob],
      conflict: false,
    }),
  ).toContain('du 1er mars 1978, il y a 110 ans ou moins (d’après : Bob, naissance)')
  const dead = {
    living: false,
    rule: 'relative',
    born_by: '31 décembre 1911',
    event: 'Birth',
    conflict: false,
  } as const
  expect(whyPresumed({ ...dead, through: [bob] })).toBe(
    'Aucun décès n’est noté, et la naissance date au plus tard du 31 décembre 1911, il y a plus de 110 ans (d’après : Bob, naissance).',
  )
  const names = (['F', 'M', 'X', 'U'] as const).map((sex) => presumedName(sex, { ...dead, through: [] }))
  expect(names).toEqual(['Présumée décédée', 'Présumé décédé', 'Décès présumé', 'Décès présumé'])
  expect(presumedName('F', { ...dead, rule: 'birth', through: [], conflict: true })).toBe(
    'Présumée décédée · dates contradictoires',
  )
  expect(whyPresumed({ ...dead, rule: 'birth', through: [], conflict: true })).toBe(
    'Aucun décès n’est noté, et la naissance date au plus tard du 31 décembre 1911, il y a plus de 110 ans. ' +
      'Mais ses dates et celles de ses proches se contredisent : l’une d’elles est à corriger.',
  )
  const nothing = { living: true, born_by: null, event: null, through: [], conflict: false }
  expect(whyPresumed({ rule: 'unknown', ...nothing })).toContain('Aucune date utilisable')
  expect(whyPresumed({ rule: 'conflict', ...nothing })).toContain('se contredisent')
})

test('only web addresses are links, and the text is kept whole', () => {
  const links = (text: string) => {
    const pieces = findLinks(text)
    expect(pieces.map((one) => one.text).join('')).toBe(text)
    return pieces.flatMap((one) => one.href ?? [])
  }
  expect(links('Voir https://a.invalid/b?c=1&d=2, puis HTTP://e.invalid.')).toEqual([
    'https://a.invalid/b?c=1&d=2',
    'HTTP://e.invalid',
  ])
  expect(links('(https://a.invalid/b) ou https://a.invalid/b_(c).')).toEqual([
    'https://a.invalid/b',
    'https://a.invalid/b_(c)',
  ])
  expect(links('javascript:alert(1) data:text/html,x ftp://a.invalid file:///etc //a.invalid')).toEqual([])
  expect(links('<a href="https://a.invalid">x</a> https://')).toEqual(['https://a.invalid'])
  expect(findLinks('')).toEqual([])
})

test('the end of an address is found at once, however long it is', () => {
  const started = spent()
  const dots = '.'.repeat(200_000)
  expect(findLinks(`https://a.invalid/${dots}x${dots}`)[1].text).toBe(dots)
  expect(spent(started)).toBeLessThan(500)
})

test('a word that every object has is still the word of the user', () => {
  expect(eventName('constructor')).toBe('constructor')
  expect(roleName('toString')).toBe('toString')
  expect(aboutWhat([{ what: 'valueOf' }])).toBe('valueOf')
  expect(relationName('constructor')).toBe('constructor')
  expect(say(NOTE_TYPES, 'constructor', 'Note')).toBe('Note')
})

test('a father, another version of him, and those who are not one', () => {
  const link = (id: string, relation: string, role: Role = 'father'): Relative => ({
    id,
    relation,
    role,
    sex: 'M',
    years: '',
    proof: 'sans_source',
  })
  const relations = ['Birth', 'Birth', 'Unknown', 'Adopted', 'Stepchild', 'None', 'Tuteur']
  const parents = [...relations.map((relation, i) => link(`I${i}`, relation)), link('I9', 'Birth', 'mother')]
  expect(parents.map((one) => parentName(one, parents))).toEqual([
    'père',
    'père, autre version',
    'père, autre version',
    'père · par adoption',
    'père · par alliance',
    'sans lien de parenté',
    'Tuteur',
    'mère',
  ])
})

test('a brother says when he is not wholly one', () => {
  const said = (sex: 'F' | 'M' | 'U', half: boolean, adopted: boolean) =>
    siblingName({ id: 'I1', years: '', sex, half, adopted })
  expect([said('M', false, false), said('F', true, false), said('U', false, true)]).toEqual([
    '',
    'demi-sœur',
    'par adoption',
  ])
})
