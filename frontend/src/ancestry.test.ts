import { expect, test } from 'vitest'
import { fullName, holds, initials, kinship, of, shorterNames, usualName, type Person } from './ancestry'
import { layFan } from './fan/layout'
import { breakOf, describe as say, nameOf, relationOf } from './fan/words'

function person(names: Partial<Person>): Person {
  return { id: 'I1', sex: 'F', years: '', ...names }
}

test('a name gets shorter without losing the person', () => {
  const zoe = person({ given: 'Marie-Zoé Anne', surname: 'de Valombre' })
  expect(shorterNames(zoe)).toEqual([
    'Marie-Zoé Anne de Valombre',
    'Marie-Zoé de Valombre',
    'M.-Z. de Valombre',
  ])
  expect(initials(zoe)).toBe('MV')
  expect(shorterNames(person({ given: 'Anne Zoé', call: 'Zoé', surname: 'Aubin' }))[1]).toBe('Zoé Aubin')
  const spelled = person({ given: 'Zoé', surname: 'Aubin (ou Aubain ou Obin)' })
  expect(shorterNames(spelled)).toEqual(['Zoé Aubin (ou Aubain ou Obin)', 'Zoé Aubin', 'Z. Aubin'])
})

test('half a name, or none', () => {
  expect(shorterNames(person({ surname: 'Aubin' }))).toEqual(['Aubin'])
  expect(fullName(person({}))).toBe('Nom inconnu')
  const nobody = person({ given: '?', surname: '?' })
  expect([fullName(nobody), usualName(nobody), initials(nobody)]).toEqual(['Nom inconnu', '', ''])
  const half = person({ given: '?', surname: 'Aubin' })
  expect([fullName(half), initials(half)]).toEqual(['? Aubin', 'A'])
  expect(initials(person({}))).toBe('')
})

test('how they are related', () => {
  expect(kinship('F', 2, 'mother')).toBe('mère')
  expect(kinship('F', 3, 'father')).toBe('grand-mère paternelle')
  expect(kinship('M', 3, 'mother')).toBe('grand-père maternel')
  expect(kinship('M', 5, 'mother')).toBe('arrière-arrière-grand-père, côté maternel')
  expect(kinship('U', 4, 'father')).toBe('arrière-grand-parent, côté paternel')
  expect(kinship('F', 9, 'father')).toBe('ancêtre à la 9e génération, côté paternel')
  expect([of('Anne'), of('Éloi'), of('Paul')]).toEqual(['d’Anne', 'd’Éloi', 'de Paul'])
})

test('what is said of a place, with and without the proofs', () => {
  const people = [
    person({ given: 'Ada', father: { person: 1, proof: 'probable', adopted: true } }),
    person({ given: 'Bob', sex: 'M', years: 'né en 1901', mother: { person: 2, proof: 'sans_source' } }),
    person({ given: 'Cleo' }),
  ]
  const [bob, noMother] = layFan(people).root.parents
  expect(relationOf(people, bob)).toBe('père (par adoption)')
  expect(nameOf(people, noMother)).toBe('Mère d’Ada : inconnue')
  expect(say(people, bob, false)).toBe('Bob, père (par adoption), né en 1901. Père : inconnu. Mère : Cleo.')
  expect(say(people, bob, true)).toContain('Mère : Cleo, lien sans source.')
  expect(breakOf(people, bob)).toBeNull()
  expect(breakOf(people, bob.parents[1])).toBe('Le lien entre Bob et sa mère Cleo est sans source.')
})

test('a parent of whom there is only a lead', () => {
  const people = [
    person({ given: 'Ada', possible: { father: true, mother: true }, father: { person: 1, proof: 'prouve' } }),
    person({ given: 'Bob', possible: { father: true } }),
  ]
  const [bob, noMother] = layFan(people).root.parents
  expect(nameOf(people, noMother)).toBe('Une piste existe pour la mère d’Ada')
  expect(say(people, noMother, true)).toBe('Une piste existe pour la mère d’Ada.')
  expect(nameOf(people, bob.parents[0])).toBe('Une piste existe pour le père de Bob')
  expect(breakOf(people, bob.parents[0])).toBeNull()
  // The mark is only drawn with the proofs.
  expect(say(people, bob, true)).toContain('Père : inconnu, une piste existe. Mère : inconnue.')
  expect(say(people, bob, false)).toContain('Père : inconnu. Mère : inconnue.')
})

test('what the user knows holds, a story does not', () => {
  expect((['prouve', 'connu', 'probable', 'recit', 'sans_source'] as const).map(holds)).toEqual([
    true,
    true,
    true,
    false,
    false,
  ])
})
