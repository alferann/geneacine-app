import { describe, expect, test } from 'vitest'
import type { Person, Proof } from '../ancestry'
import { doubtName, firstDoubts, proofCounts, questionOf, weightOf, type Doubt } from './doubts'
import { layFan } from './layout'
import { spent } from '../spent'

type Parent = string | [id: string, proof: Proof]

/** Who are the father and the mother of whom, the centre first. A name alone holds. */
function tree(lines: Record<string, [father?: Parent | null, mother?: Parent | null]>): Person[] {
  const nameOf = (parent: Parent) => (typeof parent === 'string' ? parent : parent[0])
  const parents = Object.values(lines).flat().filter((one) => one != null)
  const ids = [...new Set([...Object.keys(lines), ...parents.map(nameOf)])]
  const link = (parent?: Parent | null) =>
    parent == null ? undefined : { person: ids.indexOf(nameOf(parent)), proof: typeof parent === 'string' ? 'probable' : parent[1] }
  return ids.map((id) => {
    const [father, mother] = lines[id] ?? []
    return { id, sex: 'U', years: '', given: id, father: link(father), mother: link(mother) } as Person
  })
}

/** "f>ff 3 1": the child, the parent, how many are behind, and linked at once. */
function said(people: Person[], centre = 0): string[] {
  return firstDoubts(people, centre).map((one) => `${people[one.child].id}>${people[one.person].id} ${one.behind} ${one.gain}`)
}

describe('the first doubtful links', () => {
  test('the one with the most ancestors behind comes first', () => {
    const people = tree({
      me: [['f', 'sans_source'], 'm'],
      m: ['mf', ['mm', 'recit']],
      mm: ['mmf', 'mmm'],
    })
    expect(said(people)).toEqual(['m>mm 3 3', 'me>f 1 1'])
  })

  test('a second doubtful link behind the first is not one of them, and holds its ancestors back', () => {
    const people = tree({
      me: [['f', 'sans_source'], ['m', 'sans_source']],
      f: [['ff', 'recit'], 'fm'],
      ff: ['fff', 'ffm'],
      m: ['mf', 'mm'],
      mf: ['mff', 'mfm'],
    })
    // As many behind both: the one that links more at once is first.
    expect(said(people)).toEqual(['me>m 5 5', 'me>f 5 2'])
  })

  test('cousins who married: their ancestors count once, and not at all when they are linked', () => {
    const both = tree({
      me: ['f', ['m', 'sans_source']],
      f: [['ff', 'sans_source'], null],
      m: ['mf', 'mm'],
      ff: ['old', 'oldest'],
      mf: ['old', 'oldest'],
      mm: ['old', 'oldest'],
    })
    expect(said(both)).toEqual(['me>m 5 5', 'f>ff 3 3'])
    both[both.findIndex((one) => one.id === 'f')].father!.proof = 'connu'
    expect(said(both)).toEqual(['me>m 3 3'])
  })

  test('behind an ancestor linked another way, nothing is separated by this link', () => {
    const people = tree({
      me: ['f', ['m', 'sans_source']],
      f: ['old', null],
      m: ['old', null],
      old: [['older', 'sans_source'], null],
      older: ['oldest', null],
    })
    expect(said(people)).toEqual(['old>older 2 2', 'me>m 1 1'])
  })

  test('a parent who is linked another way is not proposed', () => {
    const people = tree({ me: ['f', 'm'], f: ['old', null], m: [['old', 'sans_source'], null] })
    expect(said(people)).toEqual([])
  })

  test('from another centre, and from somebody who is their own ancestor', () => {
    const people = tree({ me: [['f', 'sans_source'], null], f: ['ff', ['fm', 'recit']], ff: [['me', 'sans_source'], null] })
    expect(said(people)).toEqual(['me>f 3 2'])
    expect(said(people, 1)).toEqual(['f>fm 1 1', 'ff>me 1 1'])
  })

  test('on any tree, both numbers are what the legend gains once the links are proved', () => {
    // Always the same trees: each parent is one of the few of the next generation, so cousins marry.
    let seed = 1
    const pick = (most: number) => (seed = (seed * 48271) % 2147483647) % most
    let checked = 0
    for (let turn = 0; turn < 200; turn++) {
      const lines: Parameters<typeof tree>[0] = {}
      const parent = (letter: string, generation: number): Parent | null =>
        pick(8) ? [`${letter}${generation}${pick(3)}`, (['prouve', 'connu', 'probable', 'recit', 'sans_source'] as const)[pick(5)]] : null
      lines.me = [parent('f', 1), parent('m', 1)]
      for (let generation = 1; generation < 6; generation++) {
        for (const child of ['f', 'm'].flatMap((letter) => [0, 1, 2].map((n) => `${letter}${generation}${n}`))) {
          lines[child] = [parent('f', generation + 1), parent('m', generation + 1)]
        }
      }
      const people = tree(lines)
      const { linked } = proofCounts(people, 0)
      const reached = new Set([0])
      for (const one of reached) {
        for (const role of ['father', 'mother'] as const) {
          const link = people[one][role]
          if (link && link.proof !== 'recit' && link.proof !== 'sans_source') reached.add(link.person)
        }
      }
      const gained = (proved: (child: number, role: string) => boolean) => {
        const after = people.map((one, child) => {
          const copy = { ...one }
          for (const role of ['father', 'mother'] as const) if (one[role] && proved(child, role)) copy[role] = { ...one[role], proof: 'prouve' }
          return copy
        })
        return proofCounts(after, 0).linked - linked
      }
      const doubts = firstDoubts(people, 0)
      for (const { child, role, behind, gain } of doubts) {
        const isIt = (one: number, side: string) => one === child && side === role
        expect(gain).toBe(gained(isIt))
        // With all that is doubtful further up, but not the other first links.
        expect(behind).toBe(gained((one, side) => isIt(one, side) || !reached.has(one)))
        checked++
      }
      // None is forgotten: every other doubtful link of somebody linked would bring nobody.
      for (const child of reached) {
        for (const role of ['father', 'mother'] as const) {
          if (!doubts.some((one) => one.child === child && one.role === role)) expect(gained((one, side) => one === child && side === role)).toBe(0)
        }
      }
      expect(doubts.map((one) => one.behind)).toEqual(doubts.map((one) => one.behind).sort((a, b) => b - a))
    }
    expect(checked).toBeGreaterThan(300)
  })

  test('a large tree, with more places than the fan draws, in little time', () => {
    // Two lines side by side, all linked on one side only: what is behind each doubt is long.
    const lines: Parameters<typeof tree>[0] = { me: ['a0', ['b0', 'sans_source']] }
    for (let i = 0; i < 3499; i++) {
      lines[`a${i}`] = [`a${i + 1}`, i % 10 ? null : [`b${i + 1}`, 'sans_source']]
      lines[`b${i}`] = [`b${i + 1}`, null]
    }
    const people = tree(lines)
    expect(people).toHaveLength(7001)
    const began = spent()
    const doubts = firstDoubts(people, 0)
    expect(spent(began)).toBeLessThan(1000)
    expect(doubts).toHaveLength(351)
    expect(doubts[0]).toMatchObject({ child: 0, role: 'mother', behind: 3500, gain: 3500 })

    // Twenty generations of cousins: half a million places, forty people.
    const cousins: Parameters<typeof tree>[0] = { me: ['f0', 'm0'] }
    for (let i = 0; i < 19; i++) cousins[`f${i}`] = cousins[`m${i}`] = [`f${i + 1}`, `m${i + 1}`]
    cousins.f18 = cousins.m18 = [['f19', 'sans_source'], 'm19']
    cousins.f19 = ['far', null]
    const many = tree(cousins)
    expect(layFan(many).cut).toBe(true)
    expect(said(many)).toEqual(['f18>f19 2 2', 'm18>f19 2 2'])
    expect(proofCounts(many, 0)).toEqual({ known: 41, linked: 39 })
    many[many.findIndex((one) => one.id === 'm18')].father!.proof = 'prouve'
    expect(proofCounts(many, 0)).toEqual({ known: 41, linked: 41 })
  })
})

