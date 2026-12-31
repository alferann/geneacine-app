import { describe, expect, it } from 'vitest'
import type { Person } from '../ancestry'
import { BUBBLE, edgeOf, inSight, keepFitting, layBubbles, onScreen, sayKin, sayPath, saySorting, tieFacts, worthOf, type Bubble, type FunFact, type FunFacts, type Path, type Room, type Sorting, type Tied } from './facts'
import { boundsOf, innerRadius, layFan } from './layout'
import { fitView, zoomAt, type View } from './view'

/** Nine generations, uneven: two parents, then those of one child in three are lost. */
function grow(): Person[] {
  const people: Person[] = [{ id: 'I0', sex: 'M', years: '' }]
  const add = (sex: Person['sex']) => ({ person: people.push({ id: `I${people.length}`, sex, years: '' }) - 1, proof: 'probable' as const })
  let ring = [0]
  for (let generation = 2; generation < 10; generation++) {
    ring = ring.flatMap((child) => {
      if (generation > 4 && child % 3 === 0) return []
      Object.assign(people[child], { father: add('M'), mother: add('F') })
      return [people[child].father!.person, people[child].mother!.person]
    })
  }
  return people
}
const people = grow()
const fan = layFan(people)
const DEEP = people.length - 1
const room = (width: number, height: number, covered = 0): Room => ({ screen: { width, height }, margins: { top: 92, bottom: 140, side: 32 }, covered })
const wide = room(1600, 1000)
const whole = (of: Room) => fitView(boundsOf(fan, false), of.screen, of.margins)

const tie = (person: number): Tied => ({ id: `longevite~${person}~`, title: 'A vécu 101 ans', name: '', worth: '', person, people: [person], state: null })
/** The most remarkable first, all over the fan. */
const many = [3, 40, 9, 60, 5, 77, 12, DEEP, 28, 6, 50, 21].map(tie)

/** What the sheet asks for: at most five, no two over each other, never on the centre. */
function check(bubbles: Bubble[], view: View, { screen, margins, covered }: Room) {
  expect(bubbles.length).toBeLessThanOrEqual(5)
  const boxes = bubbles.map((one) => {
    const at = onScreen(one.place, view)
    return { x: at.x + one.dx, y: at.y + one.dy, at }
  })
  for (const [i, { x, y, at }] of boxes.entries()) {
    expect(bubbles[i].place.person).toBe(bubbles[i].fact.person)
    expect(x - BUBBLE.width / 2).toBeGreaterThanOrEqual(margins.side)
    expect(x + BUBBLE.width / 2).toBeLessThanOrEqual(screen.width - covered - margins.side)
    expect(y - BUBBLE.height / 2).toBeGreaterThanOrEqual(margins.top)
    expect(y + BUBBLE.height / 2).toBeLessThanOrEqual(screen.height - margins.bottom)
    const [dx, dy] = [Math.abs(x - view.x) - BUBBLE.width / 2, Math.abs(y - view.y) - BUBBLE.height / 2]
    expect(Math.hypot(Math.max(0, dx), Math.max(0, dy))).toBeGreaterThan(innerRadius(2) * view.zoom)
    // Neither its own cell nor that of another is under a bubble.
    for (const other of boxes) expect(Math.abs(other.at.x - x) > BUBBLE.width / 2 || Math.abs(other.at.y - y) > BUBBLE.height / 2).toBe(true)
    for (const other of boxes.slice(i + 1)) expect(Math.abs(other.x - x) >= BUBBLE.width || Math.abs(other.y - y) >= BUBBLE.height).toBe(true)
  }
}

