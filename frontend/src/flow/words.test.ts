import { expect, test } from 'vitest'
import type { Person, Proof } from '../ancestry'
import { firstBreak, layFan } from '../fan/layout'
import { breakOf, describe, relationOf } from '../fan/words'
import { branchLegend, floorName, panelShare, sayShare, solidityLegend, weakest, yearsOf } from './words'

const person = (given: string, years = '', links: Partial<Person> = {}): Person => ({ id: given, sex: 'U', given, years, ...links })
const link = (person: number, proof: Proof = 'prouve') => ({ person, proof })
/** Numbers are written with spaces that do not break. */
const plain = (said: string) => said.replace(/\s/g, ' ')

test('a floor says its generation', () => {
  expect([1, 2, 3, 4, 5].map((one) => floorName(one, 'Vous'))).toEqual([
    'Vous', 'Parents', 'Grands-parents', 'Arrière-grands-parents', '5e génération',
  ])
})

test('the years of a floor are those of the births that are known', () => {
  const years = (...all: string[]) => plain(yearsOf(all.map((one, i) => person(`${i}`, one))))
  expect(years('1851 – 1902', 'née en 1820', '1830 – 1890')).toBe('de 1820 à 1851')
  expect(years('1820 – 1851')).toBe('en 1820')
  // Neither a death nor what is only before a year says when they were born.
  expect(years('décédé en 1790', 'av. 1700 – 1750', 'né apr. 1900', '1820 – 1851', '')).toBe('en 1820')
  expect(years('v. 1763 – 1829', '1790/1795 – 1850')).toBe('de v. 1763 à 1795')
  expect(years('né v. 1763')).toBe('v. 1763')
  expect(years('décédée en 1790', '')).toBe('')
})

test('a tied boundary stays approximate whichever branch comes first', () => {
  const births = ['née en 1820', '1851 – 1902', 'né v. 1820', 'v. 1851 – 1902'].map((year, i) => person(String(i), year))
  expect(plain(yearsOf(births))).toBe('de v. 1820 à v. 1851')
  expect(yearsOf(births.toReversed())).toBe(yearsOf(births))
  expect(plain(yearsOf([births[0], births[2]]))).toBe('v. 1820')
})

const people = [
  person('Ada', '', { father: link(1), mother: link(2, 'probable') }),
  person('Bob', '', { father: link(3, 'recit') }),
  person('Cleo', '', { father: link(3) }),
  person('Dan', '', { father: link(4, 'connu') }),
  person('Eve'),
]
const fan = layFan(people)

test('a ribbon is as solid as the weakest link of its own way', () => {
  const [one, other] = fan.places.get(4)!
  expect(weakest(fan.root)).toBeNull()
  expect([one, other].map(weakest)).toEqual(['recit', 'probable'])
  expect(firstBreak(one)!.child!.person).toBe(1)
  expect(solidityLegend(fan.rings.slice(1).flat()).map(({ name }) => name)).toEqual(['prouvé', 'probable', 'connu par un récit'])
})

test('only the path through an adoption says so, even above the adoptive parent', () => {
  const all = [
    person('Ada', '', { father: link(1), mother: link(2) }),
    person('Bob', '', { father: { ...link(3, 'recit'), adopted: true } }),
    person('Cleo', '', { father: link(3) }),
    person('Dan', '', { mother: link(4, 'sans_source') }),
    person('Eve'),
  ]
  const tree = layFan(all)
  const [one, other] = tree.places.get(4)!
  expect(relationOf(all, one)).toContain('(par adoption)')
  expect(relationOf(all, other)).not.toContain('adoption')
  expect(panelShare(all, tree, one)).toContain('Ce chemin passe par une adoption.')
  expect(panelShare(all, tree, other)).toBe(sayShare(tree, other))
  expect(describe(all, one.child!.child!, true)).toContain('Père adoptif : Dan')
  expect(weakest(one)).toBe('sans_source')
  expect(breakOf(all, one)).toBe('Le lien entre Bob et son père adoptif Dan est connu par un récit.')
  expect(breakOf(all, other)).toBe('Le lien entre Dan et sa mère Eve est sans source.')
})

test('a ribbon says its share, and whether the same person is elsewhere', () => {
  expect(plain(sayShare(fan, fan.rings[1][0]))).toBe('1/2 de l’ascendance (50 %) par ce chemin')
  expect(plain(sayShare(fan, fan.places.get(3)![0]))).toBe('1/4 de l’ascendance (25 %) par ce chemin, et 1 autre chemin')
})

test('the legend names each grandparent, or the parent when nobody knows them', () => {
  const said = (all: Person[]) => branchLegend(all, layFan(all)).map(({ name }) => name)
  expect(said(people)).toEqual(['grand-parent paternel, Dan', 'grand-parent maternel, Dan'])
  expect(said([person('Ada', '', { mother: link(1) }), person('Cleo')])).toEqual(['parent, Cleo'])
})