test('what is said of a link, and asked about it', () => {
  const people = tree({ Mélanie: [['Firmin', 'sans_source'], ['Anne', 'recit']], Anne: [['Paul', 'recit'], 'Zoé'] })
  const [mother, father] = firstDoubts(people, 0)
  const weight = (doubt: Partial<Doubt>) => weightOf(doubt as Doubt).replaceAll('\u00a0', ' ')
  expect(doubtName(people, father)).toBe('Le père de Mélanie : Firmin, sans source')
  expect(questionOf(people, father)).toBe('Prouver que son père est Firmin : ce lien est sans source')
  expect(weight(father)).toBe('1 ancêtre derrière, relié dès la preuve')
  expect(doubtName(people, mother)).toBe('La mère de Mélanie : Anne, lien connu par un récit')
  expect(questionOf(people, mother)).toBe('Prouver que sa mère est Anne : ce lien est connu par un récit')
  expect(weight(mother)).toBe('3 ancêtres derrière, dont 2 reliés dès la preuve')
  expect(weight({ behind: 3, gain: 1 })).toContain('dont 1 relié dès')
  expect(weight({ behind: 3, gain: 3 })).toContain(', tous reliés dès')

  people[father.person].given = '?'
  expect(doubtName(people, father)).toBe('Le père de Mélanie : nom inconnu, sans source')
  people[father.child].years = '1846 – 1902'
  expect(doubtName(people, father)).toBe('Le père de Mélanie (1846 – 1902) : nom inconnu, sans source')
  expect(questionOf(people, father)).toBe('Prouver le lien avec son père : ce lien est sans source')
  people[mother.person].given = 'Anne  Zoé'
  expect(questionOf(people, { ...mother, adopted: true })).toBe('Prouver que sa mère adoptive est Anne Zoé : ce lien est connu par un récit')
})