describe('the bubbles', () => {
  it('are five at most, apart from each other and from the centre', () => {
    const laid = layBubbles(many, fan, whole(wide), wide)
    expect(laid.map((one) => one.fact.person)).toEqual([3, 40, 9, 60, 5])
    check(laid, whole(wide), wide)
  })

  it('stay so wherever the fan is, and beside a panel', () => {
    let some = 0
    for (const covered of [0, 576]) {
      const around = room(1440, 900, covered)
      for (const factor of [0.8, 1, 2, 4, 9]) {
        for (const [x, y] of [[720, 450], [200, 300], [1200, 200], [700, 100]]) {
          const view = zoomAt(whole(around), whole(around).zoom * factor, x, y)
          const laid = layBubbles(many, fan, view, around)
          check(laid, view, around)
          some += laid.length
        }
      }
    }
    expect(some).toBeGreaterThan(60)
  })

  it('are those of the branch that is on the screen', () => {
    const [place] = fan.places.get(DEEP)!
    const { zoom, x, y } = whole(wide)
    const at = onScreen(place, { zoom, x, y })
    const near = zoomAt({ zoom, x: x + 800 - at.x, y: y + 480 - at.y }, zoom * 8, 800, 480)
    const seen = inSight(many, fan, near, wide).map(({ fact }) => fact.person)
    expect(seen).toContain(DEEP)
    expect(seen.length).toBeLessThan(many.length)
    expect(layBubbles(many, fan, near, wide).map((one) => one.fact.person)).toContain(DEEP)
  })

  it('say one thing of each person', () => {
    const twice = [tie(9), { ...tie(9), id: 'jumeaux~9~' }, tie(40)]
    expect(layBubbles(twice, fan, whole(wide), wide).map((one) => one.fact.id)).toEqual(['longevite~9~', 'longevite~40~'])
  })

  it('stay where they were when they still can, and never cover each other on the way', () => {
    const view = whole(wide)
    const laid = layBubbles(many, fan, view, wide)
    const moved = { ...view, x: view.x + 20, y: view.y + 4 }
    expect(layBubbles(many, fan, moved, wide, laid).slice(0, 1)).toEqual(laid.slice(0, 1))
    for (let factor = 1; factor > 0.4; factor -= 0.05) {
      const now = zoomAt(view, view.zoom * factor, 800, 500)
      check(keepFitting(laid, now, wide), now, wide)
    }
  })

  it('are tied by the closest point of their edge', () => {
    const bubble = { fact: tie(3), place: fan.root, dx: 0, dy: -200 }
    expect(edgeOf(bubble)).toEqual({ x: 0, y: -200 + BUBBLE.height / 2 })
    expect(edgeOf({ ...bubble, dx: 400, dy: 300 })).toEqual({ x: 400 - BUBBLE.width / 2, y: 300 - BUBBLE.height / 2 })
  })

  it('are never put where there is no room', () => {
    const low = room(844, 390)
    check(layBubbles(many, fan, whole(low), low), whole(low), low)
  })
})

