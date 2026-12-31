import { describe, expect, test } from 'vitest'
import type { Person } from '../ancestry'
import {
  paintOrigins,
  percent,
  sayCultures,
  sayGround,
  sayMissing,
  sayWay,
  tintsOf,
  weakness,
  type Area,
  type KnownEnd,
  type Share,
  type Step,
  type UnknownEnd,
} from './origins'

const area = (name: string, group: number): Area => ({ name, group, country: 'Pays', region: name, vague: false })
const person = (given: string): Person => ({ id: given, sex: 'U', given, years: '' })
/** Numbers are written with spaces that do not break. */
const plain = (said: string) => said.replace(/\s/g, ' ')

describe('the colours', () => {
  const [one, two, other] = [area('Une', 4), area('Deux', 4), area('Autre', 5)]

  test('regions of a large area share its token, and neither their shade nor their order', () => {
    const tints = tintsOf([one, two, other])
    expect(tints.map(({ token }) => token)).toEqual(['--origin-4', '--origin-4', '--origin-5'])
    expect(tints[0]).not.toEqual(tints[1])
    expect(tintsOf([other, two, one])).toEqual(tints.toReversed())
  })

  test('each ancestor has the colour of what dominates, or a grey that says why not', () => {
    const people = ['a', 'b', 'c', 'd'].map(person)
    const origin = (id: string, area: number | null, share = 0, unknown = 0) => ({ id, area, share, solid: 0, unknown, born: null })
    // In another order than those of the fan.
    const found = [origin('d', null, 0, 0.75), origin('c', 1, 0.75), origin('b', 1, 1), origin('a', null, 0, 0.125)]
    const painted = paintOrigins({ areas: [one, other], people: found }, people, [1, 2, 3])!
    expect(painted.of).toEqual([0, 3, 3, 1])
    expect(painted.said.map(plain)).toEqual([
      'Origines mêlées, inconnues à 12,5 %',
      'Origine estimée : Autre, 100 %',
      'Origine estimée : Autre, 75 %',
      'Origine inconnue à 75 %',
    ])
    // Only what is there, the areas first.
    expect(painted.legend.map(({ name }) => name)).toEqual(['Autre', 'origine inconnue'])
  })

  test('where they were born has the colour that the same region has as an origin', () => {
    const people = ['a', 'b', 'c'].map(person)
    const born = (id: string, area: number | null, born: number | null) => ({ id, area, share: 1, solid: 0, unknown: 0, born })
    const country = { ...area('Pays', 6), region: null, vague: true }
    const origins = { areas: [one, other, country], people: [born('a', 0, 1), born('b', 1, null), born('c', 1, 2)] }
    const painted = paintOrigins(origins, people, [0, 1, 2], 'place')!
    expect(painted.said).toEqual(['Naissance : Autre', 'Lieu de naissance inconnu', 'Naissance : Pays, région inconnue'])
    expect(painted.legend.map(({ name }) => name)).toEqual(['Autre', 'Pays', 'lieu inconnu'])
    expect(painted.tints[painted.of[0]]).toEqual(paintOrigins(origins, people, [1])!.legend[0].tint)
  })

  test('the origins of other people colour nobody', () => {
    expect(paintOrigins({ areas: [], people: [] }, [person('a')], [])).toBeNull()
  })
})

test('a share is neither rounded to nothing nor to everything', () => {
  expect([0, 0.00001, 0.125, 0.5, 0.9999, 1].map((one) => plain(percent(one)))).toEqual([
    '0 %',
    'moins de 0,1 %',
    '12,5 %',
    '50 %',
    'plus de 99,9 %',
    '100 %',
  ])
})

test('what is proved is said apart from the rest', () => {
  expect(weakness({ share: 0.5, solid: 0.5 })).toBe('')
  expect(weakness({ share: 0.5, solid: 0.25 })).toBe('en partie fragile')
  expect(weakness({ share: 0.5, solid: 0 })).toBe('fragile')
})

describe('why', () => {
  const people: Step[] = [
    person('Camille'),
    { ...person('Paul'), child: 0, proof: 'prouve' },
    { ...person('Zoé'), child: 1, proof: 'recit' },
    { ...person('Luce'), child: 2, proof: 'probable' },
  ]
  const end = (more: Partial<KnownEnd>): KnownEnd => ({
    person: 1,
    share: 0.5,
    solid: 0,
    paths: 1,
    place: 'Ici',
    date: '',
    birth: 'prouve',
    role: null,
    cultures: [],
    sources: [],
    ...more,
  })

  test('the way down to the person, when there is somebody between', () => {
    expect(sayWay(people, end({ person: 1 }))).toBe('')
    expect(sayWay(people, end({ person: 2 }))).toBe('Zoé › Paul › Camille')
    expect(plain(sayWay(people, end({ person: 2, paths: 2 })))).toBe('Zoé › Paul › Camille, et 1 autre chemin')
    expect(sayWay(people, end({ person: 2, paths: 1e6 }))).toBe('Zoé › Paul › Camille, et plus d’un million de chemins')
  })

  test('what makes it weak', () => {
    const said = (more: Partial<KnownEnd>) => sayGround(people, end(more))
    expect(said({ solid: 0.5 })).toBe('Solide : la naissance et chaque lien sont prouvés.')
    expect(said({ birth: 'sans_source' })).toBe('Fragile : naissance sans source.')
    expect(said({ person: 2 })).toBe('Fragile : lien connu par un récit entre Zoé et Paul.')
    expect(said({ person: 3, birth: 'probable' })).toBe('Fragile : naissance probable, 2 liens sur 3 à prouver.')
    expect(said({ role: 'father' })).toBe(
      'Fragile : père inconnu, estimation d’après la région où l’enfant et sa mère sont nés.',
    )
    expect(said({})).toBe('Fragile : un autre acte dit une autre région.')
    expect(said({ solid: 0.25 })).toBe('En partie fragile : un autre chemin est à prouver.')
  })

  test('why a line leads nowhere, and what is missing', () => {
    const said = (more: Partial<UnknownEnd>) => sayMissing({ ...end({}), why: 'nothing', dead: false, ...more })
    expect(said({ why: 'parent', role: 'mother' })).toBe('Sa mère est inconnue.')
    expect(said({})).toBe('Sa naissance manque.')
    expect(said({ dead: true })).toBe('Son décès est connu, mais sa naissance manque.')
    expect(said({ why: 'lead' })).toBe('Sa naissance n’est encore qu’une piste.')
    expect(said({ why: 'place' })).toBe('Le lieu de sa naissance manque.')
    expect(said({ why: 'unlocated', place: 'Loin' })).toBe('Le pays de sa naissance n’est pas reconnu : « Loin ».')
  })

  test('the cultures that a time and a place do not tell apart are all said', () => {
    const share = (possible: string[], ...cultures: string[][]) =>
      ({ ...area('Une', 1), share: 1, solid: 0, possible, ends: cultures.map((one) => end({ cultures: one })) }) as Share
    expect(sayCultures(share([], []))).toEqual([])
    expect(sayCultures(share(['a', 'b', 'c'], ['a', 'b', 'c']))).toEqual([
      'Culture a, b ou c : le lieu et la date ne tranchent pas.',
    ])
    expect(sayCultures(share([], ['a'], ['a']))).toEqual(['À cette époque : culture a.'])
  })
})