describe('the facts', () => {
  const fact = (id: string, person: number, more: Partial<FunFact> = {}): FunFact => ({
    id, person, people: [person], title: ['Trois enfants nés le ', { said: '5 mai' }], said: [], events: [], links: [], proof: 'prouve', read: null, path: null, doubt: null, state: null, ...more,
  })
  const found: FunFacts = {
    facts: [fact('a', 1), fact('b', 0, { proof: 'probable', doubt: 0 }), fact('c', 2), fact('d', 1, { state: 'gardee', people: [1, 2, 0] })],
    questions: [],
    kin: null,
    sorting: null,
    aside: [],
    events: [],
    doubts: [{ proof: 'sans_source', pieces: [] }],
    // By their number in this answer, which is not that of the fan.
    people: [people[8], people[4], { ...people[1], id: 'elsewhere' }],
    citations: [], sources: [], documents: [],
  }

  it('are tied to the cells by who they are about, the kept ones first', () => {
    const tied = tieFacts(found, people)
    expect(tied.map(({ id, person }) => [id, person])).toEqual([['d', 4], ['a', 4], ['b', 8]])
    expect(tied[0].people).toEqual([4, 4, 8])
    expect(tied[0].title).toBe('Trois enfants nés le 5 mai')
  })

  it('say what they are worth when no record proves them', () => {
    expect(found.facts.map((one) => worthOf(one, found))).toEqual(['', 'probable, lien sans source', '', ''])
  })

  const source = { title: 'Dictionnaire', page: 'M', address: 'https://demo.invalid/m', passage: 'fille de' }
  const path: Path = {
    steps: [
      { person: 1, name: null, as: null, proof: 'prouve', source: null },
      { person: 0, name: null, as: 'parent', proof: 'connu', source: null },
      { person: null, name: 'Rosalba', as: 'enfant', proof: 'probable', source },
    ],
    known: { name: 'Rosalba', for: 'Peintre', proof: 'probable', source },
    published: true,
  }

  it('say that a kinship comes from a published genealogy, on two lines of the bubble', () => {
    const kin = { ...found, facts: [fact('k', 0, { proof: 'probable', path, people: [1] })] }
    expect(worthOf(kin.facts[0], kin)).toBe('probable, d’après une généalogie publiée')
    const [{ name, worth, people: lit }] = tieFacts(kin, people)
    expect([name.endsWith(' · probable'), worth]).toEqual([true, 'd’après une généalogie publiée'])
    // The one at the centre too: all the way is lit.
    expect(lit).toEqual([8, 4])
  })

  it('say the whole way in the list, what is out of the tree included', () => {
    const named = [{ ...people[8], given: 'Barnabé', surname: 'Valombre' }, { ...people[4], given: 'Camille', surname: 'Valombre' }]
    expect(sayPath(path, named)).toBe('Le chemin : Camille Valombre ; son parent, Barnabé Valombre, connu par vous ; son enfant, Rosalba, probable, hors de l’arbre.')
  })

  it('say plainly that nobody known was found', () => {
    const say = (searched: number, lost = 0) => sayKin({ ...found, kin: { searched, lost } })
    expect(say(0)).toMatch(/pas encore cherchée\. Il se peut qu’il n’y ait personne/)
    expect(say(2)).toMatch(/cherchée 2 fois, personne n’a été trouvé/)
    expect(say(2, 1)).toMatch(/n’est plus montrée/)
    expect(sayKin({ ...found, facts: [fact('k', 0, { path })], kin: { searched: 3, lost: 2 } })).toMatch(/2 parentés trouvées ne sont plus montrées/)
    expect(sayKin({ ...found, facts: [fact('k', 0, { path })], kin: { searched: 2, lost: 0 } })).toBe('')
  })

  it('say what no AI has sorted yet, and why it waits', () => {
    const say = (more: Partial<Sorting>) => saySorting({ ...found, sorting: { waiting: 0, failed: 0, running: true, common: [], silent: [], ...more } }).replaceAll('\u00a0', ' ')
    expect([saySorting(found), say({}), say({ running: false })]).toEqual(['', '', ''])
    expect(say({ waiting: 1 })).toBe('1 texte de l’arbre attend d’être trié par une IA. D’ici là, une liste de mots dit ce qui est marquant.')
    expect(say({ waiting: 12, running: false })).toMatch(/^12 textes de l’arbre attendent d’être triés par une IA\..* Le tri est en pause/)
    expect(say({ failed: 2 })).toBe('2 textes de l’arbre n’ont pas pu être triés par une IA : une liste de mots en a décidé.')
  })

  it('say that an AI read them, and never that they are proved', () => {
    const read = { document: 0, page: 1, reading: 3, line: 4, model: 'codex', status: 'force', doubts: [] } as const
    const said = [null, 0].map((doubt) => worthOf(fact('e', 0, { proof: null, read: { ...read, doubts: [] }, doubt }), found))
    expect(said).toEqual(['lu par une IA, à vérifier', 'lu par une IA, lien sans source'])
  })
})
